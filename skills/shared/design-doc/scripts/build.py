#!/usr/bin/env python3
"""design doc の元 HTML から公開用の HTML を作る。

Usage: build.py <src.html> <out.html> [--diff <diff file> --base-url <url>]...
  href="pr:<repo 相対パス>[::<行に含まれる文字列>]"
      差分の該当行（変更後の側）への GitHub のリンクにする。`::` 以降がなければファイル単位
      --diff と --base-url を繰り返して複数の PR を渡したときは、`pr<PR 番号>:` で指す（例: `pr794:`）
  src="embed:<パス>"
      data URI にする。相対パスは元 HTML のディレクトリから解決する
  --diff      `gh pr diff <N>` や `git diff` の出力
  --base-url  https://github.com/<owner>/<repo>/pull/<N>/files または .../commit/<sha>
解決できない参照があれば、すべて列挙して終了コード 1 で終わる（出力は書かない）。
"""
import argparse
import base64
import hashlib
import html
import mimetypes
import re
import sys
from pathlib import Path


def new_side_lines(diff_text):
    """{path: [(変更後の行番号, 行の内容), ...]}。差分の hunk にある追加行と文脈行だけ。"""
    files, path, line = {}, None, 0
    for raw in diff_text.splitlines():
        if raw.startswith("diff --git "):
            path = raw.split(" b/", 1)[1]
            files[path] = []
        elif raw.startswith("@@"):
            line = int(re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", raw).group(1))
        elif path and raw[:1] in ("+", " ") and not raw.startswith("+++"):
            files[path].append((line, raw[1:]))
            line += 1
    return files


def diff_url(files, base_url, spec):
    """spec（`path` か `path::text`）を差分の URL にする。解決できなければ ValueError。"""
    path, _, needle = spec.partition("::")
    if path not in files:
        raise ValueError("差分にないファイル")
    anchor = "diff-" + hashlib.sha256(path.encode()).hexdigest()
    if needle:
        hits = [number for number, text in files[path] if needle in text]
        if not hits:
            raise ValueError("差分の行に見つからない")
        anchor += f"R{hits[0]}"
    return f"{base_url.rstrip('/')}#{anchor}"


def build(source, src_dir, prs):
    """prs は [(new_side_lines の結果, base URL), ...]。(公開用の HTML, 解決できなかった参照のリスト) を返す。"""
    errors = []

    def pr_for(number):
        if not number:
            return prs[0] if len(prs) == 1 else "PR が 1 つでないので pr<PR 番号>: で指す"
        hits = [pr for pr in prs if re.search(rf"/pull/{number}(/|$)", pr[1])]
        return hits[0] if hits else "その番号の PR の --base-url がない"

    def link(match):
        number, spec = match.group(1), html.unescape(match.group(2))
        pr = pr_for(number)
        if isinstance(pr, str):
            errors.append(f"pr{number}:{spec}: {pr}")
            return match.group(0)
        try:
            url = diff_url(*pr, spec)
        except ValueError as e:
            errors.append(f"pr{number}:{spec}: {e}")
            return match.group(0)
        return f'href="{html.escape(url)}" target="_blank" rel="noopener"'

    def embed(match):
        path = src_dir / html.unescape(match.group(1))
        if not path.is_file():
            errors.append(f"embed:{match.group(1)}: ファイルがない")
            return match.group(0)
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        return f'src="data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"'

    out = re.sub(r'href="pr(\d*):([^"]+)"', link, source)
    out = re.sub(r'src="embed:([^"]+)"', embed, out)
    return out, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("src")
    parser.add_argument("out")
    parser.add_argument("--diff", action="append", default=[])
    parser.add_argument("--base-url", action="append", default=[])
    args = parser.parse_args()
    if len(args.diff) != len(args.base_url):
        parser.error("--diff と --base-url は同じ数だけ渡す")

    src = Path(args.src)
    prs = [(new_side_lines(Path(d).read_text()), url) for d, url in zip(args.diff, args.base_url)]
    out, errors = build(src.read_text(), src.parent, prs)
    if errors:
        print("解決できない参照:\n" + "\n".join(f"  {e}" for e in errors), file=sys.stderr)
        sys.exit(1)
    Path(args.out).write_text(out)


if __name__ == "__main__":
    main()
