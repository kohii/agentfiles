#!/usr/bin/env python3
"""Claude Code Stop / PreToolUse hook: send English text to the user back to be rewritten in Japanese.

In long sessions the replies drift into English after stretches of English tool
output, and once a few replies are English the next ones follow. The language
setting alone does not pull them back; a correction from the user does. This
hook makes that correction once per reply (Stop), and for every AskUserQuestion
call whose first question has no Japanese (PreToolUse).

Only the first and last sentences of the prose are judged, and code, quotes,
tables and URLs are not prose, so an English draft placed in a code block or a
quote passes. The user's prompt is not looked at: even a prompt in English
("ok", "commit") expects a reply in Japanese.
"""

import json
from pathlib import Path
import re
import sys


MESSAGE = (
    "ユーザー向けの文が英語になっている。同じ内容を日本語で書き直す。"
    "英文の成果物（メールの下書きなど）そのものは、コードブロックか引用に入れれば英語のままでよい。"
)
QUESTION_MESSAGE = "質問が英語になっている。同じ内容を日本語で書き直して聞き直す。"
MIN_LETTERS = 20  # short replies ("OK", a command name) say too little to judge
MAX_JAPANESE_RATIO = 0.1  # an English sentence may still name a Japanese term

JAPANESE = re.compile(r"[぀-ヿ㐀-鿿ｦ-ﾟ]")
LATIN = re.compile(r"[A-Za-z]")
NOT_PROSE = [
    re.compile(r"```.*?(```|\Z)", re.S),
    re.compile(r"`[^`\n]*`"),
    re.compile(r"「[^」\n]*」"),  # a quoted Japanese name inside an English sentence
    re.compile(r"^\s*>.*$", re.M),
    re.compile(r"^\s*\|.*$", re.M),
    re.compile(r"https?://\S+"),
    re.compile(r"(?:~|\.{0,2})/[\w./@-]+"),
]
SENTENCE_END = re.compile(r"\n|(?<=[。！？])|(?<=[.!?])\s")


def prose(text):
    for pattern in NOT_PROSE:
        text = pattern.sub(" ", text)
    return text


def is_english_sentence(sentence):
    japanese, latin = len(JAPANESE.findall(sentence)), len(LATIN.findall(sentence))
    return japanese / (japanese + latin) < MAX_JAPANESE_RATIO


def is_english(text):
    """Whether the prose of `text` is long enough to judge and its first and last sentences are English.

    The middle is not judged: a Japanese reply often lists identifiers or English
    names there, while a reply drifting into English opens and closes in English.
    """
    body = prose(text)
    sentences = [s for s in SENTENCE_END.split(body) if JAPANESE.search(s) or LATIN.search(s)]
    ends = sentences[:1] + sentences[-1:]
    return len(LATIN.findall(body)) >= MIN_LETTERS and all(map(is_english_sentence, ends))


def texts(content):
    if isinstance(content, str):
        return [content]
    return [b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text"]


def last_reply(transcript):
    """The final reply text since the last user message in a Claude Code transcript."""
    reply = ""
    for line in transcript.read_text().splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        message = entry.get("message") or {}
        if entry.get("type") == "user" and not entry.get("isMeta"):
            content = message.get("content")
            if isinstance(content, str) or any(b.get("type") == "text" for b in content or [] if isinstance(b, dict)):
                reply = ""
        elif entry.get("type") == "assistant":
            reply = "\n".join(texts(message.get("content"))) or reply
    return reply


def reply(payload):
    if text := payload.get("last_assistant_message"):
        return text
    try:
        return last_reply(Path(payload["transcript_path"])) if payload.get("transcript_path") else ""
    except OSError:
        return ""


def violation(payload):
    if payload.get("stop_hook_active"):
        return None  # already sent back once for this reply
    return MESSAGE if is_english(reply(payload)) else None


def question_violation(payload):
    """The first question tells the language; options are often names that stay English anyway."""
    if payload.get("tool_name") != "AskUserQuestion":
        return None
    questions = (payload.get("tool_input") or {}).get("questions") or [{}]
    body = prose(questions[0].get("question", ""))
    return QUESTION_MESSAGE if LATIN.search(body) and not JAPANESE.search(body) else None


def main():
    payload = json.load(sys.stdin)
    if payload.get("hook_event_name") == "PreToolUse":
        reason = question_violation(payload)
        output = reason and {"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}
    else:
        reason = violation(payload)
        output = reason and {"decision": "block", "reason": reason}
    if output:
        print(json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
