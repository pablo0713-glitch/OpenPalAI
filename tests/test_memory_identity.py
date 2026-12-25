from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from core.agent import AgentCore, STM_MAX_ENTRIES
from core.model_adapter import ModelResponse, ToolCall
from core.persona import MessageContext
from core.tool_handlers.memory import MEMORY_CAP, USER_CAP
from memory.person_map import PersonMap


def owner_contexts(agent="a"):
    return [
        MessageContext("command", "command_1", "chat", "Alex", agent),
        MessageContext("discord", "discord_12", "discord_3", "River", agent),
        MessageContext("sl", "sl_avatar", "sl_im", "NightGarden", agent),
    ]


class IdentityTests(IsolatedAsyncioTestCase):
    async def test_owner_and_companion_context_in_tool_loop(self):
        people = PersonMap({}, canonical_owner="Alex")
        settings = SimpleNamespace(
            owner_discord_id="12", owner_sl_uuid="avatar",
            owner_discord_name="", owner_sl_name="",
            proactive_recall=False, max_tokens=256,
        )
        memory = AsyncMock()
        memory.get_facts.return_value = {}

        async def history(user, channel, *, agent_id):
            return [{"role": "user", "content": agent_id}, {"role": "assistant", "content": "ok"}]

        memory.get_history.side_effect = history
        tools = Mock(dispatch=AsyncMock(return_value="found"))
        tools.get_definitions.return_value = [{"name": "session_search"}]
        adapter = AsyncMock()
        agent = AgentCore(adapter, memory, tools, Mock(), settings, people)
        agent._load_memory_files = AsyncMock(return_value="orchid")
        agent._load_stm_bridge = AsyncMock(return_value="")
        agent._append_stm_entry = AsyncMock()
        contexts = owner_contexts() + [owner_contexts("b")[0]]
        contexts += [MessageContext("discord", uid, "dm", "River", "a")
                     for uid in ("discord_13", "discord_14")]

        with patch("core.agent.get_companion_agent", return_value={}), \
             patch("core.agent.get_identity_files_meta", return_value=[]), \
             patch("core.agent.get_identity_files_text", return_value=""), \
             patch("core.agent.build_system_prompt_blocks",
                   side_effect=lambda ctx, facts, notes, *_: [{"text": notes}]):
            for ctx in contexts:
                query = {"query": "orchid"}
                adapter.create.side_effect = [
                    ModelResponse("tool_use", "", [ToolCall("1", "session_search", query)]),
                    ModelResponse("end_turn", "yes", history_content=[{"type": "text", "text": "yes"}]),
                ]
                reply = await agent.handle_message("Remember?", ctx)
                self.assertEqual(reply.text, "yes")
                expected = ctx.user_id if ctx in contexts[-2:] else "Alex"
                self.assertEqual(ctx.person_id, expected)
                agent._load_memory_files.assert_awaited_with(expected, ctx.agent_id)
                prompt = adapter.create.await_args.kwargs
                self.assertEqual(prompt["messages"][0]["content"], ctx.agent_id)
                self.assertEqual(prompt["system"][0]["text"], "orchid")
                self.assertEqual(tools.dispatch.await_args.args[:3], ("session_search", query, ctx))
        self.assertEqual(adapter.create.await_count, 2 * len(contexts))
        print(f"Memory caps {MEMORY_CAP}/{USER_CAP}, STM {STM_MAX_ENTRIES}, "
              f"{adapter.create.await_count} fake chat calls for {len(contexts)} searches")
