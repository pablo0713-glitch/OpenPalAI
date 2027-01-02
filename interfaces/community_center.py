from __future__ import annotations

import asyncio
import base64
from weakref import WeakValueDictionary
import io
import json
import logging
import mimetypes
import re
import time
import zipfile
from urllib.parse import quote
from collections import deque
from dataclasses import replace
from pathlib import Path
from typing import Any

from fastapi import Request, APIRouter, File, Form, UploadFile
from fastapi.responses import Response, StreamingResponse, HTMLResponse, JSONResponse, RedirectResponse
from markdown_it import MarkdownIt
from pydantic import BaseModel

from config.settings import Settings
from core.agent import AgentCore
from core.model_adapter import resolve_model
from core.model_profiles import ensure_profiles
from core.initiative import gif_choices
from interfaces.reactions import router as reactions_router
from core.persona import (
    MessageContext,
    resolve_roles,
    get_agent_config,
    get_companion_agent,
    get_default_agent_id,
    list_companion_agents,
    resolve_platform_agent_id,
)
from interfaces.voice import create_voice_router
from memory.library_store import LibraryModule, LibraryStore, capacity_by_platform

# Escape raw HTML and prevent imported documents from loading remote images.
_markdown = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"]).disable("image")
_board_markdown = MarkdownIt("commonmark", {"html": False, "breaks": True}).enable(
    ["table", "strikethrough"]).disable("image")
_board_markdown.validateLink = lambda url: url.lower().startswith(("https://", "http://"))


def _board_upload(filename, raw):
    from memory.reactions import image_type

    name = re.sub(r'[\\/\x00-\x1f\x7f]', '_', filename or '')
    if not name or len(name) > 180 or not raw or len(raw) > _MAX_UPLOAD_BYTES:
        raise ValueError("Choose a nonempty file up to 5 MiB with a name up to 180 characters.")
    ext = Path(name).suffix.lower()
    if ext in {".jpg", ".jpeg", ".png", ".gif", ".webp"}:
        return name, image_type(raw), raw
    if ext in {".txt", ".md", ".markdown", ".csv"}:
        raw.decode("utf-8")
    elif ext == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as doc:
                doc.getinfo("word/document.xml")
        except (KeyError, zipfile.BadZipFile) as exc:
            raise ValueError("Invalid DOCX file.") from exc
    elif ext != ".pdf" or not raw.startswith(b"%PDF-"):
        raise ValueError("Choose a PNG, JPEG, GIF, WebP, PDF, DOCX, TXT, Markdown or CSV file.")
    return name, "application/octet-stream", raw


def _board_response(payload, uploads=(), remove=()):
    from memory.board import execute

    result = execute(payload, uploads=[_board_upload(*pair) for pair in uploads], remove=remove)
    for post in result.get("items", [result]):
        for item in (post, post.get("source")):
            if item and item.get("text"):
                item["html"] = _board_markdown.render(item["text"])
        if payload["action"] == "read" and not post["thread_id"] and len(post["text"]) > 220:
            post["preview_html"] = _board_markdown.render(post["text"][:220] + "…")
    return result


logger = logging.getLogger(__name__)

_ROOT = Path(__file__).parent.parent
_COMMAND_DIR = _ROOT / "command"
_MAX_UPLOAD_BYTES = 5 * 1024 * 1024
_MAX_TEXT_DOC_CHARS = 16000
_MAX_LIBRARY_DOC_CHARS = 60000
_MAX_EMBEDDED_IMAGES = 6
_TEXT_MEDIA_TYPES = {
    "application/json",
    "application/ld+json",
    "application/xml",
    "application/x-yaml",
    "application/yaml",
}
_TEXT_EXTENSIONS = {
    ".md",
    ".markdown",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".xml",
    ".csv",
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".html",
    ".css",
    ".sql",
    ".sh",
    ".log",
}
_SUPPORTED_IMAGE_MEDIA_TYPES = {
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/webp",
}
_SUPPORTED_DOCUMENT_MEDIA_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def _asset_version(path: Path) -> int:
    try:
        return int(path.stat().st_mtime)
    except OSError:
        return 0


async def _chat_events(context, run_chat):
    queue = asyncio.Queue()
    context.activity = queue.put_nowait

    async def produce():
        try:
            result = await run_chat()
            queue.put_nowait({"type": "final" if result["ok"] else "error", **result})
        except Exception:
            logger.exception("Streaming chat failed")
            queue.put_nowait({"type": "error", "error": "Command chat failed."})

    task = asyncio.create_task(produce())
    try:
        yield '{"type":"started"}\n'
        while True:
            event = await queue.get()
            yield json.dumps(event) + "\n"
            if event["type"] in ("final", "error"):
                break
    finally:
        context.activity = None
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


class _LibraryUpdateBody(BaseModel):
    always_on: bool | None = None
    title: str | None = None
    description: str | None = None
    category: str | None = None
    tags: list[str] | None = None
    platforms: list[str] | None = None
    confirm_capacity: bool = False


def create_community_center_router(agent: AgentCore, settings: Settings, *, shutdown_token: str = "") -> APIRouter:
    router = APIRouter()
    from core.companion_status import snapshot
    voice_status = {}
    router.include_router(create_voice_router(status=voice_status))
    if agent is not None:
        agent.voice_status = voice_status

    @router.get("/command/brain")
    async def brain(agent_id: str = "", recording: str = "", speech: str = ""):
        cfg = await asyncio.to_thread(get_agent_config)
        aid = resolve_platform_agent_id("command", agent_id, require_selectable=True, cfg=cfg)
        if not aid:
            return JSONResponse({"error": "Companion unavailable."}, status_code=409)
        ctx = MessageContext("command", "", "", "", aid)
        browser_status(ctx, recording, speech)
        definitions = await asyncio.to_thread(agent._tools.get_definitions, ctx)
        return JSONResponse({"agent_id": aid, "rows": await snapshot(agent, ctx, definitions)},
                            headers={"Cache-Control": "no-store"})

    def browser_status(ctx, recording, speech):
        # Browser hints are descriptive only. Never interpolate arbitrary client text.
        if recording in ("Off", "Supported", "Unsupported", "Denied"):
            ctx.browser_recording = recording
        if speech in ("Off", "Manual", "Automatic", "Unsupported"):
            ctx.browser_speech = speech
    router.include_router(reactions_router)
    _lib_dir = Path(settings.library_dir)
    _groups_dir = Path(settings.memory_dir) / "groups"

    @router.get("/", include_in_schema=False)
    async def root_redirect() -> RedirectResponse:
        return RedirectResponse(url="/command", status_code=307)

    @router.get("/command")
    async def command_index() -> HTMLResponse:
        html = (_COMMAND_DIR / "index.html").read_text(encoding="utf-8")
        html = html.replace("__SHUTDOWN_TOKEN__", shutdown_token)
        css_version = _asset_version(_COMMAND_DIR / "style.css")
        js_version = _asset_version(_COMMAND_DIR / "app.js")
        voice_version = _asset_version(_COMMAND_DIR / "voice.js")
        html = html.replace("/command/static/style.css", f"/command/static/style.css?v={css_version}")
        html = html.replace("/command/static/app.js", f"/command/static/app.js?v={js_version}")
        html = html.replace("/command/static/voice.js", f"/command/static/voice.js?v={voice_version}")
        activity_version = _asset_version(_COMMAND_DIR / "activity.js")
        html = html.replace("/command/static/activity.js", f"/command/static/activity.js?v={activity_version}")
        for asset in ("media.js", "media.css", "board.js", "board.css"):
            url = "/command/static/" + asset
            html = html.replace(url, f"{url}?v={_asset_version(_COMMAND_DIR / asset)}")
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    @router.post("/command/board")
    async def message_board(payload: dict):
        try:
            return await asyncio.to_thread(_board_response, payload)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    @router.post("/command/board/files")
    async def board_files(request: Request):
        if request.headers.get("X-Board-Upload") != "1":
            return JSONResponse({"error": "Invalid board upload."}, status_code=403)
        try:
            async with request.form(max_files=5, max_fields=2) as form:
                payload = json.loads(form.get("payload", ""))
                remove = json.loads(form.get("remove", "[]"))
                if not isinstance(remove, list) or any(type(i) is not int for i in remove):
                    raise ValueError("Invalid attachment selection.")
                uploads = [(f.filename, await f.read(_MAX_UPLOAD_BYTES + 1)) for f in form.getlist("files")]
                return await asyncio.to_thread(_board_response, payload, uploads, remove)
        except (TypeError, AttributeError, ValueError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    @router.get("/command/board/files/{key}")
    async def board_file(key: int):
        from memory.board import fetch_file
        item = await asyncio.to_thread(fetch_file, key) if 0 < key < 2**63 else None
        if not item:
            return Response(status_code=404)
        mode = "inline" if item["mime"].startswith("image/") else "attachment"
        return Response(item["content"], media_type=item["mime"], headers={
            "Content-Disposition": f"{mode}; filename*=UTF-8''{quote(item['name'], safe='')}",
            "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})

    @router.get("/command/status")
    async def command_status(agent_id: str = "") -> JSONResponse:
        cfg = get_agent_config()
        active_agent_id = resolve_platform_agent_id("command", agent_id, require_selectable=True, cfg=cfg)
        if not active_agent_id:
            return JSONResponse({"ok": False, "error": "Companion unavailable."}, status_code=409)
        agent_cfg = get_companion_agent(active_agent_id, cfg)
        profiles = {"agents": {active_agent_id: agent_cfg},
                    "supporting_agents": cfg.get("supporting_agents", {}),
                    "supporting_profiles": cfg.get("supporting_profiles")}
        ensure_profiles(profiles, {key.upper(): getattr(settings, key, "") for key in
                                   ("model_provider", "claude_model", "ollama_model", "openai_model")})
        override = agent_cfg.get("model_override")
        override = override if isinstance(override, dict) else {}
        model_provider, model_name = resolve_model(
            settings, override.get("model_provider"), override.get("model_name")
        )
        return JSONResponse(
            {
                "agent_id": active_agent_id,
                "model_profiles": agent_cfg["model_profiles"],
                "supporting_profiles": profiles["supporting_profiles"],
                "default_agent_id": get_default_agent_id(cfg),
                "agent_name": agent_cfg.get("agent_name", "Agent"),
                "community_center_name": cfg.get("community_center_name", "Community Center"),
                "community_center_title": cfg.get("community_center_title", "Community Center"),
                "user_profile_image": cfg.get("user_profile_image", ""),
                "agent_profile_image": agent_cfg.get("agent_profile_image", ""),
                "agents": list_companion_agents("command", selectable_only=True, cfg=cfg),
                "model_provider": model_provider,
                "model_name": model_name,
                "uploads": {
                    "images": True,
                    "documents": True,
                    "pdf": True,
                    "docx": True,
                    "max_upload_bytes": _MAX_UPLOAD_BYTES,
                },
            }
        )

    @router.post("/command/chat/stream")
    @router.post("/command/chat")
    async def command_chat(
        request: Request,
        message: str = Form(""),
        request_id: str = Form("", max_length=128),
        recording: str = Form(""),
        speech: str = Form(""),
        conversation_id: str = Form("default"),
        command_user_id: str = Form(""),
        display_name: str = Form(""),
        agent_id: str = Form(""),
        persona_id: str = Form(""),
        profile_id: str = Form(""),
        files: list[UploadFile] | None = File(default=None),
    ):
        streaming = request.url.path.endswith("/stream")
        cleaned_message = message.strip()
        cleaned_conversation_id = _command_channel_id(conversation_id)
        cleaned_command_user_id = _command_user_id(command_user_id)
        cfg = get_agent_config()
        selected_agent_id = resolve_platform_agent_id("command", agent_id, require_selectable=True, cfg=cfg)
        if not selected_agent_id:
            return JSONResponse({"ok": False, "error": "Companion unavailable."}, status_code=409)
        agent_cfg = get_companion_agent(selected_agent_id, cfg)
        try:
            persona_id, profile_id, _ = resolve_roles(agent_cfg, persona_id, profile_id)
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        cleaned_display_name = display_name.strip() or cfg.get("community_center_name", "Community Center")
        uploads = files or []

        if not cleaned_message and not uploads:
            return JSONResponse({"ok": False, "error": "Message or attachment required."}, status_code=400)

        try:
            content, attachments = await _build_user_content(cleaned_message, uploads)
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        except Exception as exc:
            logger.exception("Command upload processing failed: %s", exc)
            return JSONResponse(
                {"ok": False, "error": f"Upload processing failed: {exc}"},
                status_code=500,
            )

        context = MessageContext(
            platform="command",
            user_id=cleaned_command_user_id,
            channel_id=cleaned_conversation_id,
            request_id=request_id,
            display_name=cleaned_display_name,
            agent_id=selected_agent_id,
            persona_id=persona_id, profile_id=profile_id,
            switch_request=cleaned_message if not uploads else "",
        )
        browser_status(context, recording, speech)
        async def run_chat():
            response = await agent.handle_message(content, context)
            if streaming and getattr(response, "failed", False):
                return {"ok": False, "error": response.text}
            return {
                "ok": True,
                "agent_id": selected_agent_id,
                "agent_name": agent_cfg.get("agent_name", "Agent"),
                "agent_profile_image": agent_cfg.get("agent_profile_image", ""),
                "conversation_id": cleaned_conversation_id,
                "reply": response.text,
                "next_persona_id": context.next_persona_id,
                "attachments": attachments,
                "rate_limited": response.was_rate_limited,
                "refused": response.was_refused,
            }

        if streaming:
            return StreamingResponse(
                _chat_events(context, run_chat), media_type="application/x-ndjson",
                headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
            )
        try:
            return JSONResponse(await run_chat())
        except Exception:
            logger.exception("Command chat failed")
            return JSONResponse({"ok": False, "error": "Command chat failed."}, status_code=500)

    @router.get("/command/history")
    @router.post("/command/history")
    async def command_history(
        request: Request,
        conversation_id: str,
        command_user_id: str,
        agent_id: str = "",
        persona_id: str = "",
        profile_id: str = "",
    ) -> JSONResponse:
        cleaned_conversation_id = _command_channel_id(conversation_id)
        cleaned_command_user_id = _command_user_id(command_user_id)
        cfg = get_agent_config()
        selected_agent_id = resolve_platform_agent_id("command", agent_id, require_selectable=True, cfg=cfg)
        if not selected_agent_id:
            return JSONResponse({"ok": False, "error": "Companion unavailable."}, status_code=409)
        agent_cfg = get_companion_agent(selected_agent_id, cfg)
        engine = getattr(agent, "initiative_engine", None)
        try:
            _, _, scope = resolve_roles(agent_cfg, persona_id, profile_id)
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        if scope == selected_agent_id and request.method == "POST" and engine and command_user_id.strip() and conversation_id.strip():
            await engine.open_direct_chat(selected_agent_id, cleaned_command_user_id, cleaned_conversation_id)
        history = [] if scope is None else await agent.get_conversation_history(
            cleaned_command_user_id,
            cleaned_conversation_id,
            agent_id=scope,
            include_images=True,
        )
        return JSONResponse(
            {
                "ok": True,
                "agent_id": selected_agent_id,
                "agent_name": agent_cfg.get("agent_name", "Agent"),
                "conversation_id": cleaned_conversation_id,
                "command_user_id": cleaned_command_user_id,
                "messages": history,
                "gif_choices": gif_choices(agent_cfg.get("initiative", {})),
            }
        )

    @router.post("/command/group-chat")
    async def command_group_chat(
        message: str = Form(""),
        request_id: str = Form("", max_length=128),
        conversation_id: str = Form("default"),
        command_user_id: str = Form(""),
        display_name: str = Form(""),
        agent_ids: str = Form(""),
        files: list[UploadFile] | None = File(default=None),
    ) -> JSONResponse:
        cleaned_message = message.strip()
        images = []
        if files:
            try:
                for upload in files:
                    raw, mime, filename = await _read_upload(upload)
                    if mime not in _SUPPORTED_IMAGE_MEDIA_TYPES:
                        raise ValueError("Group chat supports image attachments only.")
                    images.append({"type": "base64", "media_type": mime, "data": base64.b64encode(raw).decode()})
            except ValueError as exc:
                return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
            cleaned_message = cleaned_message or "Shared an image"
        if not cleaned_message:
            return JSONResponse({"ok": False, "error": "Message required."}, status_code=400)

        cleaned_user_id = _command_user_id(command_user_id)
        group_channel_id = _command_group_channel_id(conversation_id)
        cfg = get_agent_config()
        user_name = display_name.strip() or cfg.get("community_center_name", "Community Center")

        selectable = list_companion_agents("command", selectable_only=True, cfg=cfg)
        selectable_ids = {a["id"] for a in selectable}
        requested = [a.strip() for a in agent_ids.split(",") if a.strip()]
        if not requested or not set(requested) <= selectable_ids:
            return JSONResponse({"ok": False, "error": "Select available group members."}, status_code=409)
        group_ids = list(dict.fromkeys(requested))
        if not agent.allow_request(cleaned_user_id):
            return JSONResponse({"ok": False, "error": "Group rate limit reached."}, status_code=429)

        agents = [get_companion_agent(aid, cfg) for aid in group_ids]
        if any(resolve_roles(a)[2] != a["id"] for a in agents):
            return JSONResponse({"ok": False, "error": "Group chat requires shared default personas. Use direct chat for private roles."}, status_code=400)
        replies = await _orchestrate_group_chat(
            agent, cleaned_message, agents, user_name, cleaned_user_id, group_channel_id,
            groups_dir=_groups_dir, request_id=request_id, images=images,
        )
        return JSONResponse(
            {"ok": True, "conversation_id": group_channel_id, "replies": replies}
        )

    @router.get("/command/group-history")
    async def command_group_history(
        conversation_id: str,
        command_user_id: str,
    ) -> JSONResponse:
        cleaned_user_id = _command_user_id(command_user_id)
        group_channel_id = _command_group_channel_id(conversation_id)
        transcript, _ = _load_group(_group_path(cleaned_user_id, group_channel_id, _groups_dir))
        messages = [
            {
                "role": "user" if entry.get("type") == "user" else "agent",
                "agent_id": entry.get("agent_id", ""),
                "name": entry.get("name", ""),
                "agent_profile_image": entry.get("profile_image", ""),
                "text": entry.get("text", ""),
                "images": entry.get("images", []),
            }
            for entry in transcript
        ]
        return JSONResponse(
            {"ok": True, "conversation_id": group_channel_id, "messages": messages}
        )

    library = LibraryStore(str(_lib_dir))
    library_cap = getattr(settings, "library_always_on_cap", 4000)

    def save_modules(existing, changes, confirmed):
        updated = {m.filename: m for m in existing}
        updated.update({m.filename: m for m in changes})
        if not confirmed:
            before = capacity_by_platform(existing, library_cap)
            after = capacity_by_platform(sorted(updated.values(), key=lambda m: m.filename), library_cap)
            warnings = []
            for platform, plan in after.items():
                skipped = set(plan["skipped"]) - set(before.get(platform, {}).get("skipped", []))
                if skipped:
                    warnings.append(f"{platform} — {', '.join(sorted(skipped))}")
            if warnings:
                return JSONResponse({"ok": False, "capacity_warning": warnings,
                                     "error": "These modules will be excluded from automatic context."},
                                    status_code=409)
        for module in changes:
            _write_library_module(module, _lib_dir)
        return None

    @router.post("/command/library-upload")
    async def command_library_upload(
        title: str = Form(""),
        description: str = Form(""),
        category: str = Form(""),
        tags: str = Form(""),
        always_on: bool = Form(False),
        platforms: str = Form(""),
        confirm_capacity: bool = Form(False),
        files: list[UploadFile] | None = File(default=None),
    ) -> JSONResponse:
        if not files:
            return JSONResponse({"ok": False, "error": "At least one document is required."}, status_code=400)
        changes, created = [], []
        for index, upload in enumerate(files):
            try:
                raw, media_type, filename = await _read_upload(upload)
                module, info = await asyncio.to_thread(
                    _prepare_library_module, raw, media_type, filename,
                    title=title.strip() if len(files) == 1 else "", description=description,
                    category=category, tags=tags, always_on=always_on, platforms=platforms)
                changes.append(module)
                created.append(info)
            except ValueError as exc:
                return JSONResponse({"ok": False, "error": str(exc), "created": [], "failed_index": index},
                                    status_code=400)

        existing = await asyncio.to_thread(library.load_all)
        ids = {m.id for m in existing}
        for module, info in zip(changes, created):
            base = module.id
            suffix = 2
            while module.id in ids or (_lib_dir / module.filename).exists():
                module.id = f"{base}-{suffix}"
                module.filename = module.id + ".md"
                suffix += 1
            ids.add(module.id)
            info.update(id=module.id, filename=module.filename)
        warning = save_modules(existing, changes, confirm_capacity)
        return warning or JSONResponse({"ok": True, "created": created})

    @router.get("/command/library")
    async def command_library_list() -> JSONResponse:
        modules = await asyncio.to_thread(library.load_all)
        return JSONResponse({"ok": True, "modules": library.list_modules(modules),
                             "capacity": capacity_by_platform(modules, library_cap)})

    @router.get("/command/library/{module_id}")
    async def command_library_get(module_id: str) -> JSONResponse:
        mod = await asyncio.to_thread(library.get_by_id, module_id)
        if mod is None:
            return JSONResponse({"ok": False, "error": f"Module '{module_id}' not found."}, status_code=404)
        html = await asyncio.to_thread(_markdown.render, mod.content)
        return JSONResponse({"ok": True, "module": {**vars(mod), "html": html}})

    @router.patch("/command/library/{module_id}")
    async def command_library_patch(module_id: str, body: _LibraryUpdateBody) -> JSONResponse:
        existing = await asyncio.to_thread(library.load_all)
        mod = next((m for m in existing if m.id == module_id), None)
        if mod is None:
            return JSONResponse({"ok": False, "error": f"Module '{module_id}' not found."}, status_code=404)
        updates = body.model_dump(exclude_none=True, exclude={"confirm_capacity"})
        if body.title is not None:
            updates["title"] = body.title.strip() or _human_title(mod.filename)
        if body.category is not None:
            updates["category"] = body.category.strip()
        if body.platforms is not None:
            updates["platforms"] = [p.strip().lower() for p in body.platforms if p.strip()]
        changed = replace(mod, **updates)
        warning = save_modules(existing, [changed], body.confirm_capacity)
        return warning or JSONResponse({"ok": True, "always_on": changed.always_on})

    @router.delete("/command/library/{module_id}")
    async def command_library_delete(module_id: str) -> JSONResponse:
        mod = _get_library_module(module_id, _lib_dir)
        if mod is None:
            return JSONResponse({"ok": False, "error": f"Module '{module_id}' not found."}, status_code=404)
        path = _lib_dir / mod.filename
        if path.exists():
            path.unlink()
        return JSONResponse({"ok": True, "deleted": mod.filename})

    return router


async def _build_user_content(message: str, files: list[UploadFile]) -> tuple[str | list[dict[str, Any]], list[dict[str, str]]]:
    blocks: list[dict[str, Any]] = []
    attachments: list[dict[str, str]] = []

    if message:
        blocks.append({"type": "text", "text": message})

    for upload in files:
        raw, media_type, filename = await _read_upload(upload)

        if media_type in _SUPPORTED_IMAGE_MEDIA_TYPES:
            blocks.append({"type": "text", "text": f"Attached image: {filename}"})
            blocks.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": media_type,
                        "data": base64.b64encode(raw).decode("ascii"),
                    },
                }
            )
            attachments.append({"name": filename, "kind": "image", "media_type": media_type})
            continue

        if _is_supported_document(media_type, filename):
            doc_payload = _extract_document_payload(raw, media_type, filename)
            decoded = doc_payload["text"].strip()
            if not decoded:
                raise ValueError(f"{filename} is empty.")
            if len(decoded) > _MAX_TEXT_DOC_CHARS:
                decoded = decoded[:_MAX_TEXT_DOC_CHARS].rstrip() + "\n\n[Document truncated for chat upload.]"
            blocks.append(
                {
                    "type": "text",
                    "text": f"Attached document: {filename}\nMedia type: {media_type}\n\n{decoded}",
                }
            )
            for image in doc_payload.get("images", [])[:_MAX_EMBEDDED_IMAGES]:
                blocks.append({"type": "text", "text": f"Embedded image from {filename}: {image['label']}"})
                blocks.append(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": image["media_type"],
                            "data": image["data"],
                        },
                    }
                )
            attachments.append(
                {
                    "name": filename,
                    "kind": "document",
                    "media_type": media_type,
                    "images": str(len(doc_payload.get("images", []))),
                    "tables": str(doc_payload.get("tables", 0)),
                }
            )
            continue

        raise ValueError(
            f"Unsupported upload type for {filename}. Supported: images plus text-like documents, PDF, and DOCX."
        )

    if not blocks:
        raise ValueError("Message or attachment required.")
    if len(blocks) == 1 and blocks[0].get("type") == "text":
        return str(blocks[0].get("text", "")), attachments
    return blocks, attachments


async def _read_upload(upload: UploadFile) -> tuple[bytes, str, str]:
    raw = await upload.read()
    media_type = upload.content_type or mimetypes.guess_type(upload.filename or "")[0] or "application/octet-stream"
    filename = upload.filename or "upload"
    if len(raw) > _MAX_UPLOAD_BYTES:
        raise ValueError(f"{filename} exceeds the 5 MB upload limit.")
    return raw, media_type, filename


def _prepare_library_module(raw, media_type, filename, *, title, description, category, tags, always_on,
                            platforms) -> tuple[LibraryModule, dict]:
    if not _is_supported_document(media_type, filename):
        raise ValueError(f"{filename} is not supported for library ingest. Use text-like documents, PDF, or DOCX.")

    doc_payload = _extract_document_payload(raw, media_type, filename)
    extracted = doc_payload["text"].strip()
    if not extracted:
        raise ValueError(f"{filename} did not contain readable text.")
    if len(extracted) > _MAX_LIBRARY_DOC_CHARS:
        extracted = extracted[:_MAX_LIBRARY_DOC_CHARS].rstrip() + "\n\n[Document truncated during library ingest.]"

    base_title = title or _human_title(filename)
    module_base = _slugify(Path(filename).stem)
    module_id = module_base
    filename_safe = f"{module_id}.md"
    parsed_tags = [part.strip() for part in tags.split(",") if part.strip()]
    parsed_platforms = [p.strip().lower() for p in platforms.split(",") if p.strip()]
    description = description.strip() or f"Imported from {filename}"

    image_lines = [
        f"- {image['label']} ({image['media_type']})"
        for image in doc_payload.get("images", [])
    ]
    header_parts = [f"Source file: {filename}"]
    if doc_payload.get("tables"):
        header_parts.append(f"Tables extracted: {doc_payload['tables']}")
    if image_lines:
        header_parts.append("Embedded images:\n" + "\n".join(image_lines))
    body = "\n\n".join(header_parts + [extracted])

    module = LibraryModule(module_id, base_title, description, always_on, parsed_platforms,
                           parsed_tags, body, len(body), filename_safe, category.strip())
    return module, {
        "title": base_title,
        "description": description,
        "category": module.category,
        "char_count": len(body),
        "always_on": always_on,
        "platforms": parsed_platforms,
        "tags": parsed_tags,
        "images": len(doc_payload.get("images", [])),
        "tables": doc_payload.get("tables", 0),
    }


def _is_supported_document(media_type: str, filename: str) -> bool:
    if media_type in _SUPPORTED_DOCUMENT_MEDIA_TYPES:
        return True
    return _is_text_document(media_type, filename)


def _is_text_document(media_type: str, filename: str) -> bool:
    if media_type.startswith("text/") or media_type in _TEXT_MEDIA_TYPES:
        return True
    suffix = (Path(filename).suffix or "").lower()
    return suffix in _TEXT_EXTENSIONS


def _extract_document_payload(raw: bytes, media_type: str, filename: str) -> dict[str, Any]:
    suffix = (Path(filename).suffix or "").lower()
    if media_type == "application/pdf" or suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise ValueError("PDF uploads require the pypdf package to be installed.") from exc

        reader = PdfReader(io.BytesIO(raw))
        page_parts: list[str] = []
        images: list[dict[str, str]] = []
        for index, page in enumerate(reader.pages, start=1):
            try:
                page_text = (page.extract_text(extraction_mode="layout") or "").strip()
            except TypeError:
                page_text = (page.extract_text() or "").strip()
            if not page_text:
                page_text = (page.extract_text() or "").strip()
            if page_text:
                page_parts.append(f"## Page {index}\n\n{page_text}")
            for image_index, image in enumerate(getattr(page, "images", []), start=1):
                media_type_guess = _image_media_type(image.name)
                if not media_type_guess:
                    continue
                image_bytes = getattr(image, "data", b"")
                if not image_bytes:
                    continue
                images.append(
                    {
                        "label": f"Page {index} image {image_index}",
                        "media_type": media_type_guess,
                        "data": base64.b64encode(image_bytes).decode("ascii"),
                    }
                )
        return {"text": "\n\n".join(page_parts), "images": images, "tables": 0}

    if media_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document" or suffix == ".docx":
        try:
            from docx import Document
        except ImportError as exc:
            raise ValueError("DOCX uploads require the python-docx package to be installed.") from exc

        doc = Document(io.BytesIO(raw))
        parts: list[str] = []
        for paragraph in doc.paragraphs:
            text = paragraph.text.strip()
            if text:
                parts.append(text)

        table_count = 0
        for table in doc.tables:
            rows: list[list[str]] = []
            for row in table.rows:
                cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
                if any(cells):
                    rows.append(cells)
            if not rows:
                continue
            table_count += 1
            parts.append(_render_markdown_table(rows, table_count))

        images: list[dict[str, str]] = []
        seen_names: set[str] = set()
        for rel in doc.part.rels.values():
            target_ref = getattr(rel, "target_ref", "") or ""
            if "/image" not in target_ref:
                continue
            image_part = getattr(rel, "target_part", None)
            if image_part is None:
                continue
            name = Path(getattr(image_part, "partname", f"image-{len(images)+1}")).name
            if name in seen_names:
                continue
            seen_names.add(name)
            media_type_guess = _image_media_type(name)
            if not media_type_guess:
                continue
            images.append(
                {
                    "label": name,
                    "media_type": media_type_guess,
                    "data": base64.b64encode(image_part.blob).decode("ascii"),
                }
            )
        return {"text": "\n\n".join(parts), "images": images, "tables": table_count}

    if _is_text_document(media_type, filename):
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("utf-8", errors="replace")
        return {"text": text, "images": [], "tables": 0}

    raise ValueError(f"Unsupported document type for {filename}.")


def _render_markdown_table(rows: list[list[str]], table_number: int) -> str:
    width = max(len(row) for row in rows)
    normalized = [row + [""] * (width - len(row)) for row in rows]
    header = normalized[0]
    divider = ["---"] * width
    body_rows = normalized[1:] or []

    lines = [f"## Table {table_number}", _markdown_row(header), _markdown_row(divider)]
    lines.extend(_markdown_row(row) for row in body_rows)
    return "\n".join(lines)


def _markdown_row(values: list[str]) -> str:
    escaped = [value.replace("|", "\\|") for value in values]
    return "| " + " | ".join(escaped) + " |"


def _image_media_type(name: str) -> str:
    guessed = mimetypes.guess_type(name)[0]
    return guessed if guessed in _SUPPORTED_IMAGE_MEDIA_TYPES else ""


def _write_library_module(module: LibraryModule, library_dir: Path) -> None:
    library_dir.mkdir(parents=True, exist_ok=True)
    fields = ("id", "title", "description", "category", "always_on", "platforms", "tags")
    front = "\n".join(f"{key}: {json.dumps(getattr(module, key), ensure_ascii=True)}" for key in fields)
    path = library_dir / module.filename
    path.write_text(f"---\n{front}\n---\n\n{module.content.strip()}\n", encoding="utf-8")


def _get_library_module(module_id: str, library_dir: Path):
    store = LibraryStore(str(library_dir))
    return store.get_by_id(module_id)


def _human_title(filename: str) -> str:
    stem = Path(filename).stem.replace("_", " ").replace("-", " ").strip()
    return stem.title() or "Imported Document"


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return slug[:64] or "library-document"


def _clean_fragment(value: str, *, fallback: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", value.strip()).strip("-")
    return cleaned[:64] or fallback


def _command_user_id(value: str) -> str:
    cleaned = _clean_fragment(value, fallback="browser")
    return f"command_user_{cleaned}"


def _command_channel_id(value: str) -> str:
    cleaned = _clean_fragment(value, fallback="default")
    return f"command_chat_{cleaned}"


# ------------------------------------------------------------------ group chat

_GROUP_MAX_TURNS = 8          # hard cap on agent turns per user message (runaway guard)
_GROUP_MAX_PER_AGENT = 2      # an agent may speak at most twice per user message
_GROUP_TRANSCRIPT_CAP = 200   # entries retained in the shared transcript file


def _command_group_channel_id(value: str) -> str:
    cleaned = _clean_fragment(value, fallback="default")
    return f"command_group_{cleaned}"


def _group_path(user_id: str, channel_id: str, groups_dir: Path) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_-]+", "_", f"{user_id}__{channel_id}")
    # Older transcript deltas can contain replies generated with private memory.
    return groups_dir / f"scoped_{safe}.json"


def _load_group(path: Path) -> tuple[list[dict], dict[str, int]]:
    if not path.exists():
        return [], {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return [], {}
    if not isinstance(data, dict):
        return [], {}
    transcript = data.get("transcript")
    cursors = data.get("cursors")
    return (
        transcript if isinstance(transcript, list) else [],
        cursors if isinstance(cursors, dict) else {},
    )


def _save_group(path: Path, transcript: list[dict], cursors: dict[str, int]) -> None:
    if len(transcript) > _GROUP_TRANSCRIPT_CAP:
        drop = len(transcript) - _GROUP_TRANSCRIPT_CAP
        transcript = transcript[drop:]
        cursors = {k: max(0, v - drop) for k, v in cursors.items()}
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps({"transcript": transcript, "cursors": cursors}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    temp.replace(path)


def _agent_aliases(agent: dict) -> set[str]:
    """Tokens that count as addressing a companion: its name and each configured
    alias/nickname (like the LSL TRIGGER_NAMES), plus @name forms and bare first names."""
    aliases: set[str] = set()
    names = [agent.get("agent_name", "")] + list(agent.get("aliases") or [])
    for raw in names:
        low = str(raw or "").strip().lower()
        if not low:
            continue
        aliases.add(low)                          # full name/alias (may contain spaces)
        aliases.add("@" + "".join(low.split()))   # @namenospace
        first = low.split()[0]
        aliases.add("@" + first)                  # @first
        if len(first) >= 3:
            aliases.add(first)                    # bare first token
    return aliases


def _agent_mention_ids(text: str, agents: list[dict], exclude_id: str = "") -> list[str]:
    """Return the ids of companions named or @mentioned in text (speaker excluded)."""
    hay = text.lower()
    tokens = set(re.findall(r"@?[a-z0-9]+", hay))
    found: list[str] = []
    for a in agents:
        aid = a["id"]
        if aid == exclude_id:
            continue
        for alias in _agent_aliases(a):
            hit = (
                bool(re.search(r"\b" + re.escape(alias) + r"\b", hay))
                if " " in alias
                else alias in tokens
            )
            if hit:
                found.append(aid)
                break
    return found


_group_locks: WeakValueDictionary[Path, asyncio.Lock] = WeakValueDictionary()


async def _orchestrate_group_chat(
    agent: AgentCore, message: str, agents: list[dict], user_name: str,
    user_id: str, channel_id: str, *, groups_dir: Path,
    request_id: str = "", images: list[dict] | None = None,
) -> list[dict]:
    path = _group_path(user_id, channel_id, groups_dir)
    async with _group_locks.setdefault(path, asyncio.Lock()):
        return await _run_group_turn(
            agent, message, agents, user_name, user_id, channel_id, groups_dir=groups_dir,
            request_id=request_id, images=images,
        )


async def _run_group_turn(
    agent: AgentCore,
    message: str,
    agents: list[dict],
    user_name: str,
    user_id: str,
    channel_id: str,
    *,
    groups_dir: Path,
    request_id: str = "",
    images: list[dict] | None = None,
) -> list[dict]:
    """Run one user message through the group: mention-routing + cascade.

    Each responder is fed the labeled transcript delta it has not yet seen and
    answered through the normal per-agent pipeline (so group turns persist into
    each companion's own agent-scoped history and feed its long-term memory).
    """
    path = _group_path(user_id, channel_id, groups_dir)
    transcript, cursors = _load_group(path)
    if request_id:
        prior = [entry for entry in transcript if entry.get("request_id") == request_id]
        if prior:
            if prior[0].get("type") != "user" or prior[0]["text"] != message:
                raise ValueError("Group request ID already used")
            return [
                dict(agent_id=entry["agent_id"], agent_name=entry["name"],
                     agent_profile_image=entry["profile_image"], text=entry["text"])
                for entry in prior if entry["type"] == "agent"
            ]

    participants_for_prompt = [{"id": user_id, "name": user_name, "type": "user"}] + [
        {
            "id": a["id"],
            "name": a.get("agent_name", "Agent"),
            "type": "agent",
            "aliases": a.get("aliases") or [],
        }
        for a in agents
    ]
    agent_by_id = {a["id"]: a for a in agents}
    audience = list(agent_by_id)

    transcript.append(
        {
            "audience": audience,
            "speaker_id": user_id,
            "request_id": request_id,
            "images": images or [],
            "name": user_name,
            "type": "user",
            "text": message,
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
    )

    # When nobody is named, every companion answers once; otherwise only the named ones.
    mentioned = _agent_mention_ids(message, agents)
    queue: deque[str] = deque(mentioned or [a["id"] for a in agents])
    per_agent: dict[str, int] = {a["id"]: 0 for a in agents}
    replies: list[dict] = []
    turns = 0

    while queue and turns < _GROUP_MAX_TURNS:
        rid = queue.popleft()
        companion = agent_by_id.get(rid)
        if companion is None or per_agent[rid] >= _GROUP_MAX_PER_AGENT:
            continue

        start = cursors.get(rid, 0)
        # Old entries lack a reliable membership record. Keep them visible
        # in human history but never replay them into a new model prompt.
        delta = [
            e for e in transcript[start:]
            if rid in e.get("audience", ()) and e.get("speaker_id") != rid
        ]
        cursors[rid] = len(transcript)
        if not delta:
            continue

        delta_text = "\n".join(f"@{e.get('name', '')}: {e.get('text', '')}" for e in delta)
        ctx = MessageContext(
            platform="command",
            user_id=user_id,
            channel_id=channel_id,
            display_name=user_name,
            agent_id=rid,
            group_participants=participants_for_prompt,
            request_id=f"{request_id}:{per_agent[rid]}" if request_id else "",
        )
        sources = [source for entry in delta for source in entry.get("images", [])]
        content = ([{"type": "text", "text": delta_text}] +
                   [{"type": "image", "source": source} for source in sources]) if sources else delta_text
        response = await agent.handle_message(content, ctx, skip_rate_limit=True)
        reply_text = (response.text or "").strip()
        if not reply_text:
            continue

        name = companion.get("agent_name", "Agent")
        image = companion.get("agent_profile_image", "")
        transcript.append(
            {
                "audience": audience,
                "speaker_id": rid,
                "request_id": request_id,
                "agent_id": rid,
                "name": name,
                "type": "agent",
                "profile_image": image,
                "text": reply_text,
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
        )
        cursors[rid] = len(transcript)
        replies.append(
            {"agent_id": rid, "agent_name": name, "agent_profile_image": image, "text": reply_text}
        )
        per_agent[rid] += 1
        turns += 1

        for mid in _agent_mention_ids(reply_text, agents, exclude_id=rid):
            if per_agent.get(mid, 0) < _GROUP_MAX_PER_AGENT and mid not in queue:
                queue.append(mid)

    _save_group(path, transcript, cursors)
    return replies
