from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from interfaces.community_center import create_community_center_router
from memory.library_store import LibraryStore, always_on_plan


def client_for(path, cap):
    app = FastAPI()
    settings = SimpleNamespace(library_dir=path, memory_dir=path, library_always_on_cap=cap)
    app.include_router(create_community_center_router(None, settings))
    return TestClient(app)


def test_capacity_skip_and_preview(tmp_path):
    client = client_for(tmp_path, 140)
    files = [("files", (f"{name}.md", content, "text/markdown"))
             for name, content in [("a", "One"), ("b", "x"*200), ("c", "Three")]]
    data = {"always_on": "true", "platforms": "Discord"}
    warning = client.post("/command/library-upload", files=files, data=data)
    assert warning.status_code == 409 and warning.json()["capacity_warning"] == ["discord — b"]
    assert not list(tmp_path.glob("*.md"))
    data["confirm_capacity"] = "true"
    assert client.post("/command/library-upload", files=files, data=data).is_success
    stats = client.get("/command/library").json()["capacity"]
    assert stats["command"]["used"] == 0
    modules = LibraryStore(str(tmp_path)).for_platform("discord")
    text, plan = always_on_plan(modules, 140)
    assert stats["discord"] == plan == dict(cap=140, used=len(text), included=["a", "c"], skipped=["b"])
    assert always_on_plan(modules, len(text))[0] == text
    assert not always_on_plan(modules, 0)[0]
    assert client.patch("/command/library/a", json={"title": "A"*110}).status_code == 409
    assert client.get("/command/library/a").json()["module"]["title"] == "A"
    assert client.get("/command/library/b").json()["module"]["description"] == "Imported from b.md"


def test_edit_and_safe_markdown(tmp_path):
    client = client_for(tmp_path, 4000)
    body = '# Hello\n\n**ok** <script>bad()</script> [click](javascript:bad) ![img](https://example.org/i)'
    response = client.post("/command/library-upload", files={"files": ("topic.md", body)},
                           data={"category": "Notes", "description": "First", "tags": "two words, test"})
    assert response.is_success
    url = "/command/library/topic"
    first = client.get(url).json()["module"]
    assert first["category"] == "Notes" and first["tags"] == ["two words", "test"]
    assert first["description"] == "First"
    html = first["html"]
    assert "<h1>Hello</h1>" in html and "<strong>ok</strong>" in html
    assert "<script" not in html and "<img" not in html and 'href="javascript:' not in html
    edits = dict(category="History", title='A "title"', description="Line one\n---\nalways_on: true",
                 tags=["two words"], platforms=["command"])
    assert client.patch(url, json=edits).is_success
    after = client.get(url).json()["module"]
    assert all(after[key] == value for key, value in edits.items())
    assert after["content"] == first["content"] and not after["always_on"]
    assert client.patch(url, json={"always_on": True}).is_success
    assert client.get(url).json()["module"]["category"] == "History"
    assert client.patch(url, json={"title": "", "category": "", "description": ""}).is_success
    assert client.get(url).json()["module"]["title"] == "Topic"
