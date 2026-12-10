"""Synthetic checks; no external LLM, session discovery, or thesis data."""

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from dx_mcp.adapters import codex, normalized, opencode
from dx_mcp.engine import Engine, fragment_steps


def sample():
    return {"task": "Implement deduplication preserving first occurrence.",
            "harness": "synthetic", "model": "example", "session_id": "test",
            "steps": [{"step": 0, "thought": "I will track seen values in a set.",
                       "action": "seen = set()", "observation": ""}]}


def decision():
    return {"category": "D5", "visibility": "Explicit", "summary": "Track seen values in a set.",
            "evidence": [{"step": 0, "field": "thought", "quote": "track seen values in a set"}]}


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)
        self.engine = Engine(self.workspace, 8000)

    def tearDown(self):
        self.temp.cleanup()

    def test_save_resume_idempotence_and_input_unchanged(self):
        source = self.workspace / "source.json"
        original = json.dumps(sample())
        source.write_text(original, encoding="utf-8")
        pending = self.engine.start_file("source.json", "normalized", "test-extractor")
        self.assertEqual(pending["state"], "annotate_chunk")
        done = self.engine.submit(pending["analysis_id"], 1, [decision()])
        self.assertEqual(done["state"], "complete")
        self.assertEqual(done["decision_count"], 1)
        self.assertEqual(Engine(self.workspace, 8000).get(done["analysis_id"])["state"], "complete")
        self.assertEqual(self.engine.submit(done["analysis_id"], 1, [decision()])["decision_count"], 1)
        self.assertEqual(self.engine.start_file("source.json", "normalized", "test-extractor")["analysis_id"], done["analysis_id"])
        self.assertEqual(source.read_text(encoding="utf-8"), original)
        with self.assertRaises(ValueError):
            self.engine.submit(done["analysis_id"], 1, [])

    def test_validation_does_not_lose_progress(self):
        pending = self.engine.start(sample(), "test")
        for field, value in (("category", "D9"), ("visibility", "Unavailable"), ("category", ["D1", "D2"])):
            item = decision()
            item[field] = value
            result = self.engine.submit(pending["analysis_id"], 1, [item])
            self.assertEqual(result["state"], "validation_error")
            self.assertFalse(result["saved"])
        item = decision()
        item["evidence"][0]["quote"] = "invented evidence"
        result = self.engine.submit(pending["analysis_id"], 1, [item])
        self.assertEqual(result["state"], "validation_error")
        self.assertEqual(self.engine.get(pending["analysis_id"])["chunks_saved"], 0)
        self.assertEqual(self.engine.submit(pending["analysis_id"], 1, [decision()])["state"], "complete")

    def test_multi_chunk_resume_and_no_truncation(self):
        data = sample()
        data["steps"][0]["action"] = "0123456789" * 4000
        chunks = fragment_steps(normalized(data)["steps"], 8000)
        recovered = "".join(f["text"] for group in chunks for f in group if f["field"] == "action")
        self.assertEqual(recovered, data["steps"][0]["action"])
        first = self.engine.start(data, "test")
        self.assertGreater(first["chunk_count"], 1)
        with self.assertRaises(ValueError):
            self.engine.submit(first["analysis_id"], 2, [])
        state = self.engine.submit(first["analysis_id"], 1, [decision()])
        self.assertEqual(state["chunk_number"], 2)
        restarted = Engine(self.workspace, 8000)
        state = restarted.get(first["analysis_id"])
        while state["state"] != "complete":
            state = restarted.submit(first["analysis_id"], state["chunk_number"], [])
        self.assertEqual(state["decision_count"], 1)

    def test_workspace_and_identity(self):
        with self.assertRaises(ValueError):
            self.engine.start_file("../other.json", "normalized", "test")
        with self.assertRaises(ValueError):
            self.engine.get("../escape")
        with self.assertRaises(ValueError):
            self.engine.start({**sample(), "task": ""}, "test")
        with self.assertRaises(ValueError):
            self.engine.start({**sample(), "steps": []}, "test")
        first = self.engine.start(sample(), "one")
        second = self.engine.start(sample(), "two")
        self.assertNotEqual(first["analysis_id"], second["analysis_id"])

    def test_escaping_and_partial_label(self):
        data = sample()
        data["steps"][0]["action"] = '<script>alert("source")</script>'
        state = self.engine.start(data, "test")
        html = Path(state["html_path"]).read_text(encoding="utf-8")
        self.assertIn("Partial", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertIn("Content-Security-Policy", html)
        self.assertIn('id="step-0"', html)
        self.assertEqual(self.engine.submit(state["analysis_id"], 1, [])["state"], "complete")
        Path(state["html_path"]).unlink()
        self.engine.get(state["analysis_id"])
        self.assertTrue(Path(state["html_path"]).exists())


class AdapterTests(unittest.TestCase):
    def test_duplicate_step_ids_rejected(self):
        data = sample()
        data["steps"] *= 2
        with self.assertRaises(ValueError):
            normalized(data)

    def test_opencode_tool_parts_and_analysis_exclusion(self):
        messages = [
            {"info": {"role": "user"}, "parts": [{"type": "text", "text": "Make a test."}]},
            {"info": {"role": "assistant", "modelID": "test"}, "parts": [
                {"type": "text", "text": "I will test an empty input."},
                {"type": "tool", "tool": "bash", "state": {"input": {"command": "test"}, "output": "passed"}}]},
            {"info": {"role": "user"}, "parts": [{"type": "text", "text": "/show_dx"}]},
            {"info": {"role": "assistant"}, "parts": [{"type": "text", "text": "EXCLUDED ANALYSIS"}]},
        ]
        data = opencode({"info": {"id": "ses-example"}, "messages": messages})
        self.assertEqual(len(data["steps"]), 2)
        self.assertEqual(data["steps"][1]["observation"], "passed")
        self.assertNotIn("EXCLUDED", json.dumps(data))

    def test_codex_pairs_calls_without_duplicate_event_messages(self):
        data = codex([
            {"type": "session_meta", "payload": {"id": "saved-test"}},
            {"type": "turn_context", "payload": {"model": "test-model"}},
            {"type": "response_item", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Build a helper."}]}},
            {"type": "response_item", "payload": {"type": "function_call", "call_id": "c1", "name": "exec_command", "arguments": '{"cmd":"test"}'}},
            {"type": "response_item", "payload": {"type": "function_call_output", "call_id": "c1", "output": "passed"}},
            {"type": "event_msg", "payload": {"type": "agent_message", "message": "duplicate"}},
            {"type": "response_item", "payload": {"type": "reasoning", "encrypted_content": "secret"}},
        ])
        self.assertEqual(len(data["steps"]), 1)
        self.assertEqual(data["steps"][0]["observation"], "passed")
        self.assertNotIn("secret", json.dumps(data))
        self.assertEqual(data["model"], "test-model")


class ProtocolTests(unittest.TestCase):
    def test_stdio_handshake_tools_and_synthetic_end_to_end(self):
        async def check(folder):
            params = StdioServerParameters(command=sys.executable,
                                          args=["-m", "dx_mcp", "--workspace", folder],
                                          env=dict(os.environ))
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    initialized = await session.initialize()
                    self.assertIn("DX", initialized.serverInfo.name)
                    self.assertIn("host model", initialized.instructions)
                    tools = await session.list_tools()
                    self.assertEqual(len(tools.tools), 5)
                    info = await session.call_tool("dx_info", {})
                    self.assertFalse(info.isError)
                    started = await session.call_tool("dx_prepare_analysis", {
                        "source_path": "example.json", "source_format": "normalized", "extractor_model": "synthetic-test"})
                    self.assertFalse(started.isError)
                    payload = json.loads(started.content[0].text)
                    submitted = await session.call_tool("dx_submit_analysis_chunk", {
                        "analysis_id": payload["analysis_id"], "chunk_number": 1, "decisions": [decision()]})
                    self.assertFalse(submitted.isError)
                    result = json.loads(submitted.content[0].text)
                    self.assertEqual(result["state"], "complete")
                    self.assertTrue(Path(result["html_path"]).is_file())

        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "example.json").write_text(json.dumps(sample()), encoding="utf-8")
            async def bounded_check():
                async with asyncio.timeout(25):
                    await check(folder)
            asyncio.run(bounded_check())


if __name__ == "__main__":
    unittest.main()
