from contextlib import asynccontextmanager
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock

import pytest
from core.tool_handlers import remote


@pytest.mark.asyncio
async def test_remote_approval(monkeypatch):
    tool = Obj(name="read", description="read", inputSchema={"type": "object"})
    session = Obj(list_tools=AsyncMock(return_value=Obj(tools=[tool], nextCursor=None)),
                  call_tool=AsyncMock(return_value=Obj(content=[Obj(type="text", text="ok")], isError=False)))

    @asynccontextmanager
    async def connect(url):
        yield session

    monkeypatch.setattr(remote, "connect", connect)
    monkeypatch.setenv("OPENPALAI_MCP_URL", "https://example.org/mcp")
    item = (await remote.exchange())["tools"][0]
    selected = [{"name": "read", "id": item["id"]}]
    for platform, audience in [("discord", "private"), ("command", "public")]:
        assert not remote.approvals(Obj(platform=platform, audience=audience), {"mcp": selected})
    await remote.handle("mcp_call", {"name": "write"}, selected)
    session.call_tool.assert_not_called()
    assert "ok" in await remote.handle("mcp_call", {"name": "read"}, selected)
    tool.inputSchema["properties"] = {}
    await remote.handle("mcp_call", {"name": "read"}, selected)
    tool.inputSchema.pop("properties")
    monkeypatch.setenv("OPENPALAI_MCP_URL", "https://other.example.org/mcp")
    await remote.handle("mcp_call", {"name": "read"}, selected)
    session.call_tool.assert_awaited_once()
