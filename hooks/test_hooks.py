"""Run with the Python environment prepared by install.py."""

import importlib.util
import json
import os
import shlex
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock


HOOKS = Path(__file__).resolve().parent
ROOT = HOOKS.parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, HOOKS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


guard = load("bash-guard")
skills = load("skill-guard")
writing = load("writing-lint")
language = load("language-guard")
sync = load("install")


class GuardTests(unittest.TestCase):
    def test_branch_changes_are_rejected(self):
        cases = [
            "git switch topic", "git checkout topic", "git checkout -b topic --",
            "git checkout --orphan topic --", "git checkout --detach HEAD --",
            "git -C /tmp switch topic", "env X=1 /usr/bin/git switch topic",
            "command git switch topic", "git status && git switch topic",
            "if true; then git switch topic; fi", 'echo "$(git switch topic)"',
            "bash -lc 'git switch topic'", "bash --norc -c 'git switch topic'",
            "gh pr checkout 123",
            "gh -R owner/repo pr checkout 123", "gh stack checkout 123",
            "gh stack rebase", "git-branch-all",
            "git -c alias.test-switch='switch' test-switch topic",
        ]
        for source in cases:
            with self.subTest(source=source):
                self.assertEqual(guard.violation(source, ROOT), guard.WORKTREE_MESSAGE)

    def test_repo_aliases_are_rejected(self):
        for alias in ("co", "sw", "swc"):
            source = f"git -c include.path={ROOT / 'home/.gitconfig'} {alias} topic"
            with self.subTest(alias=alias):
                self.assertEqual(guard.violation(source, ROOT), guard.WORKTREE_MESSAGE)

    def test_safe_commands_and_command_text_are_allowed(self):
        cases = [
            "git branch", "git branch topic", "git worktree add /tmp/wt topic",
            "git restore file.txt", "git checkout -- file.txt",
            "git checkout HEAD~1 -- file.txt", "git checkout -- -branch-file",
            "git checkout --theirs file.txt", "git checkout --ours a.txt b.txt",
            "git diff", "gh pr view 123", "gh stack link 1 2",
            'echo "git switch topic"', "# git switch topic\ngit status",
            "cat <<'EOF'\ngit switch topic\ngh pr create\nEOF\ngit status\n",
            "printf '%s' 'gh pr create'", 'echo "a;b"',
            "gh pr create --help", "gh pr ready -h", "gh pr checkout --help",
        ]
        for source in cases:
            with self.subTest(source=source):
                self.assertIsNone(guard.violation(source, ROOT))

    def test_commands_that_print_secrets_are_rejected(self):
        cases = [
            "gh auth token", "gh auth status -t", "gh --hostname github.com auth status --show-token",
            "gcloud auth print-access-token", "gcloud auth application-default print-access-token",
            "git credential fill", "git -C /tmp credential-osxkeychain get",
            "security find-generic-password -s svc -w", "security dump-keychain",
            "op read op://vault/item/field", "op inject -i template", "op item get item --reveal",
            "env", "env -u PATH", "printenv", "printenv GITHUB_TOKEN", "set",
            'echo "$GITHUB_TOKEN"', "printf '%s' ${NPM_TOKEN}", "echo key=$OPENAI_API_KEY",
            "echo $AWS_SECRET_ACCESS_KEY", "echo ${GITHUB_PAT}",
            "bash -c 'gh auth token'", "ls && gh auth token", "{ gh auth token; }",
            # The value reaches the output through echo, a passthrough pipe or stderr.
            'echo "$(gh auth token)"', "gh auth token | head -c 4", "gh auth token | tee /tmp/t",
            "env | grep PATH", "gh auth token >&2", "gh auth token > /dev/stderr",
            "gh auth token 2>/dev/null",
        ]
        for source in cases:
            with self.subTest(source=source):
                self.assertEqual(guard.violation(source, ROOT), guard.SECRET_MESSAGE)

    def test_commands_that_use_secrets_without_printing_are_allowed(self):
        cases = [
            "gh auth status", "env FOO=1 make", "printenv HOME", "op run -- make deploy",
            "op read --out-file /tmp/value op://vault/item/field", "op item get item",
            "security find-generic-password -s svc", 'echo "${#GITHUB_TOKEN}"',
            '[ -n "$GITHUB_TOKEN" ]', "echo GITHUB_TOKEN is required", "set -euo pipefail",
            "git credential-osxkeychain erase", "gh auth token --help",
            # The value goes to a variable, an argument, a file or a command that only reads it.
            "GH_TOKEN=$(gh auth token) gh api user", "X=$(gh auth token)",
            "export GH_TOKEN=$(gh auth token)", "GH_TOKEN=$(gh auth token) echo done",
            'curl -H "Authorization: Bearer $(gcloud auth print-access-token)" https://example.com',
            "gh auth token | docker login ghcr.io -u me --password-stdin", "gh auth token | pbcopy",
            "gh auth token 2>/dev/null | pbcopy", 'echo "$(gh auth token)" | pbcopy',
            'printf "%s" "$GH_TOKEN" | gh secret set GH_TOKEN', "env | wc -l",
            "gh auth token > /tmp/t", "gh auth token &>/dev/null", "{ gh auth token; } > /tmp/t",
            # Not secret names, or not expanded.
            "echo $TOKEN_COUNT $MAX_TOKENS $TOKENIZER $PASSWORD_FILE $AWS_ACCESS_KEY_ID $PATH",
            "echo '$GITHUB_TOKEN'",
        ]
        for source in cases:
            with self.subTest(source=source):
                self.assertIsNone(guard.violation(source, ROOT))

    def test_zsh_special_variable_assignment_is_rejected(self):
        with mock.patch.dict(os.environ, SHELL="/bin/zsh"):
            for source in ["make; status=$?; git restore f", "status=1 true", "x && status=0"]:
                self.assertIn("zsh では status は", guard.violation(source, ROOT), source)
            for source in ["for path in a/*.md; do rg x $path; done", "path=(/bin)", "f() { local path=x; }"]:
                self.assertIn("zsh では path は", guard.violation(source, ROOT), source)
            for source in ["rc=$?", 'echo "status=1"', "bash -c 'status=1; echo $status'", "git status",
                           "for file in a/*.md; do echo $file; done", "pathname=x", "echo $path"]:
                self.assertIsNone(guard.violation(source, ROOT), source)
        with mock.patch.dict(os.environ, SHELL="/bin/bash"):
            self.assertIsNone(guard.violation("status=1; for path in a; do :; done", ROOT))

    def test_command_after_heredoc_is_checked(self):
        self.assertEqual(guard.violation(
            "cat <<'EOF'\nexample\nEOF\ngit switch topic\n", ROOT,
        ), guard.WORKTREE_MESSAGE)

    def test_hook_entry_point(self):
        payload = json.dumps({"cwd": str(ROOT), "tool_name": "Bash",
                              "tool_input": {"command": "git switch topic"}})
        result = subprocess.run(["bash", str(HOOKS / "run"), "bash-guard"], input=payload, text=True,
                                capture_output=True)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("ブランチ切り替えは禁止", result.stderr)


class PrStateGateTests(unittest.TestCase):
    """Own-repo PRs are created as drafts; ready and push check the 検証 section.

    A PR from a fork into another repository skips that ceremony.
    """

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "re po"  # a space must not break path parsing
        self.repo.mkdir()
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="T", GIT_AUTHOR_EMAIL="t@example.invalid",
                        GIT_COMMITTER_NAME="T", GIT_COMMITTER_EMAIL="t@example.invalid")
        self.git("init", "--template=", "-b", "feature")
        self.git("commit", "--allow-empty", "-m", "a")
        self.bindir = self.repo.parent / "bin"
        self.bindir.mkdir()
        (self.bindir / "gh").write_text(
            "#!/bin/bash\n"
            f"printf '%s\\n' \"$*\" >> {shlex.quote(str(self.bindir / 'calls'))}\n"
            f"[[ $2 == list ]] && cat {shlex.quote(str(self.bindir / 'prs'))}\n"
            f"[[ $2 == view ]] && cat {shlex.quote(str(self.bindir / 'view'))}\n"
            "exit 0\n"
        )
        (self.bindir / "gh").chmod(0o755)
        self.calls = self.bindir / "calls"
        self.open_prs("[]")
        original = os.environ["PATH"]
        os.environ["PATH"] = f"{self.bindir}:{original}"
        self.addCleanup(os.environ.__setitem__, "PATH", original)

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env, text=True,
                              check=True, capture_output=True).stdout.strip()

    def open_prs(self, listing):
        (self.bindir / "prs").write_text(listing)

    REVIEW = "- レビュー: done\n  - consult (codex): 指摘 2 件。1 件却下（呼び出し元で検証済み）\n  - code-review: skip — 1 行の設定変更"

    def report(self, target=None, line="- 対象: {}", review=REVIEW, items=None):
        """checkout の報告の形: 対象、レビュー（1 回ごとにネスト）、項目ごとの状態の行"""
        target = target or self.git("rev-parse", "HEAD")
        if items is None:
            items = ["- 目的, 設計, 簡潔さ, 差分: done — 差分を読み直した",
                     "- 動作確認: done — 「検証」節参照", "- 規約、コメント、文章: done", "- テスト: skip — 設定だけの変更",
                     "- 文書, design doc: skip — 判断を含まない"]
        return "\n".join([line.format(target), review, *items])

    def pr_body(self, report=None, **kwargs):
        # pr-rule の形: 読み手向けの検証節と、本文の最後に畳んだ作業記録（checkout の報告）
        body = ("## 目的\n\n- 対象: 一覧画面の並び順\n\n## 検証\n\n修正前に落ちるテストを足した\n\n"
                "## Issues\n\nCloses SMO-1\n\n<details>\n<summary>作業記録</summary>\n\n"
                f"- セッション: claude/m1 · s1\n{report or self.report(**kwargs)}\n\n</details>\n")
        (self.bindir / "view").write_text(json.dumps({"body": body}))
        return body

    def test_create_needs_draft_and_a_body_file(self):
        self.assertIn("--body-file", guard.violation("gh pr create --draft --body text", self.repo))
        self.assertIn("--draft", guard.violation("gh pr create -F /tmp/pr.md", self.repo))
        for source in ["gh pr create --draft --body-file /tmp/pr.md",
                       "gh pr create -d --title t --body-file=.kohii/PR_BODY.md",
                       "gh pr edit 12 -b text", "gh pr edit 12 --add-label bug"]:
            self.assertIsNone(guard.violation(source, self.repo), source)
        self.assertFalse(self.calls.exists())  # no gh call for create/edit

    def test_create_skips_draft_when_head_and_base_differ(self):
        source = "gh pr create --title t --body-file .kohii/PR_BODY.md"
        self.git("remote", "add", "origin", "git@github.com:me/repo.git")
        self.assertIn("--draft", guard.violation(source, self.repo))
        self.git("remote", "add", "upstream", "https://github.com/other/repo.git")
        self.assertIsNone(guard.violation(source, self.repo))
        self.git("config", "remote.origin.gh-resolved", "base")
        self.assertIn("--draft", guard.violation(source, self.repo))
        self.assertIn("--draft", guard.violation(source + " --repo me/repo", self.repo))
        self.assertIsNone(guard.violation("gh -R other/repo pr create -F body.md", self.repo))
        self.assertIsNone(guard.violation(source + " --repo other/repo", self.repo))
        self.assertIsNone(guard.violation(source + " --repo=other/repo", self.repo))
        self.assertFalse(self.calls.exists())  # decided from remotes, not gh

    def test_ready_needs_the_pr_body_to_report_on_head(self):
        (self.bindir / "view").write_text(json.dumps({"body": "## 目的\n\nまだ\n"}))
        reason = guard.violation("gh pr ready", self.repo)
        self.assertIn("「## 検証」節", reason)
        self.assertIn("動かして確認したか", reason)  # the checkout checklist itself
        self.pr_body(target=self.git("rev-parse", "--short=7", "HEAD"))
        self.assertIsNone(guard.violation("gh pr ready", self.repo))
        self.assertIsNone(guard.violation("gh pr ready 12", self.repo))
        self.assertIn("pr view 12 --json body,isCrossRepository", self.calls.read_text())
        for line in ["対象: {}", "- 対象: `{}`"]:
            self.pr_body(line=line)
            self.assertIsNone(guard.violation("gh pr ready", self.repo), line)
        self.pr_body(line="確認した: {}")  # 目的の「対象: 一覧画面の…」は SHA ではないので拾わない
        self.assertIn("`- 対象: <HEAD の SHA>` の行が無い", guard.violation("gh pr ready", self.repo))
        self.pr_body()
        self.git("commit", "--allow-empty", "-m", "b")
        self.assertIn("HEAD", guard.violation("gh pr ready", self.repo))
        self.assertIsNone(guard.violation("gh pr ready --undo", self.repo))
        (self.bindir / "gh").write_text("#!/bin/bash\nexit 4\n")
        self.assertIsNone(guard.violation("gh pr ready", self.repo))  # gh pr ready will fail itself

    def test_ready_reads_the_pr_of_the_named_repository(self):
        self.pr_body()
        self.assertIsNone(guard.violation("gh pr ready 12 -R me/other", self.repo))
        self.assertIsNone(guard.violation("gh pr ready --repo=me/other 12", self.repo))
        self.assertIsNone(guard.violation("gh -R me/other pr ready 12", self.repo))
        self.assertEqual(self.calls.read_text().splitlines(),
                         ["pr view 12 --repo me/other --json body,isCrossRepository"] * 3)

    def test_ready_needs_a_single_report(self):
        self.pr_body(report=self.report(target="0000000") + "\n" + self.report())
        self.assertIn("報告が2つある", guard.violation("gh pr ready", self.repo))

    def test_ready_needs_a_status_line_for_every_checkout_item(self):
        self.pr_body(items=["- 目的: done", "- Checkout:", "  - 動作確認: done — E2E で確認"])
        reason = guard.violation("gh pr ready", self.repo)
        self.assertIn("  - 動作確認: 変更した挙動そのものを動かして確認したか", reason)  # nested is not a status line
        self.assertNotIn("  - 目的:", reason)
        self.pr_body(items=self.report().splitlines()[4:] + ["- 動作確認: blocked — 実機が無い"])
        self.assertIn("blocked が残っている", guard.violation("gh pr ready", self.repo))

    def test_ready_needs_each_review_round_nested_under_the_review(self):
        self.pr_body(review="- レビュー: skip — 小さい差分")
        self.assertIn("skip しない", guard.violation("gh pr ready", self.repo))
        self.pr_body(review="- レビュー: skip — ユーザー「review 不要」")
        self.assertIsNone(guard.violation("gh pr ready", self.repo))
        self.pr_body(review="- レビュー: done — architect のレビューで指摘 0 件")
        self.assertIn("`指摘 N 件`", guard.violation("gh pr ready", self.repo))
        self.pr_body(review="- レビュー: done\n  - code-review: skip — 小さい\n- メモ: 指摘 3 件")
        self.assertIn("`指摘 N 件`", guard.violation("gh pr ready", self.repo))

    def test_ready_needs_code_review_counted_or_skipped_with_a_reason(self):
        consult = "- レビュー: done\n  - consult (codex): 指摘 2 件\n"
        for line in ["", "  - code-review: skip", "  - code-review: skip。", "  - code-review: skipped",
                     "  - code-review: done"]:
            self.pr_body(review=consult + line)
            reason = guard.violation("gh pr ready", self.repo)
            self.assertIn("code-review の行", reason, line)
            self.assertIn("を読み直し", reason)  # a missed step means the skills have faded
        for line in ["  - code-review (high): 指摘 0 件", "  - code-review (high): 指摘なし",
                     "  - /code-review: skip（typo の修正だけ）",
                     "  - code-review: skip。typo の修正だけのため", "  - code-review 10 件"]:
            self.pr_body(review=consult + line)
            self.assertIsNone(guard.violation("gh pr ready", self.repo), line)

    def test_ready_needs_the_items_of_the_repository_checklist(self):
        (self.repo / ".agents").mkdir()
        (self.repo / ".agents/checkout.md").write_text(
            "# repo の checkout 項目\n\n- **リリースノート**: 利用者に見える変更を書いたか\n")
        self.pr_body()
        self.assertIn("利用者に見える変更を書いたか", guard.violation("gh pr ready", self.repo))
        self.pr_body(items=self.report().splitlines()[4:] + ["- リリースノート, ADR: skip — 内部の変更"])
        self.assertIsNone(guard.violation("gh pr ready", self.repo))
        self.pr_body(items=self.report().splitlines()[4:] + ["- リリースノート・ADR: skip — 内部の変更"])
        self.assertIsNone(guard.violation("gh pr ready", self.repo))

    def test_ready_needs_a_line_for_the_session_marking_it_ready(self):
        self.pr_body()
        self.assertIsNone(guard.violation("gh pr ready", self.repo, "s1"))
        self.assertIn("(s2)", guard.violation("gh pr ready", self.repo, "s2"))
        # agent-session の起動元の行は、その起動元のセッションの行ではない
        self.pr_body(report="  - 起動元: claude/m0 · s2\n" + self.report())
        self.assertIsNone(guard.violation("gh pr ready", self.repo, "s1"))
        self.assertIn("(s2)", guard.violation("gh pr ready", self.repo, "s2"))
        self.assertIn("(s2)", guard.violation("bash -c 'gh pr ready'", self.repo, "s2"))

    def test_create_and_edit_check_the_report_in_the_body_file(self):
        body_file = self.repo / ".kohii/PR_BODY.md"
        body_file.parent.mkdir()
        create = "gh pr create --draft --body-file .kohii/PR_BODY.md"
        body_file.write_text("## 目的\n\nまだ\n\n<details>\n<summary>作業記録</summary>\n\n"
                             "- セッション: claude/m1 · s1\n</details>\n")
        self.assertIsNone(guard.violation(create, self.repo))  # no report yet in a draft
        body_file.write_text(self.pr_body(self.report(review="- Checkout:\n  - done: レビューした", items=[])))
        self.assertIn("  - 動作確認:", guard.violation(create, self.repo))  # a report starts at its `対象:` line
        body_file.write_text(self.pr_body(review="- レビュー: done", items=["- 動作確認: blocked — 実機が無い"]))
        reason = guard.violation(create, self.repo)
        self.assertIn(".kohii/PR_BODY.md の作業記録", reason)
        self.assertIn("`指摘 N 件`", reason)
        self.assertIn("を読み直し", reason)
        self.assertIn("報告を本文から外して draft を作る", reason)  # checkout may still be running
        self.assertNotIn("blocked が残っている", reason)  # a draft may be blocked
        self.assertEqual(reason, guard.violation("gh pr edit 12 -F .kohii/PR_BODY.md", self.repo))
        body_file.write_text(self.pr_body())
        self.assertIsNone(guard.violation(create, self.repo))
        self.assertIsNone(guard.violation("gh pr edit 12 --body-file=missing.md", self.repo))  # gh reports it
        self.assertFalse(self.calls.exists())  # no gh call for create/edit

    def test_ready_skips_the_verification_section_for_a_fork_pr(self):
        (self.bindir / "view").write_text(json.dumps({
            "body": "## Summary\n\nupstream\n",
            "isCrossRepository": True,
        }))
        self.assertIsNone(guard.violation("gh pr ready", self.repo))
        (self.bindir / "view").write_text(json.dumps({
            "body": "## Summary\n\nupstream\n",
            "isCrossRepository": False,
        }))
        self.assertIn("「## 検証」節", guard.violation("gh pr ready", self.repo))

    def test_ready_accepts_the_verification_heading_of_an_english_template(self):
        body = self.pr_body().replace("## 検証", "## Verification")
        (self.bindir / "view").write_text(json.dumps({"body": body}))
        self.assertIsNone(guard.violation("gh pr ready", self.repo))
        (self.bindir / "view").write_text(json.dumps({"body": body.replace("## Verification", "## Notes")}))
        self.assertIn("本文ファイルはコマンドの実行前に読む", guard.violation("gh pr ready", self.repo))

    def test_push_is_blocked_only_onto_a_ready_pr(self):
        push = "git push origin feature"
        self.assertIsNone(guard.violation(push, self.repo))
        self.assertIn(
            "pr list --head feature --state open --json number,isDraft,isCrossRepository",
            self.calls.read_text(),
        )
        self.open_prs('[{"number": 12, "isDraft": true}]')
        self.assertIsNone(guard.violation(push, self.repo))
        self.open_prs('[{"number": 12, "isDraft": false}]')
        self.assertIn("gh pr ready --undo", guard.violation(push, self.repo))
        self.open_prs('[{"number": 12, "isDraft": false, "isCrossRepository": true}]')
        self.assertIsNone(guard.violation(push, self.repo))
        self.open_prs('[{"number": 12, "isDraft": false}]')
        self.assertIn("#12", guard.violation(f"git -C {shlex.quote(str(self.repo))} push", self.repo.parent))
        self.assertIsNone(guard.violation("git push origin --delete feature", self.repo))
        self.calls.unlink()
        self.git("branch", "-m", "local-name")
        for source in ["git push --force-with-lease=feature:abc origin HEAD:feature",
                       "git push origin +local-name:refs/heads/feature"]:
            self.assertIn("#12", guard.violation(source, self.repo), source)
            self.assertIn("pr list --head feature ", self.calls.read_text())
        self.git("remote", "add", "origin", str(self.repo))
        self.git("fetch", "-q", "origin")
        self.git("update-ref", "refs/remotes/origin/feature", "HEAD")
        self.git("branch", "--set-upstream-to=origin/feature")
        self.calls.unlink()
        self.assertIn("#12", guard.violation("git push", self.repo))
        self.assertIn("pr list --head feature ", self.calls.read_text())
        (self.bindir / "gh").write_text("#!/bin/bash\nexit 4\n")
        self.assertIsNone(guard.violation(push, self.repo))  # gh cannot answer: the push will fail too

    def test_commands_earlier_on_the_line_run_first(self):
        self.open_prs('[{"number": 12, "isDraft": false}]')
        self.assertIsNone(guard.violation("gh pr ready --undo && git push", self.repo))
        self.assertIn("gh pr ready --undo", guard.violation("git push && gh pr ready --undo", self.repo))
        body_file = self.repo / ".kohii/PR_BODY.md"
        body_file.parent.mkdir()
        body_file.write_text(self.pr_body())
        (self.bindir / "view").write_text(json.dumps({"body": "## 目的\n\nまだ\n"}))
        self.assertIsNone(guard.violation("gh pr edit --body-file .kohii/PR_BODY.md && gh pr ready", self.repo))
        folder = shlex.quote(str(body_file.parent))
        self.assertIsNone(guard.violation(
            f"S={folder}; gh pr edit --body-file $S/PR_BODY.md >/dev/null && gh pr ready", self.repo))
        self.assertIsNone(guard.violation(
            f"S={folder} && gh pr edit -F ${{S}}/PR_BODY.md && gh pr ready", self.repo))
        self.assertIn("「## 検証」節", guard.violation("gh pr ready && gh pr edit -F .kohii/PR_BODY.md", self.repo))

    def test_unresolvable_directory_blocks_only_gated_commands(self):
        for source in ['cd "$nowhere" && git push', "cd $(git-wt-path x) && git push",
                       "git -C $wt push", 'cd "$nowhere" && gh pr ready',
                       'cd "$nowhere" && gh pr create --body-file body.md']:
            self.assertEqual(guard.violation(source, self.repo), guard.UNKNOWN_CWD_MESSAGE, source)
        self.assertIsNone(guard.violation('cd "$nowhere" && git status && ls', self.repo))


class SkillGuardTests(unittest.TestCase):
    """A call waits until the conversation making it has loaded the skill it needs."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.repo = self.dir / "repo"
        subprocess.run(["git", "init", "-q", "--template=", str(self.repo)], check=True)
        self.log = self.dir / "session.jsonl"
        self.log.write_text('{"type":"user","message":{"content":"technical-writing で書いて"}}\n')

    def payload(self, path, tool="Write", agent=None):
        payload = {"tool_name": tool, "tool_input": {"file_path": str(path)},
                   "transcript_path": str(self.log)}
        return dict(payload, agent_id=agent) if agent else payload

    def append(self, log, entry):
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a") as f:
            f.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n")

    def load_skill(self, log, skill="technical-writing"):
        self.append(log, {"type": "user", "isMeta": True, "message": {"content": [{
            "type": "text",
            "text": f"Base directory for this skill: /h/.claude/skills/{skill}\n\n## 背景",
        }]}})

    def test_a_skill_waits_for_both_skills(self):
        edit = self.payload(self.repo / "skills/x/SKILL.md", tool="Edit")
        self.load_skill(self.log)
        self.assertEqual(skills.violation(edit), skills.INSTRUCTION_MESSAGE)
        self.load_skill(self.log, "instruction-writing")
        self.assertIsNone(skills.violation(edit))

    def test_instructions_wait_for_instruction_writing(self):
        installed = self.dir / "home/.claude/skills"
        installed.mkdir(parents=True)
        (installed / "x").symlink_to(self.repo / "src/x")  # resolves outside any skills directory
        targets = [self.repo / ".agents/skills/x/references/a.md", self.dir / "home/.codex/skills/x/b.md",
                   installed / "x/c.md", self.dir / "SKILL.md",
                   self.repo / "AGENTS.md", self.repo / "pkg/CLAUDE.md", self.dir / "home/.claude/CLAUDE.md"]
        self.load_skill(self.log)  # Markdown in a repo needs technical-writing too
        for path in targets:
            self.assertEqual(skills.violation(self.payload(path)), skills.INSTRUCTION_MESSAGE, path)
        self.assertIsNone(skills.violation(self.payload(self.repo / "skills/x/run.py")))
        self.load_skill(self.log, "instruction-writing")
        for path in targets:
            self.assertIsNone(skills.violation(self.payload(path)), path)

    def test_prose_waits_for_the_skill(self):
        targets = [self.repo / "README.md", self.repo / "docs/new.md",
                   self.dir / "visualize/page.html", self.dir / "review-map/pr.html",
                   self.dir / "design-doc/pr.src.html", self.dir / "scratchpad/report.html"]
        for path in targets:
            self.assertEqual(skills.violation(self.payload(path)), skills.WRITING_MESSAGE, path)
        self.load_skill(self.log)
        for path in targets:
            self.assertIsNone(skills.violation(self.payload(path, tool="Edit")), path)

    def test_posting_prose_through_a_connector_waits_for_the_skill(self):
        def post(tool, **tool_input):
            return {"tool_name": tool, "tool_input": tool_input, "transcript_path": str(self.log)}
        report = "## 原因\n\n" + "調べた結果をまとめる。" * 30
        posts = [post("mcp__claude_ai_Notion__notion-create-pages", pages=[{"content": report}]),
                 post("mcp__claude_ai_Slack__slack_send_message", channel_id="C1", message=report),
                 post("mcp__claude_ai_Linear__save_comment", issueId="X-1", body=report),
                 post("mcp__sentry__add_issue_note", issueId="1", note=report)]
        for payload in posts:
            self.assertEqual(skills.violation(payload), skills.WRITING_MESSAGE, payload["tool_name"])
        for payload in [post("mcp__claude_ai_Linear__save_issue", id="X-1", state="Done"),
                        post("mcp__claude_ai_Slack__slack_send_message", channel_id="C1", message="了解です"),
                        post("mcp__claude_ai_Figma__use_figma", code=report),
                        post("mcp__claude_ai_Notion__notion-fetch", id=report)]:
            self.assertIsNone(skills.violation(payload), payload)
        self.load_skill(self.log)
        for payload in posts:
            self.assertIsNone(skills.violation(payload), payload["tool_name"])

    def test_bash_writes_to_markdown_wait_for_the_skill(self):
        def bash(command):
            return {"tool_name": "Bash", "tool_input": {"command": command},
                    "cwd": str(self.repo), "transcript_path": str(self.log)}
        writes = ["cat > docs/notes.md <<'EOF'\n# メモ\nEOF",
                  "echo '- 追記' >> README.md",
                  "printf x | tee -a CHANGELOG.md",
                  "sed -i '' 's/古い/新しい/' README.md",
                  "perl -pi -e 's/^- 対象: TODO$/- 対象: abc/' .kohii/PR_BODY.md",
                  "python3 - <<'EOF'\np = '.kohii/PR_BODY.md'\ns = open(p).read()\nopen(p, 'w').write(s)\nEOF",
                  f"python3 -c \"from pathlib import Path; Path('{self.repo}/README.md').write_text('x')\""]
        for command in writes:
            self.assertEqual(skills.violation(bash(command)), skills.WRITING_MESSAGE, command)
        instruction = bash("sed -i '' 's/a/b/' skills/x/SKILL.md")
        self.assertEqual(skills.violation(instruction), skills.WRITING_MESSAGE)
        writes.append("python3 - .kohii/PR_BODY.md <<'EOF'\nimport sys\nopen(sys.argv[1], 'w').write('x')\nEOF")
        mentions = bash("B=/tmp/body.md\npython3 - \"$B\" <<'EOF'\nimport sys\np = sys.argv[1]\n"
                        "s = open(p).read().replace('x', '- 規約: done — AGENTS.md・constitution と照合した。AGENTS.md と CLAUDE.md を読んだ')\n"
                        "open(p, 'w').write(s)\nEOF")
        self.assertIsNone(skills.violation(mentions))
        reads = ["cat README.md", "sed -n 1,20p README.md | grep -i 節", "git diff -- README.md > /dev/null",
                 "python3 - <<'EOF'\nprint(open('README.md').read())\nEOF",
                 "cat README.md > /tmp/copy.md", "jq . a.json > out.json"]
        for command in reads:
            self.assertIsNone(skills.violation(bash(command)), command)
        self.load_skill(self.log)
        for command in writes:
            self.assertIsNone(skills.violation(bash(command)), command)
        self.assertEqual(skills.violation(instruction), skills.INSTRUCTION_MESSAGE)

    def test_code_review_waits_for_review_fix_loop(self):
        def skill(name):
            return {"tool_name": "Skill", "tool_input": {"skill": name, "args": "high 1213"},
                    "transcript_path": str(self.log)}
        self.assertEqual(skills.violation(skill("code-review")), skills.REVIEW_MESSAGE)
        self.assertIsNone(skills.violation(skill("checkout")))
        self.load_skill(self.log, "review-fix-loop")
        self.assertIsNone(skills.violation(skill("code-review")))

    def test_other_edits_pass(self):
        for path in [self.repo / "main.py", self.repo / "page.html", self.dir / "scratch.md"]:
            self.assertIsNone(skills.violation(self.payload(path)), path)
        self.assertIsNone(skills.violation(self.payload(self.repo / "README.md", tool="Read")))

    def test_quoting_the_marker_does_not_count(self):
        self.append(self.log, {"type": "user", "message": {"content": [{
            "type": "tool_result", "content": "a.jsonl\nBase directory for this skill: "
            "/h/.claude/skills/technical-writing\n",
        }]}})
        self.assertEqual(skills.violation(self.payload(self.repo / "README.md")), skills.WRITING_MESSAGE)

    def test_a_skill_carried_over_compaction_counts(self):
        self.append(self.log, {"type": "attachment", "attachment": {"type": "invoked_skills", "skills": [{
            "name": "technical-writing", "path": "userSettings:technical-writing",
            "content": "Base directory for this skill: /h/.claude/skills/technical-writing\n\n## 背景",
        }]}})
        self.assertIsNone(skills.violation(self.payload(self.repo / "README.md")))

    def test_reading_the_skill_file_counts(self):
        self.append(self.log, {"type": "assistant", "message": {"content": [{
            "type": "tool_use", "name": "Read",
            "input": {"file_path": "/d/skills/shared/technical-writing/SKILL.md"},
        }]}})
        self.assertIsNone(skills.violation(self.payload(self.repo / "README.md")))

    def test_reading_the_skill_file_by_path_counts(self):
        self.append(self.log, {"type": "assistant", "message": {"content": [{
            "type": "tool_use", "name": "Read",
            "input": {"path": "/d/skills/shared/technical-writing/SKILL.md"},
        }]}})
        self.assertIsNone(skills.violation(self.payload(self.repo / "README.md")))

    def test_a_subagent_loads_it_itself(self):
        own = self.dir / "session/subagents/agent-a1.jsonl"
        self.append(own, {"type": "user", "message": {"content": "依頼"}})
        self.load_skill(self.log)
        path = self.repo / "README.md"
        self.assertEqual(skills.violation(self.payload(path, agent="a1")), skills.WRITING_MESSAGE)
        self.load_skill(own)
        self.assertIsNone(skills.violation(self.payload(path, agent="a1")))

    def test_unreadable_transcript_passes(self):
        self.log.unlink()
        self.assertIsNone(skills.violation(self.payload(self.repo / "README.md")))

    def test_entry_point_exits_2_with_the_reason(self):
        result = subprocess.run(["bash", str(HOOKS / "run"), "skill-guard"], text=True,
                                input=json.dumps(self.payload(self.repo / "README.md")),
                                capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr.strip(), skills.WRITING_MESSAGE)


class LanguageGuardTests(unittest.TestCase):
    ENGLISH = ("I've handed the implementation to Codex. When it finishes, I'll check the diff "
               "and run the checks before marking the PR ready for review.")

    def transcript(self, prompt, reply):
        path = Path(tempfile.mkdtemp()) / "t.jsonl"
        lines = [{"type": "user", "message": {"content": prompt}},
                 {"type": "assistant", "message": {"content": [{"type": "text", "text": reply}]}}]
        path.write_text("\n".join(json.dumps(l) for l in lines))
        return {"transcript_path": str(path)}

    def test_english_reply_is_sent_back_even_to_an_english_prompt(self):
        self.assertEqual(language.violation(self.transcript(self.ENGLISH, self.ENGLISH)), language.MESSAGE)

    def test_judges_the_reply_after_the_last_user_message(self):
        self.assertIsNone(language.violation(self.transcript(self.ENGLISH, "")))

    def test_japanese_reply_with_identifiers_passes(self):
        reply = ("`gh-ci-result` に複数の対象を渡すとエラーにした。`bin/gh-ci-result.test.sh` で "
                 "NO_FAILED_JOB の出力と one target per call のエラーを確かめた。CI_STATUS=failure のときの挙動は変えていない。")
        self.assertIsNone(language.violation({"last_assistant_message": reply}))

    def test_english_reply_naming_a_japanese_term_is_sent_back(self):
        reply = self.ENGLISH + " The 検証 section will point at the new commit."
        self.assertEqual(language.violation({"last_assistant_message": reply}), language.MESSAGE)

    def test_english_reply_quoting_a_japanese_name_is_sent_back(self):
        reply = "I made a new page for your wife called 「うちに届く返礼品 2026–27」.\n\n" + self.ENGLISH
        self.assertEqual(language.violation({"last_assistant_message": reply}), language.MESSAGE)
        self.assertIsNone(language.violation({"last_assistant_message": "「うちに届く返礼品」を公開した。"}))

    def test_japanese_reply_with_english_in_the_middle_passes(self):
        rows = "\n".join(f"| 2026-10-{d:02} | tauri-updater-json | public | TypeScript |" for d in range(10, 20))
        reply = f"repo を最終 push 日順に並べた。\n\n| 最終 push | repo | 公開 | 言語 |\n|---|---|---|---|\n{rows}\n\n- {self.ENGLISH}"
        self.assertIsNone(language.violation({"last_assistant_message": reply}))

    def test_english_draft_in_a_code_block_passes(self):
        reply = "返信の下書き:\n\n```\n" + self.ENGLISH + "\n```"
        self.assertIsNone(language.violation({"last_assistant_message": reply}))

    def test_sends_back_only_once(self):
        payload = {"last_assistant_message": self.ENGLISH, "stop_hook_active": True}
        self.assertIsNone(language.violation(payload))

    def ask(self, question):
        options = [{"label": "Codex", "description": self.ENGLISH}, {"label": "Claude", "description": ""}]
        return {"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion",
                "tool_input": {"questions": [{"question": question, "header": "Reviewer", "options": options}]}}

    def test_english_question_is_denied(self):
        payload = self.ask("Proceed?")
        result = subprocess.run(["bash", str(HOOKS / "run"), "language-guard"], text=True,
                                input=json.dumps(payload), capture_output=True)
        output = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual((output["permissionDecision"], output["permissionDecisionReason"]),
                         ("deny", language.QUESTION_MESSAGE))

    def test_japanese_question_with_english_options_passes(self):
        self.assertIsNone(language.question_violation(self.ask("どちらにレビューさせる？")))


class WritingLintTests(unittest.TestCase):
    """Only NG expressions of the checklist, outside code and 「」."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def lines(self, issues):
        return [line for line, _ in issues]

    def test_markdown(self):
        text = "\n".join([
            "# 起動は1回。フックは中に置く",   # 1: a full stop in a heading is fine
            "変更が本番に着弾する。",           # 2: NG
            "「着弾」や `無言で` と書かない。",  # 3: quoted, a mention
            "```",
            "## 着弾。",                       # 5: code
            "```",
            "設計の要。要件の要約は腑に落ちる。",  # 7: only 「の要。」
        ])
        self.assertEqual(self.lines(writing.lint_markdown(text)), [2, 7])

    def test_html(self):
        text = "\n".join([
            "<title>起動は1回。フックは中に置く</title>",
            "<h2>方針</h2><p>例外が無言で消える</p>",
            "<pre>平らに。</pre><script>'着弾'</script><code>静かに</code>",
        ])
        self.assertEqual(self.lines(writing.lint_html(text)), [2])

    def run_hook(self, payload):
        return subprocess.run(["bash", str(HOOKS / "run"), "writing-lint"], text=True,
                              input=json.dumps(payload), capture_output=True)

    def test_an_edit_reports_only_the_lines_it_wrote(self):
        path = self.dir / "doc.md"
        path.write_text("既存の文が着弾する。\n新しい文が着弾する。\n")
        edit = {"tool_name": "Edit", "tool_input": {
            "file_path": str(path), "old_string": "新しい文", "new_string": "新しい文が着弾"}}
        result = self.run_hook(edit)
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"{path}:2:", result.stderr)
        self.assertNotIn(f"{path}:1:", result.stderr)
        write = {"tool_name": "Write", "tool_input": {"file_path": str(path), "content": "…"}}
        self.assertIn(f"{path}:1:", self.run_hook(write).stderr)

    def test_codex_patch(self):
        (self.dir / "a.md").write_text("既存の着弾\n追加の着弾\n")
        (self.dir / "b.html").write_text("<p>新規の着弾</p>\n")
        patch = "\n".join([
            "*** Begin Patch", "*** Update File: a.md", "@@", " 既存の着弾", "+追加の着弾",
            "*** Add File: b.html", "+<p>新規の着弾</p>", "*** End Patch"])
        result = self.run_hook({"tool_name": "apply_patch", "cwd": str(self.dir),
                                "tool_input": {"command": patch}})
        self.assertEqual(result.returncode, 2)
        self.assertIn("a.md:2:", result.stderr)
        self.assertNotIn("a.md:1:", result.stderr)
        self.assertIn("b.html:1:", result.stderr)

    def test_cursor_gets_additional_context(self):
        path = self.dir / "doc.md"
        path.write_text("# 起動の要となる\n")
        result = self.run_hook({"tool_name": "Write", "cursor_version": "2026.10.01",
                                "tool_input": {"file_path": str(path), "content": "…"}})
        self.assertEqual(result.returncode, 0)
        self.assertIn(f"{path}:1:", json.loads(result.stdout)["additional_context"])

    def test_grok_gets_additional_context(self):
        path = self.dir / "doc.md"
        path.write_text("# 起動の要となる\n")
        result = self.run_hook({"tool_name": "search_replace", "hookEventName": "post_tool_use",
                                "tool_input": {"path": str(path), "new_string": "起動の要となる"}})
        self.assertEqual(result.returncode, 0)
        body = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual(body["hookEventName"], "PostToolUse")
        self.assertIn(f"{path}:1:", body["additionalContext"])

    def test_clean_or_other_files_pass(self):
        for name, text in [("ok.md", "# 方針\n平易に書く。\n"), ("x.py", "# 着弾。\n")]:
            path = self.dir / name
            path.write_text(text)
            result = self.run_hook({"tool_name": "Write", "tool_input": {"file_path": str(path)}})
            self.assertEqual((result.returncode, result.stderr), (0, ""), name)


def registered(config):
    """(event, matcher, hook) of our handlers in a grouped config."""
    return [(event, group.get("matcher"), m.group(1))
            for event, groups in config["hooks"].items() for group in groups for h in group["hooks"]
            if (m := sync.OURS.search(h["command"]))]


class InstallTests(unittest.TestCase):
    def test_registers_the_table_beside_other_hooks_and_is_idempotent(self):
        other = {"type": "command", "command": "other-hook"}
        config = {"description": "existing", "hooks": {"PreToolUse": [{"matcher": "*", "hooks": [other]}]}}
        sync.register(config, "codex")
        first = json.dumps(config)
        sync.register(config, "codex")
        self.assertEqual(first, json.dumps(config))
        self.assertEqual(config["description"], "existing")
        self.assertEqual(config["hooks"]["PreToolUse"][0]["hooks"], [other])
        self.assertEqual(registered(config), sync.HOOKS["codex"])

    def test_keeps_registered_hooks_in_place(self):
        # Moving them would change the file, and Codex would ask to trust them again.
        ours = sync.register({}, "codex")["hooks"]["PreToolUse"][0]
        other = {"matcher": "*", "hooks": [{"type": "command", "command": "other-hook"}]}
        config = {"hooks": {"PreToolUse": [ours, other]}}
        sync.register(config, "codex")
        self.assertEqual(config["hooks"]["PreToolUse"], [ours, other])

    def test_drops_stale_and_excluded_hooks(self):
        stale = {"matcher": "Edit", "hooks": [{"type": "command", "command": "bash /old/hooks/run writing-lint"}]}
        config = {"hooks": {"PostToolUse": [stale]}}
        sync.register(config, "claude", without=["bash-guard"])
        self.assertCountEqual(registered(config), [e for e in sync.HOOKS["claude"] if e[2] != "bash-guard"])

    def test_grok_registers_a_grouped_write_hook(self):
        sync.register({}, "grok")
        config = {}
        sync.register(config, "grok")
        sync.register(config, "grok")
        self.assertEqual(registered(config), sync.HOOKS["grok"])

    def test_strip_ours_removes_flat_cursor_handlers(self):
        ours = {"command": "bash /hooks/run writing-lint", "matcher": "Write"}
        other = {"command": "other-hook", "timeout": 10}
        config = {"version": 1, "hooks": {"postToolUse": [other, ours], "afterAgentResponse": [other]}}
        sync.strip_ours(config)
        self.assertEqual(config["hooks"]["postToolUse"], [other])
        self.assertEqual(config["hooks"]["afterAgentResponse"], [other])
        self.assertEqual(config["version"], 1)

    def test_claude_command_starts_from_home(self):
        # settings.json is often shared between machines whose home directories differ.
        with mock.patch.dict(os.environ, HOME=str(ROOT.parent)):
            self.assertEqual(sync.command("claude", "x"), f"bash ~/{ROOT.name}/hooks/run x")


class WorktreeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.source = self.base / "source"
        self.repo = self.base / "repo"
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.invalid",
                        GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.invalid")
        self.run_git(self.base, "init", "--template=", "-b", "main", str(self.source))
        self.run_git(self.source, "commit", "--allow-empty", "-m", "initial")
        self.run_git(self.base, "clone", "--template=", str(self.source), str(self.repo))
        self.run_git(self.repo, "config", "alias.wtab", f"!{ROOT / 'bin' / 'git-wt-add'}")
        self.run_git(self.repo, "config", "branch.autoSetupMerge", "always")

    def run_git(self, cwd, *args, check=True):
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, text=True,
                              capture_output=True, check=check)

    def assert_no_upstream(self, branch):
        result = self.run_git(self.repo, "rev-parse", "--verify", f"{branch}@{{upstream}}", check=False)
        self.assertNotEqual(result.returncode, 0)

    def test_remote_base_uses_fetched_tip(self):
        self.run_git(self.source, "commit", "--allow-empty", "-m", "new remote commit")
        expected = self.run_git(self.source, "rev-parse", "HEAD").stdout
        self.run_git(self.repo, "wtab", "feature", "origin/main")
        self.assertEqual(self.run_git(self.repo, "rev-parse", "feature").stdout, expected)
        self.assert_no_upstream("feature")

    def test_local_base_preserves_stack_and_fetches(self):
        self.run_git(self.repo, "commit", "--allow-empty", "-m", "local work")
        expected = self.run_git(self.repo, "rev-parse", "HEAD").stdout
        self.run_git(self.source, "commit", "--allow-empty", "-m", "new remote commit")
        remote_tip = self.run_git(self.source, "rev-parse", "HEAD").stdout
        self.run_git(self.repo, "wtab", "stack")
        self.assertEqual(self.run_git(self.repo, "rev-parse", "stack").stdout, expected)
        self.assertEqual(self.run_git(self.repo, "rev-parse", "origin/main").stdout, remote_tip)
        self.assert_no_upstream("stack")

    def test_fetch_failure_does_not_create_branch(self):
        self.run_git(self.repo, "remote", "set-url", "origin", str(self.base / "missing"))
        self.assertNotEqual(self.run_git(self.repo, "wtab", "feature", check=False).returncode, 0)
        self.assertNotEqual(self.run_git(self.repo, "rev-parse", "--verify", "refs/heads/feature", check=False).returncode, 0)

    def test_local_only_repository(self):
        self.run_git(self.repo, "remote", "remove", "origin")
        self.run_git(self.repo, "wtab", "local")
        self.assert_no_upstream("local")


if __name__ == "__main__":
    unittest.main()
