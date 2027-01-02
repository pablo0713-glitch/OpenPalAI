from concurrent.futures import ThreadPoolExecutor

import pytest

from memory.board import execute
from memory.platform_updates import sync_updates


def test_platform_updates(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENPALAI_DATA_DIR", str(tmp_path))
    path = tmp_path / "CHANGELOG.md"
    path.write_text("## Unreleased\n- First\n### Changes by commit date\n- Historical\n")
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(sync_updates, [path, path]))
    root, = execute({"action": "list", "query": "platform updates"})["items"]
    assert root["replies"] == 1
    for author in ("companion", "owner"):
        assert not execute({"action": "list", "author": author})["items"]
    thread = root["id"]
    path.write_text("## Unreleased\n- Second\n  continued\n- Third\n## Release\n- First\n- Historical\n")
    sync_updates(path)
    sync_updates(path)
    first, second = execute({"action": "list", "thread_id": thread}, "agent:iris")["items"]
    assert first["text"] == "• First"
    assert execute({"action": "read", "id": second["id"]}, "agent:iris")["text"] == (
        "• Second continued\n\n• Third")
    for post in (root, second):
        with pytest.raises(ValueError, match="permanent"):
            execute({"action": "delete", "id": post["id"]})
        with pytest.raises(ValueError, match="permanent"):
            execute({"action": "edit", "id": post["id"], "text": "Changed"})
    reply = execute({"action": "create", "thread_id": thread, "text": "Thanks"}, "agent:iris", "Iris")
    execute({"action": "delete", "id": reply["id"]})
