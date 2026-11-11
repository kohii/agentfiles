---
name: screen-recorder
description: ブラウザ操作を録画し、停止フレーム/無音区間を圧縮する。
---

# screen-recorder

1. 操作内容を計画
2. `playwright-cli` スキルで録画
3. `deadframe <input>` で停止フレーム/無音区間を圧縮

## deadframe の主な使い方

```bash
deadframe sample.webm -threshold 1                  # 1秒以上のフリーズ/無音を1秒に圧縮
deadframe input.mp4 -threshold 2 -keep 0.5 -o out.mp4
deadframe input.mp4 -print                           # 検出区間だけ表示
```

主なフラグ:

- `-threshold` 死区間とみなす秒数
- `-keep` 残す秒数（前後分割）
- `-silence` / `-silence-db` / `-silence-duration` 無音検出
- `-freeze-threshold` フリーズ感度（低いほど敏感）
- `-scene` / `-scene-threshold` / `-scene-pad` シーン変化保護
- `-o` 出力先 / `-y` 上書き / `-c:v` `-c:a` codec

全オプションは `deadframe --help`。
