from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from core.agent import AgentCore, STM_MAX_ENTRIES
from core.model_adapter import ModelResponse, ToolCall
from core.persona import MessageContext, build_system_prompt_blocks
from core.tool_handlers.memory import MEMORY_CAP, USER_CAP
from memory.person_map import PersonMap


def owner_contexts(agent="a"):
    return [
        MessageContext("command", "command_1", "chat", "Alex", agent),
        MessageContext("discord", "discord_12", "discord_3", "River", agent, direct_message=True),
        MessageContext("sl", "sl_avatar", "sl_im", "NightGarden", agent, direct_message=True),
    ]


class IdentityTests(IsolatedAsyncioTestCase):
    async def test_owner_and_companion_context_in_tool_loop(self):
        people = PersonMap({}, canonical_owner="Alex")
        settings = SimpleNamespace(
            owner_discord_id="12", owner_sl_uuid="avatar",
            owner_discord_name="River", owner_sl_name="NightGarden",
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
        contexts += [MessageContext("discord", uid, "dm", "River", "a", direct_message=True)
                     for uid in ("discord_13", "discord_14")]

        with patch("core.agent.get_companion_agent", return_value={}), \
             patch("core.agent.get_identity_files_meta", return_value={}), \
             patch("core.agent.get_identity_files_text", return_value={}), \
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
                self.assertEqual(memory.append_turn.await_args_list[-2].args[5], ctx.display_name)
                agent._load_memory_files.assert_awaited_with(expected, ctx.agent_id, query="Remember?")
                prompt = adapter.create.await_args.kwargs
                self.assertEqual(prompt["messages"][0]["content"], ctx.agent_id)
                self.assertEqual(prompt["system"][0]["text"], "orchid")
                self.assertEqual(tools.dispatch.await_args.args[:3], ("session_search", query, ctx))
        self.assertEqual(adapter.create.await_count, 2 * len(contexts))
        print(f"Memory caps {MEMORY_CAP}/{USER_CAP}, STM {STM_MAX_ENTRIES}, "
              f"{adapter.create.await_count} fake chat calls for {len(contexts)} searches")

    async def test_names_follow_stable_accounts_after_restart(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        path = str(root / "person_map.json")
        people = PersonMap.load(path, "Alex")
        uuid = "0f2a4fb8-efc6-4bf7-9dc5-87f99d5ce8b0"
        settings = SimpleNamespace(owner_discord_id="12", owner_sl_uuid=uuid,
                                   owner_discord_name="River", owner_sl_name="NightGarden")
        agent = AgentCore(Mock(), Mock(), Mock(), Mock(), settings, people)
        contexts = owner_contexts()
        contexts[0].user_id = "command_user_browser"
        contexts[2].user_id = "sl_" + uuid
        for ctx in contexts:
            await agent._resolve_account(ctx)
            await people.update_names(ctx.user_id, preferred=ctx.platform + " nickname")
            ctx.display_name += " renamed"
            await agent._resolve_account(ctx)
            self.assertEqual(ctx.address_name, ctx.platform + " nickname")
        loaded = PersonMap.load(path, "Alex")
        for ctx in contexts:
            self.assertEqual(loaded.get_person_id(ctx.user_id), "Alex")
            names = loaded.account_names(ctx.user_id)
            self.assertEqual(names["current"], ctx.display_name)
            self.assertEqual(names["aliases"], [ctx.display_name.removesuffix(" renamed"), ctx.display_name])
            self.assertEqual(names["preferred"], ctx.address_name)
        with patch("core.persona.get_agent_config", return_value={}), \
             patch("core.persona.resolve_platform_agent_id", return_value="a"), \
             patch("core.persona.get_companion_agent", return_value={}), \
             patch("core.persona._load_identity_files", return_value="identity"):
            blocks = build_system_prompt_blocks(contexts[1], {})
        self.assertIn("discord nickname", blocks[-1]["text"])
        self.assertNotIn("sl nickname", str(blocks))

    async def test_names_alone_never_link_and_conflicts_stay_separate(self):
        people = PersonMap({"Someone": ["discord_12"]}, "Alex")
        settings = SimpleNamespace(owner_discord_id="12", owner_sl_uuid="",
                                   owner_discord_name="River", owner_sl_name="NightGarden")
        agent = AgentCore(Mock(), Mock(), Mock(), Mock(), settings, people)
        for ctx in owner_contexts()[1:]:
            await agent._resolve_account(ctx)
        self.assertEqual(people.get_person_id("discord_12"), "Someone")
        self.assertIsNone(people.get_person_id("sl_avatar"))

    async def test_unlink_overrides_config_and_isolates_later_recall(self):
        from memory.session_index import SessionIndex
        root = Path(self.enterContext(TemporaryDirectory()))
        path = str(root / "person_map.json")
        people = PersonMap.load(path, "Alex")
        people.link_user_id("Alex", "discord_12")
        people.link_user_id("Alex", "command_user_main")
        people.change_owner_link("discord_12", False)
        people = PersonMap.load(path, "Alex")
        settings = SimpleNamespace(owner_discord_id="12")
        agent = AgentCore(Mock(), Mock(), Mock(), Mock(), settings, people)
        await agent._resolve_account(owner_contexts()[1])
        self.assertIsNone(people.get_person_id("discord_12"))
        self.assertNotIn("discord_12", people.get_linked_ids("command_user_main"))
        self.assertNotEqual(people.memory_key("Alex"), "Alex")
        self.assertNotEqual(people.account_key("discord_12"), "discord_12")

        index = SessionIndex(root / "archive.db")
        for uid, role in (("discord_12", "user"), ("command_user_main", "assistant"),
                          ("command_user_main", "user")):
            sid = await index.index_turn(uid, "chat", "command", role, "orchid", "2026", "Sam", "a", audience="private")
            await index.set_importance(sid, 0.8)
        scope = dict(user_ids=("command_user_main",), agent_id="a", user_sources_only=True)
        for results in (await index.search("orchid", **scope),
                        await index.query(mode="turns", include_names=["Sam"], **scope),
                        await index.get_unconsolidated_high_importance_turns(**scope)):
            self.assertEqual([(r["user_id"],r["role"]) for r in results], [("command_user_main","user")])

    async def test_revised_history_stays_fresh_and_archive_keeps_platform_id(self):
        from memory.file_store import FileMemoryStore
        from memory.vector_store import VectorMemoryStore

        root = self.enterContext(TemporaryDirectory())
        store = FileMemoryStore(root, 20)
        uid = "discord_12"
        people = PersonMap({"Alex": [uid]}, "Alex")
        await store.append_turn(uid, "dm", "discord", "user", "old", agent_id="pal")
        people.change_owner_link(uid, False)
        key = people.account_key(uid)
        self.assertEqual(await store.get_history(key, "dm", agent_id="pal"), [])
        await store.append_turn(uid, "dm", "discord", "user", "new", agent_id="pal", history_key=key)
        self.assertEqual((await store.get_history(key, "dm", agent_id="pal"))[0]["content"], "new")
        self.assertEqual((await store.get_history(uid, "dm", agent_id="pal"))[0]["content"], "old")
        vectors = VectorMemoryStore(root)
        collection = Mock()
        collection.count.return_value = 3
        collection.query.return_value = {"documents": [[]], "metadatas": [[]], "distances": [[]]}
        with patch.object(vectors, "_get_collection", return_value=collection):
            await vectors.semantic_search("pal::Alex", "old", user_ids=("command_user_main",),
                                          user_sources_only=True)
        self.assertEqual(collection.query.call_args.kwargs["where"], {
            "$and": [{"namespace": "pal::Alex"}, {"user_id": {"$in": ["command_user_main"]}}, {"role": "user"}],
        })
