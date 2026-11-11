#!/usr/bin/env python3
"""Small schema fixtures for the session-mining normalizer and consumers."""

import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from aggregate import scan
from session_parser import parse_session

_SPEC = importlib.util.spec_from_file_location("user_turns", SCRIPT_DIR / "user-turns.py")
user_turns = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(user_turns)
_DIALOGUE_SPEC = importlib.util.spec_from_file_location("extract_dialogue", SCRIPT_DIR / "extract-dialogue.py")
extract_dialogue = importlib.util.module_from_spec(_DIALOGUE_SPEC)
_DIALOGUE_SPEC.loader.exec_module(extract_dialogue)


def write_jsonl(directory, name, records):
    path = pathlib.Path(directory) / name
    path.write_text("".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records))
    return str(path)


def claude_user(text, timestamp, **extra):
    result = {"type": "user", "timestamp": timestamp, "message": {"content": [{"type": "text", "text": text}]}}
    result.update(extra)
    return result


def codex_item(item_type, timestamp, **item):
    return {"type": "event_msg", "timestamp": timestamp,
            "payload": {"type": "item_completed", "item": {"type": item_type, **item}}}


class SessionMiningTest(unittest.TestCase):
    def test_claude_counts_human_turns_and_tool_errors(self):
        records = [
            claude_user("直して", "2026-09-13T01:00:00Z", cwd="/repo/demo"),
            {"type": "assistant", "timestamp": "2026-09-13T01:00:01Z", "message": {"content": [
                {"type": "tool_use", "id": "b1", "name": "Bash", "input": {"command": "false"}},
                {"type": "tool_use", "id": "s1", "name": "Skill", "input": {"skill": "debugging"}},
            ]}},
            {"type": "user", "timestamp": "2026-09-13T01:00:02Z", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "b1", "is_error": True, "content": "failed"},
                {"type": "text", "text": "やり直して"},
            ]}},
            claude_user("内部プロンプト", "2026-09-13T01:00:03Z", origin={"kind": "agent"}),
            claude_user("<command-message>review command</command-message>\n<command-name>/review</command-name><command-args>file</command-args>", "2026-09-13T01:00:04Z"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = write_jsonl(directory, "claude.jsonl", records)
            result = scan(path)
            session = parse_session(path)
        self.assertEqual(result["parse_status"], "ok")
        self.assertEqual(result["user_turns"], 2)
        self.assertEqual(result["tool_uses"], 2)
        self.assertEqual(result["tool_errors"], {"Bash": 1})
        self.assertEqual(result["skills"], {"debugging": 1})
        self.assertEqual(result["slash"], {"/review": 1})
        self.assertEqual(len(user_turns.turns_for_session(session)[2]), 3)
        self.assertEqual(user_turns.turns_for_session(session)[2][-1][2], "/review file")

    def test_claude_queued_command_with_content_blocks_is_a_human_turn(self):
        records = [
            {"type": "attachment", "timestamp": "2026-09-13T01:00:00Z", "attachment": {
                "type": "queued_command", "prompt": [{"type": "text", "text": "画像も見て"}, {"type": "image"}]}},
        ]
        with tempfile.TemporaryDirectory() as directory:
            session = parse_session(write_jsonl(directory, "claude.jsonl", records))
        self.assertEqual([t[2] for t in user_turns.turns_for_session(session)[2]], ["画像も見て"])

    def test_codex_old_and_new_records_deduplicate_without_losing_tools(self):
        text = "Codex の履歴を調べて"
        records = [
            {"type": "session_meta", "payload": {"id": "c1", "source": "cli", "cwd": "/repo/demo"}},
            {"type": "response_item", "timestamp": "2026-09-13T01:00:10.100Z", "payload": {
                "type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]}},
            codex_item("UserMessage", "2026-09-13T01:00:10.900Z", content=[{"type": "text", "text": text}]),
            codex_item("AgentMessage", "2026-09-13T01:00:10.950Z", content=[{"type": "text", "text": text}]),
            {"type": "response_item", "timestamp": "2026-09-13T01:00:10.200Z", "payload": {
                "type": "message", "role": "user", "content": [{"type": "input_text", "text": "# AGENTS.md injected"}]}},
            codex_item("CommandExecution", "2026-09-13T01:00:11Z", id="cmd1", command=["/bin/zsh", "-lc", "printf ok"], exit_code=0),
            codex_item("FileChange", "2026-09-13T01:00:11.100Z", id="edit1", changes={"demo": {"type": "update"}}),
            {"type": "event_msg", "timestamp": "2026-09-13T01:00:10.500Z", "payload": {"type": "user_message", "message": text}},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = write_jsonl(directory, "rollout-codex.jsonl", records)
            session = parse_session(path)
            result = scan(path)
        _, _, turns = user_turns.turns_for_session(session)
        self.assertEqual(session["harness"], "codex")
        self.assertEqual(result["user_turns"], 1)
        self.assertEqual(result["tool_uses"], 2)
        self.assertEqual(len(turns), 1)
        self.assertEqual(sum(event["kind"] == "assistant" for event in session["events"]), 1)
        self.assertEqual([event["line"] for event in session["events"]], sorted(event["line"] for event in session["events"]))
        dialogue = list(extract_dialogue.normalized_lines(session, True))
        self.assertEqual([kind for _, _, kind, _ in dialogue].count("USER"), 1)
        self.assertIn("tool:Bash", [kind for _, _, kind, _ in dialogue])

    def test_nonhuman_codex_session_has_no_user_index_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_jsonl(directory, "rollout-exec.jsonl", [
                {"type": "session_meta", "payload": {"id": "e1", "source": "exec", "cwd": "/repo/demo"}},
                {"type": "event_msg", "payload": {"type": "user_message", "message": "parent supplied prompt"}},
            ])
            session = parse_session(path)
        self.assertEqual(session["source"], "agent")
        self.assertEqual(user_turns.turns_for_session(session)[2], [])

    def test_distinct_codex_turn_ids_same_second_survive(self):
        records = [
            {"type": "session_meta", "payload": {"source": "cli"}},
            {"type": "event_msg", "timestamp": "2026-09-13T01:00:10.100Z", "payload": {
                "type": "item_completed", "turn_id": "t1", "item": {"type": "UserMessage", "content": [{"type": "text", "text": "same"}]} }},
            {"type": "event_msg", "timestamp": "2026-09-13T01:00:10.200Z", "payload": {
                "type": "item_completed", "turn_id": "t2", "item": {"type": "UserMessage", "content": [{"type": "text", "text": "same"}]} }},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = write_jsonl(directory, "rollout-turns.jsonl", records)
            result = scan(path)
            output = subprocess.check_output([sys.executable, str(SCRIPT_DIR / "user-turns.py"), path], text=True)
        self.assertEqual(result["user_turns"], 2)
        self.assertEqual(sum(line.startswith(":") for line in output.splitlines()), 2)

    def test_empty_and_unavailable_transcripts_are_distinct(self):
        with tempfile.TemporaryDirectory() as directory:
            empty = pathlib.Path(directory) / "empty.jsonl"
            empty.write_text("")
            malformed = pathlib.Path(directory) / "malformed.jsonl"
            malformed.write_text("not json\n")
            metadata = write_jsonl(directory, "metadata.jsonl", [{"type": "queue-operation"}])
            self.assertEqual(parse_session(str(empty))["parse_status"], "empty")
            self.assertEqual(parse_session(str(malformed))["parse_status"], "unavailable")
            self.assertEqual(parse_session(metadata)["parse_status"], "empty")

    def test_legacy_codex_tool_calls_are_counted_without_completion_records(self):
        records = [
            {"type": "session_meta", "payload": {"source": "cli"}},
            {"type": "response_item", "timestamp": "2026-09-13T01:00:10Z", "payload": {
                "type": "custom_tool_call", "name": "exec", "call_id": "c1", "input": "run"}},
            {"type": "response_item", "timestamp": "2026-09-13T01:00:11Z", "payload": {
                "type": "function_call", "namespace": "collaboration", "name": "send_message",
                "call_id": "c2", "arguments": "{\"target\": \"/root\"}"}},
        ]
        with tempfile.TemporaryDirectory() as directory:
            result = scan(write_jsonl(directory, "rollout-legacy.jsonl", records))
        self.assertEqual(result["parse_status"], "ok")
        self.assertEqual(result["tool_uses"], 2)

    def test_codex_failed_mcp_tool_is_counted_as_error(self):
        records = [
            {"type": "session_meta", "payload": {"source": "cli"}},
            codex_item("McpToolCall", "2026-09-13T01:00:10Z", id="m1", tool="list_mcp_resources",
                       status="failed", error={"message": "unknown server"}),
            codex_item("SubAgentActivity", "2026-09-13T01:00:11Z", id="a1", status="completed"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            result = scan(write_jsonl(directory, "rollout-mcp.jsonl", records))
            session = parse_session(str(pathlib.Path(directory) / "rollout-mcp.jsonl"))
        self.assertEqual(result["tool_uses"], 2)
        self.assertEqual(result["tool_errors"], {"list_mcp_resources": 1})
        shown = list(extract_dialogue.normalized_lines(session, False))
        self.assertIn("tool:SubAgentActivity", [kind for _, _, kind, _ in shown])

    def test_unknown_transcript_format_is_unavailable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_jsonl(directory, "unknown.jsonl", [{"type": "future_record"}])
            self.assertEqual(parse_session(path)["parse_status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
