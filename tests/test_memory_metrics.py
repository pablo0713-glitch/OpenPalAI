import json
from types import SimpleNamespace as Obj
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from core.model_adapter import AnthropicAdapter, OpenAICompatibleAdapter, chat_usage
from interfaces.memory_browser import summarize_usage
from memory.metrics import latencies, percentiles


class UsageTests(IsolatedAsyncioTestCase):
    async def test_reported_counts_and_tool_round_peak(self):
        request = dict(system="instructions", messages=[{"role": "user", "content": "orchid"}],
                       tools=[], tool_choice={"type": "none"}, max_tokens=1024)
        client = AsyncMock()
        client.messages.create.return_value = Obj(
            usage=Obj(input_tokens=10, cache_read_input_tokens=60, cache_creation_input_tokens=20,
                      output_tokens=5), content=[Obj(type="text", text="reply")], stop_reason="end_turn")
        first = await AnthropicAdapter(client, "test").create(**request)
        self.assertEqual(first.usage["input"], 90)
        self.assertFalse(first.usage["estimated_in"])
        self.assertIsNotNone(first.usage["provider_ms"])

        with patch("core.model_adapter._OPENAI_AVAILABLE", True), patch(
                "core.model_adapter._AsyncOpenAI", create=True, return_value=client):
            adapter = OpenAICompatibleAdapter("http://localhost", "test")
        client.chat.completions.create.return_value = Obj(
            usage=Obj(prompt_tokens=120, prompt_tokens_details=Obj(cached_tokens=50), completion_tokens=9),
            choices=[Obj(message=Obj(content="reply", tool_calls=[]), finish_reason="stop")])
        second = await adapter.create(**request)
        self.assertEqual(second.usage["input"], 120)
        summary = summarize_usage(json.dumps([first.usage, second.usage]))
        self.assertEqual((summary["peak"], summary["input"], summary["output"]), (120, 210, 14))
        self.assertFalse(summary["estimated_out"])

    def test_missing_partial_and_multimodal_usage(self):
        request = {"messages": [{"type": "text", "text": "secret"},
                                {"type": "image", "source": {"data": "A"*100000}}]}
        counts = chat_usage(None, request, "ok")
        self.assertTrue(counts["estimated_in"])
        self.assertLess(counts["input"], 100)
        self.assertNotIn("secret", json.dumps(counts))
        partial = chat_usage({"usage": {"prompt_tokens": 77}}, request, "reply")
        self.assertEqual(partial["input"], 77)
        self.assertFalse(partial["estimated_in"])
        self.assertTrue(partial["estimated_out"])

    def test_nearest_rank_ignores_unmeasured_stages(self):
        self.assertEqual(percentiles(range(1, 21)), {"n": 20, "p50": 10, "p95": 19})
        row = dict(accepted_at=5, searchable_at=5.001, scoring_started=6,
                   score_saved=6.25, note_written=None)
        stats = latencies([row, dict(row, accepted_at=None)])
        self.assertEqual(stats["searchable_at"]["p95"], 1)
        self.assertEqual(stats["score_saved"]["p50"], 1250)
        self.assertEqual(stats["note_written"]["n"], 0)
