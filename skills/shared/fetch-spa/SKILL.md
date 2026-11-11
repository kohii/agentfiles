---
name: fetch-spa
description: 組み込みのWebFetchでは取得できないSPA（JSレンダリングが必要なページ）をfetchする。WebFetchで内容が空・スケルトンHTMLしか返らないときに使う。
---

# fetch-spa

組み込み WebFetch は静的 HTML のみ対応。JS レンダリングが必要な SPA は、この skill の `scripts/cf-mkd` を使う（Cloudflare の Browser Rendering で描画する）。

## 使い方

```bash
scripts/cf-mkd https://example.com
```

Markdown 形式で stdout に出力される。
