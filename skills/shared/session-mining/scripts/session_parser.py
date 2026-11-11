#!/usr/bin/env python3
"""Normalize Claude and Codex transcript records for the mining scripts."""

import json
import os
import re


SKIP_USER = (
    "Base directory for this skill",
    "This session is being continued",
    "[Request interrupted",
    "[SYSTEM NOTIFICATION",
    "<task-notification>",
)


def squash(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def text_parts(content):
    if isinstance(content, str):
        return content
    return "".join(
        str(part.get("text", ""))
        for part in content or []
        if isinstance(part, dict) and isinstance(part.get("text"), str)
    )


def result_body(content):
    if isinstance(content, list):
        content = " ".join(
            str(part.get("text", "")) for part in content if isinstance(part, dict)
        )
    return squash(content)


def injected_user(text):
    text = str(text or "").strip()
    if re.search(r"<command-name>/?[\w:-]+</command-name>", text):
        return False
    return (
        not text
        or text.startswith("<")
        or text.startswith("# AGENTS.md")
        or any(marker in text for marker in SKIP_USER)
    )


def _event(kind, line, record, **values):
    event = {
        "kind": kind,
        "line": line,
        "timestamp": record.get("timestamp") or "",
    }
    event.update(values)
    return event


def _session(harness, path, events, status, session_id=None, repo=None, title=None, source=None):
    return {
        "harness": harness,
        "session_id": session_id or os.path.basename(path),
        "repo": repo,
        "title": title,
        "source": source,
        "events": events,
        "parse_status": status,
    }


def _codex_message(kind, line, record, payload, item, text, source_record):
    return _event(
        kind,
        line,
        record,
        text=text,
        identity=_codex_identity(record, payload, item, text, kind),
        source_record=source_record,
    )


def _append_codex_message(events, kind, line, record, payload, item, text, source_record, human=None):
    if not text or (kind == "user" and injected_user(text)):
        return
    event = _codex_message(kind, line, record, payload, item, text, source_record)
    if human is not None:
        event["human"] = human
    events.append(event)


def _codex_command(events, line, record, item):
    command = item.get("command") or ""
    if isinstance(command, list):
        command = command[-1] if command[:2] == ["/bin/zsh", "-lc"] else " ".join(command)
    events.append(_event("tool_use", line, record, tool_id=item.get("id"), tool_name="Bash", input={"command": command}))
    if item.get("exit_code") not in (None, 0):
        body = result_body(item.get("aggregated_output"))
        events.append(_event("tool_result", line, record, tool_id=item.get("id"), tool_name="Bash",
                             text=f"exit {item.get('exit_code')} {body}".strip(), error=True))


def _codex_legacy_tool(line, record, payload):
    name = payload.get("name") or "?"
    if payload.get("type") == "function_call" and payload.get("namespace"):
        name = f"{payload['namespace']}.{name}"
    arguments = payload.get("arguments")
    if arguments:
        try:
            arguments = json.loads(arguments)
        except (TypeError, ValueError):
            arguments = {"arguments": arguments}
    else:
        arguments = {"input": payload.get("input")} if payload.get("input") else {}
    return _event("tool_use", line, record, tool_id=payload.get("call_id") or payload.get("id"),
                  tool_name=name, input=arguments)


def _read(path):
    try:
        with open(path, errors="replace") as fh:
            records = []
            invalid = 0
            for line, raw in enumerate(fh, 1):
                try:
                    records.append((line, json.loads(raw)))
                except (TypeError, ValueError):
                    invalid += 1
            return records, invalid, None
    except (OSError, UnicodeError) as exc:
        return [], 0, str(exc)


def _harness(path, records):
    normalized = os.path.abspath(os.path.expanduser(path))
    if "/.codex/sessions/" in normalized or os.path.basename(path).startswith("rollout-"):
        return "codex"
    if any(
        record.get("type") in {"session_meta", "response_item", "turn_context", "world_state"}
        or "payload" in record
        for _, record in records
    ):
        return "codex"
    return "claude"


def _claude(path, records, invalid, read_error):
    events = []
    pending = {}
    title = None
    session_id = None
    repo = None
    recognized = False
    for line, record in records:
        session_id = session_id or record.get("sessionId") or record.get("session_id")
        repo = repo or os.path.basename(record.get("cwd") or "")
        if record.get("type") == "ai-title":
            recognized = True
            title = record.get("aiTitle")
        if record.get("isSidechain") or record.get("isMeta") or record.get("isCompactSummary"):
            continue
        kind = record.get("type")
        if kind in ("queue-operation", "user", "assistant", "attachment"):
            recognized = True
        if kind == "attachment":
            attachment = record.get("attachment") or {}
            prompt = text_parts(attachment.get("prompt")) if attachment.get("type") == "queued_command" else ""
            if prompt and not injected_user(prompt):
                events.append(_event("user", line, record, text=prompt, human=True))
            continue
        if kind not in ("user", "assistant"):
            continue
        content = (record.get("message") or {}).get("content")
        if kind == "assistant":
            if record.get("isApiErrorMessage"):
                events.append(_event("api_error", line, record))
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text" and block.get("text"):
                    events.append(_event("assistant", line, record, text=block["text"]))
                elif block.get("type") == "tool_use":
                    tool_id = block.get("id")
                    pending[tool_id] = block.get("name")
                    events.append(
                        _event(
                            "tool_use",
                            line,
                            record,
                            tool_id=tool_id,
                            tool_name=block.get("name") or "?",
                            input=block.get("input") or {},
                        )
                    )
            continue
        if isinstance(content, list):
            for block in content:
                if not isinstance(block, dict) or block.get("type") != "tool_result":
                    continue
                body = result_body(block.get("content"))
                events.append(
                    _event(
                        "tool_result",
                        line,
                        record,
                        tool_id=block.get("tool_use_id"),
                        tool_name=pending.get(block.get("tool_use_id"), "?"),
                        text=body,
                        error=bool(block.get("is_error")),
                    )
                )
        text = text_parts(content).strip()
        origin = (record.get("origin") or {}).get("kind")
        human = origin in (None, "human") and record.get("promptSource") != "sdk"
        if text and human and not injected_user(text):
            events.append(_event("user", line, record, text=text, human=True))
    return _session(
        "claude",
        path,
        events,
        _status(records, invalid, read_error, events, recognized),
        session_id=session_id or os.path.basename(path)[:-6],
        repo=repo,
        title=title,
        source="human" if any(event.get("human") for event in events) else None,
    )


def _codex_text(content):
    return text_parts(content)


def _codex_identity(record, payload, item, text, kind):
    metadata = payload.get("internal_chat_message_metadata_passthrough") or {}
    turn_id = payload.get("turn_id") or metadata.get("turn_id")
    timestamp = record.get("timestamp") or ""
    identities = []
    if turn_id:
        identities.append(("turn", kind, turn_id, squash(text)))
    if item.get("id"):
        identities.append(("item", kind, item["id"], squash(text)))
    if timestamp:
        # response_item and item_completed are usually a few milliseconds apart.
        identities.append(("time", kind, timestamp[:19], squash(text)))
    if not identities:
        identities.append(("line", kind, record.get("ordinal"), squash(text)))
    return identities


def _deduplicate(events):
    # A turn is serialized as response_item, event_msg, and item_completed in
    # different Codex versions. Prefer the completion record and retain its line.
    priority = {"item_completed": 0, "user_message": 1, "response_item": 2}
    chosen = {}
    aliases = {}
    has_strong_identity = {}
    passthrough = []
    for event in events:
        identities = event.pop("identity", None)
        if identities is None:
            passthrough.append(event)
            continue
        if not isinstance(identities, list):
            identities = [identities]
        strong = [key for key in identities if key[0] in ("turn", "item")]
        strong_match = next((aliases[key] for key in strong if key in aliases), None)
        any_match = next((aliases[key] for key in identities if key in aliases), None)
        # A time alias bridges old records without IDs, but must not merge two
        # different ID-bearing turns that happen in the same second.
        canonical = strong_match or (
            None if strong and any_match and has_strong_identity.get(any_match) else any_match
        )
        if canonical is None:
            canonical = identities[0]
            chosen[canonical] = event
            has_strong_identity[canonical] = bool(strong)
        elif priority.get(event.get("source_record"), 9) < priority.get(
            chosen[canonical].get("source_record"), 9
        ):
            chosen[canonical] = event
        has_strong_identity[canonical] = has_strong_identity.get(canonical, False) or bool(strong)
        for key in identities:
            aliases[key] = canonical
    yield from sorted([*passthrough, *chosen.values()], key=lambda event: event["line"])


def _codex(path, records, invalid, read_error):
    events = []
    source = None
    session_id = None
    repo = None
    item_tools = []
    legacy_tools = []
    has_completed_command = False
    recognized = False
    for line, record in records:
        payload = record.get("payload") or {}
        top_type = record.get("type")
        payload_type = payload.get("type")
        if top_type == "session_meta":
            recognized = True
            source = payload.get("source")
            session_id = payload.get("id") or payload.get("session_id")
            repo = os.path.basename(payload.get("cwd") or "")
            continue
        if top_type == "event_msg" and payload_type == "user_message":
            recognized = True
            _append_codex_message(events, "user", line, record, payload, {},
                                  str(payload.get("message") or "").strip(), "user_message",
                                  human=source == "cli")
            continue
        if top_type == "event_msg" and payload_type == "turn_aborted":
            recognized = True
            events.append(_event("interrupt", line, record))
            continue
        if top_type == "response_item" and payload_type == "message":
            recognized = True
            role = payload.get("role")
            text = _codex_text(payload.get("content")).strip()
            if role in ("user", "assistant"):
                _append_codex_message(events, role, line, record, payload, {}, text, "response_item",
                                      human=source == "cli" if role == "user" else None)
            continue
        if top_type == "response_item" and payload_type in ("custom_tool_call", "function_call"):
            recognized = True
            legacy_tools.append(_codex_legacy_tool(line, record, payload))
            continue
        if top_type != "event_msg" or payload_type != "item_completed":
            continue
        recognized = True
        item = payload.get("item") or {}
        item_type = item.get("type")
        if item_type in ("UserMessage", "AgentMessage"):
            kind = "user" if item_type == "UserMessage" else "assistant"
            _append_codex_message(events, kind, line, record, payload, item,
                                  _codex_text(item.get("content")).strip(), "item_completed",
                                  human=source == "cli" if kind == "user" else None)
        elif item_type == "CommandExecution":
            has_completed_command = True
            _codex_command(events, line, record, item)
        elif item_type in {
            "FileChange",
            "McpToolCall",
            "SubAgentActivity",
            "CollabAgentToolCall",
            "ImageView",
        }:
            tool_name = item.get("tool") or item_type
            item_tools.append(
                _event(
                    "tool_use",
                    line,
                    record,
                    tool_id=item.get("id"),
                    tool_name=tool_name,
                    input=item,
                )
            )
            error = item.get("error")
            if item.get("status") in ("failed", "error") or error:
                message = error.get("message") if isinstance(error, dict) else error
                item_tools.append(
                    _event(
                        "tool_result",
                        line,
                        record,
                        tool_id=item.get("id"),
                        tool_name=tool_name,
                        text=result_body(message),
                        error=True,
                    )
                )
        elif item_type == "ContextCompaction":
            continue
    events.extend(item_tools)
    if not has_completed_command:
        events.extend(legacy_tools)
    events = list(_deduplicate(events))
    if source == "cli":
        source_name = "human"
    elif source:
        source_name = "agent"
    else:
        source_name = None
    return _session(
        "codex",
        path,
        events,
        _status(records, invalid, read_error, events, recognized),
        session_id=session_id or os.path.basename(path).removeprefix("rollout-")[:-6],
        repo=repo,
        source=source_name,
    )


def _status(records, invalid, read_error, events, recognized):
    if read_error:
        return "unavailable"
    if not records and invalid:
        return "unavailable"
    return "ok" if events else "empty" if recognized else "unavailable"


def parse_session(path):
    records, invalid, read_error = _read(path)
    if read_error:
        result = _session(
            "codex" if os.path.basename(path).startswith("rollout-") else "claude",
            path,
            [],
            "unavailable",
        )
        result["error"] = read_error
        return result
    if not records and invalid:
        return _session(
            "codex" if os.path.basename(path).startswith("rollout-") else "claude",
            path,
            [],
            "unavailable",
        )
    if not records:
        return _session("claude", path, [], "empty")
    parser = _codex if _harness(path, records) == "codex" else _claude
    return parser(path, records, invalid, read_error)
