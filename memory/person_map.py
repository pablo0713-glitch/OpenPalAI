from __future__ import annotations

import asyncio
import json
import tempfile
import secrets
from functools import wraps
import os
import shutil
from pathlib import Path
from typing import Optional

LEGACY_CANONICAL_OWNER_ID = "SL_Notes"
COMMAND_USER_PREFIX = "command_user_"


def canonical_owner_id(name: str | None) -> str:
    cleaned = (name or "").strip()
    return cleaned or LEGACY_CANONICAL_OWNER_ID


def migrate_owner_identity(
    person_map_path: str | Path,
    canonical_id: str,
    *,
    memory_dir: str | Path | None = None,
    notes_dir: str | Path | None = None,
) -> None:
    """Move legacy owner identity data to the canonical Community Center name."""
    canonical_id = canonical_owner_id(canonical_id)
    path = Path(person_map_path)
    if not path.exists():
        return

    try:
        data: dict[str, list[str]] = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return

    owner_aliases = [LEGACY_CANONICAL_OWNER_ID, "Command Center", "Community Center"]
    old_keys = [key for key in owner_aliases if key != canonical_id and key in data]
    if not old_keys:
        return

    merged = list(data.get(canonical_id, []))
    for old_key in old_keys:
        for uid in data.get(old_key, []):
            if uid not in merged:
                merged.append(uid)
        data.pop(old_key, None)
    data[canonical_id] = merged
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    for base in [Path(notes_dir) if notes_dir else None]:
        if base is not None:
            _merge_dirs(base, old_keys, canonical_id)

    if memory_dir:
        memory_base = Path(memory_dir)
        _merge_dirs(memory_base, old_keys, canonical_id)
        agents_dir = memory_base / "agents"
        if agents_dir.exists():
            for agent_dir in agents_dir.iterdir():
                if agent_dir.is_dir():
                    _merge_dirs(agent_dir, old_keys, canonical_id)


def _merge_dirs(base: Path, old_keys: list[str], canonical_id: str) -> None:
    dest = base / _safe_path_part(canonical_id)
    for old_key in old_keys:
        src = base / _safe_path_part(old_key)
        if not src.exists() or src == dest:
            continue
        if not dest.exists():
            shutil.move(str(src), str(dest))
            continue
        for child in src.iterdir():
            target = dest / child.name
            if not target.exists():
                shutil.move(str(child), str(target))
        shutil.rmtree(str(src), ignore_errors=True)


def _safe_path_part(value: str) -> str:
    return value.replace("/", "_").replace(":", "_")


def _save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False)
    try:
        with tmp:
            json.dump(data, tmp, indent=2, ensure_ascii=False)
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def stable_links(method):
    """Do not allow a manual reassignment during a chat or consolidation pass."""
    @wraps(method)
    async def run(self, *args, **kwargs):
        people = self._person_map
        if people is None:
            return await method(self, *args, **kwargs)
        people.active += 1
        try:
            return await method(self, *args, **kwargs)
        finally:
            people.active -= 1
    return run


class PersonMap:
    """
    Maps canonical person IDs to all their platform-specific user_ids.

    The source of truth is data/person_map.json:
        {
          "pablorios": [
            "discord_1090657639781912677",
            "sl_0f2a4fb8-efc6-4bf7-9dc5-87f99d5ce8b0"
          ]
        }

    A PersonMap with no entries is valid — it just means no cross-platform
    linking is configured yet.
    """

    def __init__(
        self,
        data: dict[str, list[str]],
        canonical_owner: str = "",
        path: str | Path | None = None,
    ) -> None:
        self._canonical_owner = canonical_owner_id(canonical_owner)
        self._base = data
        self.active = 0
        self._path = Path(path) if path else None
        self._names_path = self._path.with_suffix(".names.json") if self._path else None
        self._names = {}
        self._name_lock = asyncio.Lock()
        if self._names_path and self._names_path.is_file():
            self._names = json.loads(self._names_path.read_text(encoding="utf-8"))
        self._links_path = self._path.with_suffix(".links.json") if self._path else None
        self._links = {"overrides": {}, "revisions": {}}
        if self._links_path and self._links_path.exists():
            self._links = json.loads(self._links_path.read_text(encoding="utf-8"))
        self._reindex()

    def _reindex(self):
        self._by_person = {pid: [] for pid in self._base}
        self._by_user: dict[str, str] = {}
        for person_id, user_ids in self._base.items():
            for uid in user_ids:
                self._by_user[uid] = person_id
        for uid, linked in self._links["overrides"].items():
            if linked:
                self._by_user[uid] = self._canonical_owner
            else:
                self._by_user.pop(uid, None)
        for uid, pid in self._by_user.items():
            self._by_person.setdefault(pid, []).append(uid)

    def vector_sources(self, accounts: tuple[str, ...]) -> tuple[str, ...]:
        """Historical collection names locate records. Only current account IDs grant access."""
        sources = dict.fromkeys(accounts)
        for person, members in self._base.items():
            if any(uid in accounts for uid in members):
                sources[person] = None
        if any(self.manual(uid) for uid in accounts):
            sources[self._canonical_owner] = None
        return tuple(sources)

    def detached_accounts(self) -> list[str]:
        return [uid for uid, linked in self._links["overrides"].items() if not linked]

    def manual(self, uid: str) -> bool:
        return uid in self._links["overrides"]

    def memory_key(self, person: str) -> str:
        # Old summaries and interrupted writes stay in their original directories.
        return self._links["revisions"].get(person, person)

    def account_key(self, uid: str) -> str:
        person = self.get_person_id(uid) or uid
        key = self._links["revisions"].get(person) or self._links["revisions"].get(uid)
        return f"{uid}_{key}" if key else uid

    def user_sources_only(self, person: str) -> bool:
        """Old assistant turns may quote a departed account, even inside another chat."""
        revisions = self._links["revisions"]
        return person in revisions or any(uid in revisions for uid in self._by_person.get(person, ()))

    def change_owner_link(self, uid: str, linked: bool) -> None:
        if self.active or not uid.startswith(("discord_", "sl_")):
            raise ValueError("Account cannot be changed now")
        old = self.get_person_id(uid)
        if linked == (old == self._canonical_owner) or uid in self._by_person:
            raise ValueError("Conflicting account mapping")
        revisions = self._links["revisions"].copy()
        # Departure can leave both the original person and the departing user
        # with summaries of each other's conversations. Never reactivate them.
        if old:
            for key in (old, uid):
                revisions[key] = "revision_" + secrets.token_hex(12)
        updated = {"overrides": {**self._links["overrides"], uid: linked},
                   "revisions": revisions}
        if self._links_path:
            _save_json(self._links_path, updated)
        self._links = updated
        self._reindex()

    @classmethod
    def load(cls, path: str, canonical_owner: str = "") -> "PersonMap":
        if not os.path.exists(path):
            return cls({}, canonical_owner, path)
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return cls(data, canonical_owner, path)

    def account_names(self, user_id: str) -> dict:
        """Names are presentation data only. Never use them to authorize a link."""
        record = self._names.get(user_id, {})
        aliases = list(record.get("aliases", []))
        return {"aliases": aliases, "current": aliases[-1] if aliases else "",
                "preferred": record.get("preferred", "")}

    async def update_names(self, user_id: str, *, observed: str = "", preferred: str | None = None):
        async with self._name_lock:
            record = self.account_names(user_id)
            aliases = record["aliases"]
            name = " ".join(observed.split())[:128]
            if name and name != record["current"]:
                aliases = [alias for alias in aliases if alias != name] + [name]
            value = record["preferred"] if preferred is None else " ".join(preferred.split())[:128]
            updated = {"aliases": aliases[-20:], "preferred": value}
            if updated == self._names.get(user_id):
                return
            names = {**self._names, user_id: updated}
            if self._names_path:
                await asyncio.to_thread(_save_json, self._names_path, names)
            self._names = names

    def get_person_id(self, user_id: str) -> Optional[str]:
        """Return the canonical person name for a platform user_id, or None."""
        if user_id.startswith(COMMAND_USER_PREFIX):
            return self._canonical_owner
        return self._by_user.get(user_id)

    def get_linked_ids(self, user_id: str) -> list[str]:
        """All user_ids for the same person, excluding the given one."""
        person_id = self.get_person_id(user_id)
        if person_id is None:
            return []
        return [uid for uid in self._by_person.get(person_id, []) if uid != user_id]

    def get_person_user_ids(self, person_id: str) -> list[str]:
        """All user_ids linked to a person."""
        return list(self._by_person.get(person_id, []))

    def all_persons(self) -> list[str]:
        return list(self._by_person.keys())

    def canonical_owner(self) -> str:
        return self._canonical_owner

    def link_user_id(self, person_id: str, user_id: str) -> bool:
        """Persistently link a platform user_id to a canonical person."""
        person_id = canonical_owner_id(person_id)
        if not user_id or self.manual(user_id) or self._by_user.get(user_id) == person_id:
            return False
        data = {key: [uid for uid in ids if uid != user_id] for key, ids in self._base.items()}
        data.setdefault(person_id, []).append(user_id)
        if self._path:
            _save_json(self._path, data)
        self._base = data
        self._reindex()
        return True
