#!/usr/bin/env python3
"""Claude/Codex PreToolUse guard for accidental workflow violations.

Parse shell syntax without executing it, so quoted text and heredocs are data.
This does not inspect external scripts or resolve dynamically built commands.

A PR's draft/ready state carries the "verified" claim for the author's own
repository. Those PRs are created as drafts; `gh pr ready` needs the PR body to
have a 検証 (or a template's Verification) section and, in its work log, a checkout report on the current HEAD
with a status line for every checkout item, and pushing to a ready PR needs it
back in draft first. A body file given to `gh pr create`/`gh pr edit` is checked
for the report's format once it carries one. A pull request
from a fork into another owner's repository (head and base are different
repositories) skips those checks. The guard
reminds at those moments; it cannot tell whether a report is true.
"""

import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

try:
    from tree_sitter import Language, Parser
    import tree_sitter_bash
except ImportError:
    print(f"Bash guard is not installed. Run: python3 {Path(__file__).with_name('install.py')}", file=sys.stderr)
    sys.exit(2)


PARSER = Parser(Language(tree_sitter_bash.language()))
ROOT = Path(__file__).resolve().parent.parent
WORKTREE_MESSAGE = (
    "ブランチ切り替えは禁止。新規ブランチは git wt-add <branch> [base]、"
    "既存ブランチは git worktree add <path> <branch> を使う。"
    "いまの worktree のブランチ名を変えるだけなら git branch -m <branch>。"
    "ファイルの復元は git restore または git checkout <ref> -- <path> を使う。"
)
UNKNOWN_CWD_MESSAGE = "cd 先や -C が変数やコマンド置換で判定できない。ディレクトリを絶対パスで書く。"
DRAFT_MESSAGE = "PR は --draft で作る。checkout を終えたら gh pr ready で検証済みにする。"
SECRET_MESSAGE = (
    "シークレットの値がツールの出力に出るコマンドは禁止。出た値は会話とセッション記録に残り、API にも送られる。"
    "値は変数・引数・ファイル、または標準入力を読むコマンド（pbcopy、docker login --password-stdin など）に渡すか、"
    "op run を使う。設定されているかは [ -n \"$VAR\" ] で確かめる。"
)
# Matches GITHUB_TOKEN or AWS_SECRET_ACCESS_KEY, not TOKEN_COUNT or AWS_ACCESS_KEY_ID.
SECRET_NAME = re.compile(
    r"(?:\w*_)?(?:TOKEN|SECRET|PASSWORD|PASSWD|PAT|API_?KEY|PRIVATE_KEY|SECRET_(?:ACCESS_)?KEY|CREDENTIALS?)",
    re.I,
)
# zsh variables an agent picks as an ordinary name: assigning one breaks the rest of the command.
ZSH_SPECIAL = {
    "status": "読み取り専用の変数で、代入した時点でコマンド全体が止まる（後続の復元処理なども走らない）",
    "path": "PATH と連動する配列で、代入すると PATH が置き換わり、後続のコマンドが見つからなくなる",
}
GH_VALUED_OPTIONS = {"-R", "--repo", "--hostname"}
# gh sorts remotes so upstream wins over github over origin when no default is set.
REMOTE_RANK = {"upstream": 3, "github": 2, "origin": 1}


def literal(node):
    text = node.text.decode()
    try:
        words = shlex.split(text)
        return words[0] if len(words) == 1 else text
    except ValueError:
        return text


def command_nodes(source):
    tree = PARSER.parse(source.encode())
    pending = [tree.root_node]
    while pending:
        node = pending.pop()
        pending.extend(reversed(node.named_children))
        if node.type == "command":
            yield node


def command_words(node):
    return [literal(c) for i, c in enumerate(node.children)
            if node.field_name_for_child(i) in {"name", "argument"}]


def commands(source):
    return (command_words(node) for node in command_nodes(source))


def nodes(source):
    pending = [PARSER.parse(source.encode()).root_node]
    while pending:
        node = pending.pop()
        pending.extend(reversed(node.named_children))
        yield node


def zsh_special_violation(source):
    """Assigning a zsh special variable, directly or as a for loop's variable."""
    if not os.environ.get("SHELL", "").endswith("zsh"):
        return None
    for node in nodes(source):
        if node.type == "variable_assignment":
            name = node.named_children[0].text.decode()
        elif node.type == "for_statement" and node.child_by_field_name("variable"):
            name = node.child_by_field_name("variable").text.decode()
        else:
            continue
        if name in ZSH_SPECIAL:
            return f"zsh では {name} は{ZSH_SPECIAL[name]}。別の名前にする。"
    return None


def assignments(source):
    """Variables the line assigns a value without expansions, as in `S=/tmp/x; gh pr edit -F $S/body.md`."""
    found = {}
    for node in nodes(source):
        value = node.child_by_field_name("value") if node.type == "variable_assignment" else None
        if value is not None and not re.search(r"[$`]", value.text.decode()):
            found[node.child_by_field_name("name").text.decode()] = literal(value)
    return found
    return False


def unwrap(args):
    args = list(args)
    while args:
        name = Path(args[0]).name
        if re.match(r"^[A-Za-z_][A-Za-z_0-9]*=", args[0]):
            args.pop(0)
        elif name in {"env", "command", "builtin", "exec", "sudo"}:
            args.pop(0)
            while args and args[0].startswith("-"):
                option = args.pop(0)
                if option in {"-u", "--unset", "-C", "--chdir"} and args:
                    args.pop(0)
        else:
            break
    return args


def subcommand(args, valued):
    """args from the first non-option word, skipping the values of `valued` options."""
    args = list(args)
    while args and args[0].startswith("-"):
        if args.pop(0) in valued and args:
            args.pop(0)
    return args


def prints_secret(words):
    """True when the command writes a credential or the whole environment to stdout."""
    args = unwrap(words)
    if not args:
        return bool(words) and Path(words[0]).name == "env"  # env without a command lists the environment
    name, args = Path(args[0]).name, args[1:]
    if {"-h", "--help"} & set(args):
        return False
    if name == "gh":
        args = subcommand(args, GH_VALUED_OPTIONS)
        return args[:2] == ["auth", "token"] or (
            args[:2] == ["auth", "status"] and bool({"-t", "--show-token"} & set(args)))
    if name == "git":
        args = subcommand(args, {"-C", "-c", "--git-dir", "--work-tree", "--namespace"})
        return args[:2] in (["credential", "fill"], ["credential-osxkeychain", "get"])
    if name == "gcloud":
        return "auth" in args and bool({"print-access-token", "print-identity-token"} & set(args))
    if name == "security":
        return args[:1] == ["dump-keychain"] or (
            args[:1] in (["find-generic-password"], ["find-internet-password"]) and bool({"-w", "-g"} & set(args)))
    if name == "op":
        to_file = any(a in {"-o", "--out-file"} or a.startswith("--out-file=") for a in args)
        return (args[:1] in (["read"], ["inject"]) and not to_file) or (
            args[:2] == ["item", "get"] and "--reveal" in args)
    if name == "printenv":
        return not args or any(SECRET_NAME.fullmatch(a) for a in args)
    return name == "set" and not args


def is_echo(node):
    args = unwrap(command_words(node))
    return bool(args) and Path(args[0]).name in {"echo", "printf"}


def expands_secret(node):
    """True when an argument expands a secret variable. '$X' is not expanded and ${#X} is only its length."""
    pending = [c for i, c in enumerate(node.children) if node.field_name_for_child(i) == "argument"]
    while pending:
        current = pending.pop()
        if current.type == "command_substitution":
            continue
        if current.type in {"simple_expansion", "expansion"} and not current.text.startswith(b"${#"):
            name = next((c for c in current.named_children if c.type == "variable_name"), None)
            if name and SECRET_NAME.fullmatch(name.text.decode()):
                return True
        pending.extend(current.named_children)
    return False


def consumes(node):
    """True when the command reads stdin without writing it back out."""
    args = unwrap(command_words(node)) if node.type == "command" else []
    if not args:
        return False
    name, args = Path(args[0]).name, args[1:]
    if name in {"pbcopy", "wc"}:
        return True
    if name in {"docker", "podman"}:
        return args[:1] == ["login"] and "--password-stdin" in args
    if name == "helm":
        return args[:2] == ["registry", "login"] and "--password-stdin" in args
    if name == "gh":
        args = subcommand(args, GH_VALUED_OPTIONS)
        return (args[:2] == ["auth", "login"] and "--with-token" in args) or args[:2] == ["secret", "set"]
    return False


def captures_stdout(redirect):
    """True when a redirect sends stdout to a file or /dev/null rather than the terminal."""
    found = re.fullmatch(r"(\d*|&)>>?\|?\s*(\S+)", redirect.text.decode())
    if not found or found.group(1) not in {"", "1", "&"}:
        return False
    target = found.group(2)
    return target == "/dev/null" or not target.startswith(("/dev/", "&"))


def enclosing_command(substitution):
    """The command that receives a command substitution's value, or None when a variable does."""
    node = substitution.parent
    while node:
        if node.type == "variable_assignment":
            return None
        if node.type == "command":
            return node
        node = node.parent
    return None


def reaches_output(node):
    """True when the command's stdout reaches the tool output, not a variable, a file or a consumer."""
    while node.parent:
        parent = node.parent
        if parent.type == "command_substitution":
            outer = enclosing_command(parent)
            if outer is None or not is_echo(outer):
                return False
            node = outer
            continue
        if parent.type == "pipeline" and node.next_named_sibling is not None:
            return not consumes(node.next_named_sibling)
        if parent.type == "redirected_statement" and any(
                captures_stdout(r) for r in parent.named_children if r.type == "file_redirect"):
            return False
        node = parent
    return True


def leaks_secret(source):
    return any(
        (prints_secret(command_words(node)) or (is_echo(node) and expands_secret(node))) and reaches_output(node)
        for node in command_nodes(source)
    )


def expand(path, cwd, variables=None):
    """`variables` (from assignments()) take precedence over the environment."""
    if variables:
        path = re.sub(r"\$(?:\{(\w+)\}|(\w+))",
                      lambda m: variables.get(m.group(1) or m.group(2), m.group(0)), path)
    return Path(cwd, os.path.expanduser(os.path.expandvars(path)))


def change_dir(path, cwd):
    """The directory a command runs in, or None when the target cannot be resolved statically."""
    target = expand(path, cwd) if cwd else None
    return target if target and target.is_dir() else None


def git_command(args, cwd):
    """Keep Git's global options for alias lookup, including -C and -c."""
    options = []
    while args and args[0].startswith("-"):
        option = args.pop(0)
        options.append(option)
        if option in {"-C", "-c", "--git-dir", "--work-tree", "--namespace"} and args:
            options.append(args.pop(0))
            if option == "-C":
                cwd = change_dir(options[-1], cwd)
    if not args:
        return args, None, cwd
    alias = subprocess.run(
        ["git", *options, "config", "--get", f"alias.{args[0]}"],
        cwd=cwd, text=True, capture_output=True, timeout=3,
    )
    return args, alias.stdout.strip() if alias.returncode == 0 else None, cwd


def git_output(cwd, *args):
    result = subprocess.run(["git", *args], cwd=cwd, text=True, capture_output=True, timeout=3)
    return result.stdout.strip() if result.returncode == 0 else None


def section(text, *titles):
    """Body lines of the Markdown section headed one of `titles`."""
    lines, level = [], None
    for line in text.splitlines():
        heading = re.match(r"^(#{1,6})\s+(.*?)\s*$", line)
        if heading and level and len(heading.group(1)) <= level:
            break
        if heading and heading.group(2) in titles:
            level = len(heading.group(1))
        elif level:
            lines.append(line)
    return lines if level else None


REVIEW_LABEL = "レビュー"
# pr-rule's heading, or the one a repository's PR template (in English) uses for it.
VERIFICATION_TITLES = ("検証", "Verification")
FINDINGS = re.compile(r"\d+\s*件|指摘なし")
# `- **ラベル**: 問い` or `1. **ラベル**: 手順` in the checkout skill and a repository's .agents/checkout.md.
ITEM = re.compile(r"^\s*(?:[-*]|\d+\.)\s+\*\*(.+?)\*\*\s*[:：]?\s*(.*)$")
# `- ラベル[, ラベル]: done|skip|blocked …` in the report; nested lines keep their indent.
REPORT_LINE = re.compile(r"^(\s*)[-*]\s+([^:：\n]+?)\s*[:：]\s*(done|skip|blocked)(?![A-Za-z])")
WORK_LOG = re.compile(r"<summary>\s*作業記録\s*</summary>(.*?)(?:</details>|\Z)", re.S)
# A report that misses steps suggests the agent has drifted from the skills, not just the format.
REPORT_REDO = ("手順が抜けていたら、checkout skill と、そこで使う skill を読み直し、抜けた手順を実行してから報告を直す。"
               "実施済みなら表記だけ直す")
# The guard reads the body before the command runs, so a body written by the same call is not seen yet.
BODY_TIMING = "本文ファイルはコマンドの実行前に読む。同じ呼び出しの中で書き換えた内容は見えないので、本文は先に別の呼び出しで書く"


def report_violation(heading, problems):
    return (f"{heading}:\n" + "\n".join(f"- {problem}" for problem in problems)
            + f"\n\n{REPORT_REDO}\n（{BODY_TIMING}）")


def work_log(body):
    """The text of the PR body's folded 作業記録, else None."""
    found = WORK_LOG.search(body)
    return found.group(1) if found else None


TARGET_LINE = re.compile(r"^\s*(?:[-*]\s+)?対象\s*[:：]\s*`?([0-9a-f]{7,40})\b", re.M)


def report_target(log):
    """The commit on the checkout report's `対象: <SHA>` line."""
    found = TARGET_LINE.search(log)
    return found.group(1) if found else None


def checkout_items(cwd):
    """{label: question} the checkout report must cover: the checkout skill's steps and
    checklist, then the repository's own items in `.agents/checkout.md`."""
    skill = ROOT / "skills/shared/checkout/SKILL.md"
    text = skill.read_text() if skill.is_file() else ""
    lines = (section(text, "品質確認") or []) + (section(text, "チェックリスト") or [])
    top = git_output(cwd, "rev-parse", "--show-toplevel") if cwd else None
    local = Path(top, ".agents/checkout.md") if top else None
    if local and local.is_file():
        lines += local.read_text().splitlines()
    items = {}
    for line in lines:
        found = ITEM.match(line)
        if found:
            items.setdefault(found.group(1), found.group(2))
    return items


def checklist(cwd):
    """The items themselves, so the reminder carries the questions."""
    lines = [f"- {label}: {question}" for label, question in checkout_items(cwd).items()]
    return "\n".join(["", "", "checkout の項目:", *lines]).rstrip()


# The user may waive the review; the report quotes them: `- レビュー: skip — ユーザー「不要」`.
WAIVED_BY_USER = re.compile(r"ユーザー.*「.+」")
CODE_REVIEW_LINE = re.compile(r"^\s*[-*]\s+/?code-review\b(.*)$")


def code_review_problems(rounds):
    """review-fix-loop runs code-review alongside consult; skipping it needs a reason."""
    lines = [(line, found.group(1)) for line in rounds if (found := CODE_REVIEW_LINE.match(line))]
    if not lines:
        return [f"{REVIEW_LABEL}の下に code-review の行が無い"]
    return [f"code-review の行に件数も skip の理由も無い: {line.strip()}"
            for line, text in lines
            if not FINDINGS.search(text) and not re.search(r"\bskip(?![A-Za-z])\W*\w", text)]


def report_problems(log, items, ready=False, session=None):
    """What the checkout report in the work log lacks.

    Every item needs a status line, and the review line needs nested lines, one per
    review round, at least one of which counts its findings, plus a code-review line,
    unless it quotes the user waiving the review.
    On ready nothing may be blocked and `session` (the session marking the PR ready)
    needs its own line.
    """
    problems, reported, review, waived, review_rounds = [], set(), None, False, []
    reports = len(TARGET_LINE.findall(log))
    if reports > 1:
        # Which report is current is ambiguous, and the checks below would mix them.
        problems.append(f"checkout の報告が{reports}つある。作業記録には最新の報告を1つだけ置く"
                        "（やり直したら追記せずに書き換える）")
    rounds = None  # the lines nested under the review line while reading them
    for line in log.splitlines():
        if re.match(r"[-*]\s", line):
            rounds = None
        found = REPORT_LINE.match(line)
        if ready and found and found.group(3) == "blocked":
            problems.append(f"blocked が残っている: {line.strip()}")
        if not found or found.group(1):
            if rounds is not None and line.strip():
                rounds.append(line)
            continue
        labels = {label.strip() for label in re.split(r"[,、・]", found.group(2))}
        reported |= labels
        if REVIEW_LABEL in labels:
            review = found.group(3)
            waived = bool(WAIVED_BY_USER.search(line))
            rounds = review_rounds = []
    if review == "skip" and not waived:
        problems.append(f"{REVIEW_LABEL}は skip しない。review-fix-loop skill でレビューする"
                        "（ユーザーが不要と言ったときだけ、理由にその発言を `ユーザー「…」` と引用して skip にできる）")
    elif review == "done":
        if not any(FINDINGS.search(line) for line in review_rounds):
            problems.append(f"{REVIEW_LABEL}の行の下に、レビュー 1 回ごとに `指摘 N 件` を書いたネストした行が無い")
        problems += code_review_problems(review_rounds)
    missing = [f"  - {label}: {question}" for label, question in items.items() if label not in reported]
    if missing:
        problems.append("`- <ラベル>: done|skip|blocked` の行が無い項目:\n" + "\n".join(missing))
    sessions = [line for line in log.splitlines() if re.match(r"\s*[-*]\s+セッション\s*[:：]", line)]
    if ready and session and not any(session in line for line in sessions):
        problems.append(
            f"ready にするこのセッション ({session}) の `- セッション:` 行が無い。"
            "ready は自分で checkout を終えたセッションが行う")
    return problems


def body_file_violation(path, cwd, variables=None):
    """A body file whose work log has a checkout report must follow its format."""
    if not path or path == "-" or cwd is None:
        return None
    try:
        body = expand(path, cwd, variables).read_text()
    except OSError:
        return None  # gh will report the missing file.
    log = work_log(body)
    if log is None or report_target(log) is None:
        return None  # A draft may not carry the report, which starts with `対象:`, yet.
    problems = report_problems(log, checkout_items(cwd))
    if not problems:
        return None
    return (report_violation(f"{path} の作業記録の checkout の報告が足りない", problems)
            + "\ncheckout がまだ終わっていなければ、報告を本文から外して draft を作る。報告は終えてから書く")


def gh_json(cwd, *args):
    """gh's JSON output, or None when gh cannot answer (offline, no auth, no PR)."""
    try:
        result = subprocess.run(["gh", *args], cwd=cwd, text=True, capture_output=True, timeout=10)
        return json.loads(result.stdout) if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


PUSH_VALUED_OPTIONS = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}


def push_branches(args, cwd):
    """The remote branches `git push <args>` updates, as `git push origin HEAD:topic` names `topic`.

    Without a refspec, the branch's upstream (its local name when it has none).
    """
    positional, skip = [], False
    for arg in args:
        if skip:
            skip = False
        elif arg in PUSH_VALUED_OPTIONS:
            skip = True
        elif not arg.startswith("-"):
            positional.append(arg)
    current = git_output(cwd, "symbolic-ref", "--quiet", "--short", "HEAD")
    refspecs = positional[1:]
    if not refspecs:
        upstream = git_output(cwd, "rev-parse", "--abbrev-ref", "@{upstream}")
        return [upstream.split("/", 1)[1] if upstream and "/" in upstream else current]
    branches = []
    for refspec in refspecs:
        source, _, destination = refspec.lstrip("+").partition(":")
        name = destination or source
        branches.append(current if name in {"HEAD", "@"} else re.sub(r"^refs/heads/", "", name))
    return branches


def open_pr(cwd, branch):
    """{"number": N, "isDraft": bool, "isCrossRepository": bool} for `branch`'s open PR, else None.

    When gh cannot answer, the push itself will fail too.
    """
    prs = gh_json(cwd, "pr", "list", "--head", branch, "--state", "open",
                  "--json", "number,isDraft,isCrossRepository", "--limit", "1") if branch else None
    return prs[0] if prs else None


def github_slug(url):
    """`owner/repo` from a GitHub remote URL or `owner/repo` slug, else None."""
    text = re.sub(r"\.git$", "", url.strip().rstrip("/"))
    if re.fullmatch(r"[^/\s:]+/[^/\s:]+", text):
        return text
    found = re.search(r"[:/]([^/:]+)/([^/]+)$", text)
    if not found:
        return None
    owner, name = found.group(1), found.group(2)
    if owner in {"http", "https", "ssh", "git"}:
        return None
    return f"{owner}/{name}"


def remote_slugs(cwd):
    """GitHub `owner/repo` for each remote, in `git remote -v` order."""
    text = git_output(cwd, "remote", "-v")
    slugs = {}
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) < 2 or parts[0] in slugs:
            continue
        slug = github_slug(parts[1])
        if slug:
            slugs[parts[0]] = slug
    return slugs


def base_repo_slug(cwd, explicit):
    """The repository `gh pr create` opens the PR on, in non-interactive gh's order.

    `--repo` wins, then `remote.<name>.gh-resolved`, then the highest-priority
    remote (upstream, github, origin). None when no GitHub remote can be read.
    """
    if explicit:
        return github_slug(explicit)
    slugs = remote_slugs(cwd)
    if not slugs:
        return None
    resolved = git_output(cwd, "config", "--local", "--get-regexp", r"^remote\..*\.gh-resolved$") or ""
    chosen = {}
    for line in resolved.splitlines():
        found = re.match(r"remote\.(.+)\.gh-resolved\s+(\S+)$", line)
        if found:
            chosen[found.group(1)] = found.group(2)
    for name in sorted(slugs, key=lambda remote: -REMOTE_RANK.get(remote, 0)):
        value = chosen.get(name)
        if not value:
            continue
        if value == "base":
            return slugs[name]
        return github_slug(value) or value
    return slugs[sorted(slugs, key=lambda remote: -REMOTE_RANK.get(remote, 0))[0]]


def head_repo_slug(cwd):
    """The repository the current branch is pushed to: its upstream remote, else origin."""
    slugs = remote_slugs(cwd)
    branch = git_output(cwd, "symbolic-ref", "--quiet", "--short", "HEAD")
    if branch:
        tracking = git_output(cwd, "rev-parse", "--abbrev-ref", f"{branch}@{{upstream}}")
        remote = tracking.split("/", 1)[0] if tracking and "/" in tracking else None
        if remote in slugs:
            return slugs[remote]
    if "origin" in slugs:
        return slugs["origin"]
    if len(slugs) == 1:
        return next(iter(slugs.values()))
    return None


def create_is_cross_repository(cwd, explicit):
    """True when `gh pr create` would open a PR on a repository other than the head's.

    False when they are the same repository, or when the remotes cannot be read
    (the draft requirement stays).
    """
    base, head = base_repo_slug(cwd, explicit), head_repo_slug(cwd)
    return bool(base and head and base.lower() != head.lower())


def flagged(args, *names):
    """The value of the first `--name value` or `--name=value` in args."""
    for index, arg in enumerate(args):
        for name in names:
            if arg == name and index + 1 < len(args):
                return args[index + 1]
            prefix = name + "="
            if arg.startswith(prefix):
                return arg[len(prefix):]
    return None


def ready_violation(cwd, selector, session=None, body=None):
    """`gh pr ready` claims HEAD is verified: the PR body must show it was.

    The body needs a 検証 section for readers and, in its work log, a checkout
    report on HEAD that covers every item. A cross-repository PR is one opened from
    a fork into another owner's repository. That PR body follows the upstream, so
    neither is required. `body` replaces the body on GitHub when the same command
    line updates it with `gh pr edit --body-file` before `gh pr ready`.
    """
    pr = gh_json(cwd, "pr", "view", *selector, "--json", "body,isCrossRepository")
    if pr is None:
        return None  # gh pr ready itself will report why.
    if pr.get("isCrossRepository"):
        return None
    body = pr["body"] if body is None else body
    log = work_log(body)
    if section(body, *VERIFICATION_TITLES) is None or log is None:
        return (
            "ready は検証済みの宣言。checkout skill を実行し、PR 本文に「## 検証」節"
            "（英語の PR テンプレートなら ## Verification）と、"
            f"報告を入れた作業記録を書いてから ready にする（書式は pr-rule skill。{BODY_TIMING}）。" + checklist(cwd)
        )
    problems = report_problems(log, checkout_items(cwd), ready=True, session=session)
    head = git_output(cwd, "rev-parse", "HEAD") or ""
    target = report_target(log)
    if not target:
        problems.insert(0, f"`- 対象: <HEAD の SHA>` の行が無い（{cwd} の HEAD は {head[:10]}）")
    elif git_output(cwd, "rev-parse", "--verify", f"{target}^{{commit}}") != head:
        problems.insert(0, (
            f"対象 ({target}) が {cwd} の HEAD ({head[:10]}) と違う。"
            "差分の影響を受ける確認をやり直し、対象を HEAD に更新する。"
            "別の worktree で検証したなら、コマンドの先頭で `cd <worktree> &&` する"
            "（Codex の exec_command の workdir は hook に渡らない）"))
    if not problems:
        return None
    return report_violation("PR 本文の作業記録が checkout の報告として足りない", problems)


def violation(source, cwd, session=None, depth=0):
    """The reason to stop `source`, or None. `session` is the hook payload's session id."""
    if depth > 8:
        return None
    if leaks_secret(source):
        return SECRET_MESSAGE
    reason = zsh_special_violation(source) if depth == 0 else None
    if reason:
        return reason
    # Earlier commands on the same line run first: `gh pr ready --undo && git push`
    # and `gh pr edit --body-file f && gh pr ready` are in order.
    undone, edited_body, variables = False, None, assignments(source)
    for words in commands(source):
        args = unwrap(words)
        if not args:
            continue
        name, args = Path(args[0]).name, args[1:]
        if name == "cd" and args:
            cwd = change_dir(args[0], cwd)
            continue
        if name in {"bash", "sh", "zsh"}:
            for i, option in enumerate(args[:-1]):
                if re.fullmatch(r"-[^-]*c[^-]*", option):
                    reason = violation(args[i + 1], cwd, session, depth + 1)
                    if reason:
                        return reason
                    break
        if name == "git-branch-all":
            return WORKTREE_MESSAGE
        if name == "git":
            args, alias, git_cwd = git_command(args, cwd)
            if not args:
                continue
            if args[0] == "switch":
                return WORKTREE_MESSAGE
            if args[0] == "checkout":
                before_paths = args[1:args.index("--")] if "--" in args else args[1:]
                changes_branch = any(
                    a in {"--detach", "--orphan"} or a.startswith(("-b", "-B", "--orphan="))
                    for a in before_paths
                )
                # --ours/--theirs only take paths, so they cannot switch branches.
                names_paths = "--" in args or {"--ours", "--theirs"} & set(before_paths)
                if not names_paths or changes_branch:
                    return WORKTREE_MESSAGE
            if args[0] == "push" and not undone and not {"-d", "--delete"} & set(args):
                if git_cwd is None:
                    return UNKNOWN_CWD_MESSAGE
                for branch in push_branches(args[1:], git_cwd):
                    pr = open_pr(git_cwd, branch)
                    if pr and not pr["isDraft"] and not pr.get("isCrossRepository"):
                        return (
                            f"PR #{pr['number']} は ready（検証済み）。push する前に gh pr ready --undo で"
                            " draft に戻す。差分の影響を受ける確認をやり直したら gh pr ready。"
                        )
            if alias:
                expanded = alias[1:] if alias.startswith("!") else "git " + alias
                reason = violation(expanded + " " + shlex.join(args[1:]), cwd, session, depth + 1)
                if reason:
                    return reason
        if name != "gh":
            continue
        # gh's global repository/hostname flags can precede the subcommand.
        repo_flag = None
        while args and args[0].startswith("-"):
            option = args.pop(0)
            if option in {"-R", "--repo"} and args:
                repo_flag = args.pop(0)
            elif option.startswith("--repo="):
                repo_flag = option.split("=", 1)[1]
            elif option == "--hostname" and args:
                args.pop(0)
        if {"-h", "--help"} & set(args):
            continue
        if args[:2] == ["pr", "checkout"] or (
            args[:1] == ["stack"] and len(args) > 1
            and args[1] in {"init", "add", "checkout", "rebase"}
        ):
            return WORKTREE_MESSAGE
        rest = args[2:]
        if args[:2] in (["pr", "create"], ["pr", "edit"]):
            body_file = flagged(rest, "--body-file", "-F")
            if args[1] == "create" and body_file is None:
                return "PR 本文はファイルに書き、--body-file で渡す。"
            reason = body_file_violation(body_file, cwd, variables)
            if reason:
                return reason
            if args[1] == "edit" and body_file not in (None, "-") and cwd is not None:
                try:
                    edited_body = expand(body_file, cwd, variables).read_text()
                except OSError:
                    pass  # gh will report the missing file.
        if args[:2] == ["pr", "create"]:
            if "--draft" not in rest and "-d" not in rest:
                if cwd is None:
                    return UNKNOWN_CWD_MESSAGE
                target = flagged(rest, "--repo", "-R") or repo_flag
                if not create_is_cross_repository(cwd, target):
                    return DRAFT_MESSAGE
        if args[:2] == ["pr", "ready"] and "--undo" in rest:
            undone = True
        elif args[:2] == ["pr", "ready"]:
            if cwd is None:
                return UNKNOWN_CWD_MESSAGE
            selector = [a for i, a in enumerate(rest)
                        if not a.startswith("-") and (i == 0 or rest[i - 1] not in GH_VALUED_OPTIONS)][:1]
            repo = flagged(rest, "--repo", "-R") or repo_flag
            reason = ready_violation(cwd, selector + (["--repo", repo] if repo else []), session, edited_body)
            if reason:
                return reason
    return None


def main():
    if sys.argv[1:] == ["--check-install"]:
        return 0
    payload = json.load(sys.stdin)
    source = payload.get("tool_input", {}).get("command", "")
    reason = violation(source, payload.get("cwd") or os.getcwd(), payload.get("session_id"))
    if reason:
        print(reason, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
