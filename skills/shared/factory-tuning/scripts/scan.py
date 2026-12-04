#!/usr/bin/env python3
"""エージェントが使う指示・skill・hook・コマンド・CI・環境がリポジトリにどれだけあるかを棚卸しする。

Usage: scan.py [--json] [<repo>]
  <repo> を省略するとカレントディレクトリのリポジトリ。
出力: 既定は人が読む要約。--json は機械比較用（metrics.py が履歴に残す）。
判定はしない。何があるかだけを事実として並べ、評価は checklist.md に沿ってエージェントが行う。
"""
import glob
import json
import os
import re
import subprocess
import sys

COMMAND_KINDS = {
    "setup": r"^(setup|bootstrap|init|install)\b",
    "dev": r"^(dev|start|serve|run)\b",
    "build": r"^build\b",
    "test": r"^test\b",
    "e2e": r"(^|[:_-])(e2e|integration|playwright|cypress)\b",
    "lint": r"^lint\b",
    "format": r"^(fmt|format|prettier)\b",
    "typecheck": r"^(typecheck|type-check|tsc|check-types)\b",
    "check": r"^(check|verify|ci|validate)\b",
}
CI_KINDS = {
    "test": r"\b(test|pytest|vitest|jest|cargo test|go test|rspec)\b",
    "e2e": r"\b(e2e|playwright|cypress|webdriver|wdio)\b",
    "lint": r"\b(lint|clippy|eslint|biome|ruff|rubocop|golangci)\b",
    "typecheck": r"\b(typecheck|tsc|mypy|pyright)\b",
    "build": r"\bbuild\b",
    "agent": r"(claude-code-action|codex|copilot|cursor-agent|grok|anthropics/)",
}
TEST_FILE = re.compile(r"(\.(test|spec)\.[cm]?[jt]sx?$|_test\.(go|py|rs)$|(^|/)test_[^/]+\.py$|(^|/)(tests?|__tests__|e2e)/)")


def git(root, *args):
    result = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ""


def read(path):
    try:
        with open(path, errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def rel(root, path):
    return os.path.relpath(path, root)


def classify(names, kinds):
    found = {}
    for name in names:
        for kind, pattern in kinds.items():
            if re.search(pattern, name):
                found.setdefault(kind, []).append(name)
    return found


def instructions(root, files):
    entries = []
    for path in files:
        base = os.path.basename(path)
        if base not in ("AGENTS.md", "CLAUDE.md", "copilot-instructions.md") and not path.startswith((".cursor/rules/", ".grok/rules/")):
            continue
        full = os.path.join(root, path)
        text = read(full) or ""
        entry = {"path": path, "lines": text.count("\n")}
        if os.path.islink(full):
            entry["symlink_to"] = os.readlink(full)
        imports = re.findall(r"(?m)^\s*(?:\d+\.\s*|-\s*)?@(\S+)", text)
        if imports:
            entry["imports"] = imports
        entries.append(entry)
    rules = sorted(rel(root, p) for p in glob.glob(os.path.join(root, ".claude/rules/**/*.md"), recursive=True))
    return {"files": entries, "claude_rules": rules}


def skills(root):
    found = {}
    for pattern in (".claude/skills/*/SKILL.md", ".agents/skills/*/SKILL.md", ".codex/skills/*/SKILL.md", ".grok/skills/*/SKILL.md"):
        for path in sorted(glob.glob(os.path.join(root, pattern))):
            real = os.path.realpath(path)
            if real in found:
                continue
            text = read(path) or ""
            desc = re.search(r"(?m)^description:\s*(.+)$", text)
            found[real] = {
                "name": os.path.basename(os.path.dirname(path)),
                "dir": rel(root, os.path.dirname(os.path.dirname(path))),
                "description": (desc.group(1).strip() if desc else "")[:160],
                "manual_only": "disable-model-invocation: true" in text,
            }
    agents = sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(root, ".claude/agents/*.md")))
    commands = sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(root, ".claude/commands/*.md")))
    return {"skills": list(found.values()), "subagents": agents, "commands": commands}


def agent_settings(root):
    result = {}
    for name in ("settings.json", "settings.local.json"):
        text = read(os.path.join(root, ".claude", name))
        if text is None:
            continue
        try:
            data = json.loads(text)
        except ValueError:
            result[name] = {"error": "invalid json"}
            continue
        hooks = []
        for event, groups in (data.get("hooks") or {}).items():
            for group in groups or []:
                for hook in group.get("hooks") or []:
                    hooks.append({"event": event, "matcher": group.get("matcher", ""), "command": str(hook.get("command", ""))[:120]})
        perms = data.get("permissions") or {}
        result[name] = {
            "hooks": hooks,
            "permissions": {k: len(v) for k, v in perms.items() if isinstance(v, list)},
            "sandbox": bool(data.get("sandbox")),
            "plugins": sorted(k for k, v in (data.get("enabledPlugins") or {}).items() if v),
        }
    mcp = read(os.path.join(root, ".mcp.json"))
    if mcp:
        try:
            result["mcp_servers"] = sorted((json.loads(mcp).get("mcpServers") or {}).keys())
        except ValueError:
            result["mcp_servers"] = ["<invalid .mcp.json>"]
    codex = read(os.path.join(root, ".codex/config.toml"))
    if codex is not None:
        result["codex_config"] = sorted(set(re.findall(r"(?m)^\[([\w.-]+)", codex)))
    return result


def git_hooks(root):
    found = [p for p in ("lefthook.yml", "lefthook.yaml", ".lefthook.yml", ".pre-commit-config.yaml", ".husky", "githooks", ".githooks")
             if os.path.exists(os.path.join(root, p))]
    hooks_path = git(root, "config", "core.hooksPath")
    if hooks_path:
        found.append(f"core.hooksPath={hooks_path}")
    return found


def commands(root):
    result = {}
    pkg = read(os.path.join(root, "package.json"))
    if pkg:
        try:
            scripts = list((json.loads(pkg).get("scripts") or {}).keys())
        except ValueError:
            scripts = []
        result["package.json"] = classify(scripts, COMMAND_KINDS) | {"_count": len(scripts)}
    for name in ("Makefile", "justfile", "Justfile", "Taskfile.yml", "mise.toml"):
        text = read(os.path.join(root, name))
        if text is None:
            continue
        if name == "mise.toml":
            targets = re.findall(r"(?m)^\[tasks\.\"?([\w:.-]+)", text)
        elif name == "Taskfile.yml":
            targets = re.findall(r"(?m)^  ([\w:.-]+):\s*$", text)
        else:
            targets = re.findall(r"(?m)^([A-Za-z][\w:.-]*)\s*:(?!=)", text)
        result[name] = classify(targets, COMMAND_KINDS) | {"_count": len(targets)}
    scripts_dirs = [d for d in ("scripts", "bin", "script") if os.path.isdir(os.path.join(root, d))]
    if scripts_dirs:
        result["script_dirs"] = scripts_dirs
    return result


def workflow_triggers(text):
    # PyYAML は標準ライブラリに無いので、`on:` の直下のキーだけを字下げで拾う
    m = re.search(r"(?m)^[\"']?on[\"']?:[ \t]*(.*)$", text)
    if not m:
        return []
    inline = m.group(1).split("#")[0].strip().strip("[]")
    if inline:
        return [t.strip() for t in inline.split(",") if t.strip()]
    block = []
    for line in text[m.end():].splitlines()[1:]:
        if line.strip() and not line.startswith((" ", "\t", "#")):
            break
        if line.strip() and not line.lstrip().startswith("#"):
            block.append(line)
    if not block:
        return []
    top = min(len(line) - len(line.lstrip()) for line in block)
    keys = (line.strip().lstrip("- ").split(":")[0] for line in block if len(line) - len(line.lstrip()) == top)
    return sorted(set(keys))


def ci(root):
    workflows = []
    for path in sorted(glob.glob(os.path.join(root, ".github/workflows/*.y*ml"))):
        text = read(path) or ""
        runs = " ".join(re.findall(r"(?m)(?:run:|uses:)\s*(.+)", text))
        workflows.append({
            "file": os.path.basename(path),
            "triggers": workflow_triggers(text),
            "runs": sorted(classify([runs], CI_KINDS).keys()),
        })
    return workflows


def environment(root):
    candidates = [".devcontainer", "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml", "Dockerfile",
                  "mise.toml", ".tool-versions", ".nvmrc", ".node-version", ".python-version", "rust-toolchain.toml",
                  "rust-toolchain", ".env.example", ".env.sample", "flake.nix", ".worktreeinclude", "Brewfile"]
    return [p for p in candidates if os.path.exists(os.path.join(root, p))]


def docs(root):
    result = [p for p in ("README.md", "CONTRIBUTING.md", "ARCHITECTURE.md") if os.path.exists(os.path.join(root, p))]
    for base in ("docs", "doc"):
        path = os.path.join(root, base)
        if os.path.isdir(path):
            result += sorted(f"{base}/{d}/" for d in os.listdir(path) if os.path.isdir(os.path.join(path, d)))
    return result


def stale_refs(root, files):
    """指示・rules・skill・subagent が `...` で参照するパスのうち、存在しないもの。

    先頭の要素が repo（または参照元のディレクトリ）に存在するものだけをパスとみなす。
    `owner/repo` や `origin/main` のようなパスでない語を拾わないため。
    """
    sources = [f for f in files if os.path.basename(f) in ("AGENTS.md", "CLAUDE.md")
               or re.match(r"\.claude/(rules/.*\.md|agents/[^/]+\.md|skills/[^/]+/SKILL\.md)$", f)]
    missing = []
    for source in sources:
        base_dirs = [root, os.path.join(root, os.path.dirname(source))]
        for token in re.findall(r"`([^`\s]+)`", read(os.path.join(root, source)) or ""):
            path = re.sub(r":\d+(-\d+)?$", "", token.rstrip(".,:;)")).removeprefix("./")
            if "/" not in path or re.search(r"[<>*$~{}|=]|^(https?:|-|/|@)", path):
                continue
            first = path.split("/")[0]
            for base in base_dirs:
                if os.path.exists(os.path.join(base, first)):
                    if not os.path.exists(os.path.join(base, path)):
                        missing.append(f"{source}: {path}")
                    break
    return missing


def scan(root):
    files = git(root, "ls-files").splitlines()
    return {
        "stale_refs": stale_refs(root, files),
        "repo": os.path.basename(root),
        "root": root,
        "head": git(root, "rev-parse", "--short", "HEAD"),
        "instructions": instructions(root, files),
        "agent_assets": skills(root),
        "agent_settings": agent_settings(root),
        "git_hooks": git_hooks(root),
        "commands": commands(root),
        "ci": ci(root),
        "environment": environment(root),
        "docs": docs(root),
        "test_files": sum(1 for f in files if TEST_FILE.search(f)),
        "tracked_files": len(files),
    }


def render(data):
    out = [f"# {data['repo']} @ {data['head']}  ({data['root']})", ""]
    ins = data["instructions"]
    out.append("## 指示")
    for f in ins["files"]:
        extra = f" -> {f['symlink_to']}" if "symlink_to" in f else ""
        imports = f"  imports: {', '.join(f['imports'])}" if f.get("imports") else ""
        out.append(f"- {f['path']} ({f['lines']} lines){extra}{imports}")
    if ins["claude_rules"]:
        out.append(f"- .claude/rules: {', '.join(os.path.basename(r) for r in ins['claude_rules'])}")
    if not ins["files"]:
        out.append("- （なし）")
    if data["stale_refs"]:
        out.append(f"- 存在しないパスへの参照 ({len(data['stale_refs'])}):")
        out += [f"  - {ref}" for ref in data["stale_refs"]]
    assets = data["agent_assets"]
    out += ["", f"## skill ({len(assets['skills'])})"]
    for s in assets["skills"]:
        manual = " [manual]" if s["manual_only"] else ""
        out.append(f"- {s['name']}{manual}: {s['description']}")
    if assets["subagents"]:
        out.append(f"- subagents: {', '.join(assets['subagents'])}")
    if assets["commands"]:
        out.append(f"- commands: {', '.join(assets['commands'])}")
    out += ["", "## エージェント設定"]
    settings = data["agent_settings"]
    for name in ("settings.json", "settings.local.json"):
        if name not in settings:
            continue
        s = settings[name]
        out.append(f"- .claude/{name}: permissions {s.get('permissions')}, sandbox={s.get('sandbox')}")
        for h in s.get("hooks", []):
            out.append(f"  - {h['event']}[{h['matcher']}] {h['command']}")
    for key in ("mcp_servers", "codex_config"):
        if key in settings:
            out.append(f"- {key}: {', '.join(settings[key])}")
    out += ["", f"## git hook: {', '.join(data['git_hooks']) or '（なし）'}", "", "## コマンド"]
    for source, kinds in data["commands"].items():
        if source == "script_dirs":
            out.append(f"- script dirs: {', '.join(kinds)}")
            continue
        listed = "; ".join(f"{k}: {' '.join(v[:6])}" for k, v in kinds.items() if k != "_count")
        out.append(f"- {source} ({kinds['_count']}): {listed}")
    out += ["", f"## CI ({len(data['ci'])} workflows)"]
    for w in data["ci"]:
        out.append(f"- {w['file']}: on {','.join(w['triggers'])} / runs {','.join(w['runs']) or '-'}")
    out += [
        "",
        f"## 環境: {', '.join(data['environment']) or '（なし）'}",
        f"## docs: {', '.join(data['docs']) or '（なし）'}",
        f"## テストファイル: {data['test_files']} / tracked {data['tracked_files']}",
    ]
    return "\n".join(out)


def main():
    args = [a for a in sys.argv[1:] if a != "--json"]
    target = args[0] if args else os.getcwd()
    root = git(target, "rev-parse", "--show-toplevel")
    if not root:
        sys.exit(f"scan.py: {target} is not a git repository")
    data = scan(root)
    print(json.dumps(data, ensure_ascii=False, indent=1) if "--json" in sys.argv else render(data))


if __name__ == "__main__":
    main()
