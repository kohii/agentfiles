# AGENTS.md

この repo で作業するエージェント向け。構成と入れ方は [README.md](README.md)。

## 変更するとき

- skill・常時指示・hook を作る・直す前に [PRINCIPLES.md](PRINCIPLES.md) を読む
- 常時指示は `instructions/source.md` を直し、`bin/agent-instructions render` で生成物を作り直す。生成物は直接編集しない
- skill を足したり消したりしたら `bin/agent-skills sync` を実行する（Sandbox 外。各ハーネスの skill ディレクトリに書き込むため）
- 勤務先や仕事の内容が分かる情報（社名・社内の repo 名・業務の具体例）を書かない。例は個人開発のものか、架空のものにする

## 検査

```bash
bin/agent-instructions check
python3 -m unittest discover -s tests -p 'test_*.py'
bash tests/test-gh-ci-result.sh
"${XDG_DATA_HOME:-$HOME/.local/share}/agentfiles/hooks-venv/bin/python" -m unittest discover -s hooks -p test_hooks.py
shellcheck install.sh bin/agent-skills
```
