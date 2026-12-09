# kizku.com → office-share.jp/blogs/idea 記事移行

kizku.com（WordPress）の記事を、office-share.jp（Shopify）のブログ「オンラインショップのアイデア集」へ移します。
記事はすべて **非公開（下書き）** で登録されます。内容を確認してから管理画面で公開してください。

## ファイル
| ファイル | 内容 |
|---|---|
| `mapping.py` | 旧記事126本の区分（そのまま移す／書き直す／まとめる／判断待ち）と移行先 |
| `migrate.py` | 移行スクリプト |
| `.github/workflows/migrate.yml` | GitHub Actions から手動実行する設定 |

## 準備（初回のみ）

### 1. Shopifyでアプリを作る（Dev Dashboard）
1. ブラウザで https://dev.shopify.com/dashboard を開く（office-share.jp のストアと同じ組織のアカウントでログイン）
2. 左メニュー「Apps」→ 右上「Create app」→「Start from Dev Dashboard」→ アプリ名（例：`idea-blog`）を入れて「Create」
3. 「Versions」画面で次のとおり入力して「Release」
   - App URL：`https://shopify.dev/apps/default-app-home`
   - Allowed redirection URL(s)：空欄
   - Scopes：`read_content, write_content, read_files, write_files`
4. アプリ画面の「Installs」カード →「Install app」→ office-share.jp のストアを選んで「Install」
5. アプリの「Settings」→「Credentials」に表示される **Client ID** と **Client secret** を控える

### 2. GitHub Secrets を登録
リポジトリの「Settings」→「Secrets and variables」→「Actions」→「New repository secret」で4つ登録します。

| 名前 | 値 |
|---|---|
| `SHOPIFY_STORE` | `xxxx.myshopify.com`（Shopify管理画面の「設定」→「ドメイン」で確認できる myshopify.com のドメイン） |
| `SHOPIFY_CLIENT_ID` | 手順1-5の Client ID |
| `SHOPIFY_CLIENT_SECRET` | 手順1-5の Client secret |
| `ANTHROPIC_API_KEY` | Claude APIキー（まとめ記事の作成に使用。他の自動投稿と同じキーで可） |

## 実行（GitHub の「Actions」タブ →「kizku → Shopify 記事移行」→「Run workflow」）

| 順番 | mode | dry_run | 内容 |
|---|---|---|---|
| 1 | standalone | ✅ | テスト。変換後のHTMLが「Artifacts」に保存される（Shopifyには登録しない） |
| 2 | standalone | ☐ | そのまま移す記事（23本）を下書き登録。画像もShopifyの「ファイル」に取り込む |
| 3 | groups | ✅ | まとめ記事（11本）をClaudeで作成し、内容をArtifactsで確認 |
| 4 | groups | ☐ | まとめ記事を下書き登録 |
| 5 | redirects | — | kizku.com 用の `.htaccess` とURL対応表を Artifacts に出力 |

- `only` 欄にスラッグを入れると、その記事だけ実行できます（例：`amazon-url,leaflets`）
- 同じ記事が登録済みならスキップするので、途中で止まっても再実行して大丈夫です
- 書き直し対象の記事には `要リライト` タグ、まとめ記事には `まとめ` タグが付きます

## 公開後の作業
1. Shopify管理画面で全記事を確認して公開
2. `.htaccess` を kizku.com に反映（ロリポップのFTPで、既存の `.htaccess` の `# BEGIN WordPress` より上に貼り付け）
3. Search Console で office-share.jp にサイトマップを送信、kizku.com は「アドレス変更」ツールは使わない（ドメイン全体の移転ではないため）
4. クリップ九州（clip-magazine.com）からの kizku.com へのリンクを office-share.jp/blogs/idea に張り替え

## 毎日の自動投稿（post.py）

`.github/workflows/daily_post.yml` が毎日 8:37（日本時間）に実行され、「オンラインショップのアイデア集」に記事を1本投稿します。

- 観点は「商品 → 集客 → 導線 → リピート」の日替わり。テーマ候補とプロンプトは `prompts.py`
- 本文のHTMLは見出し・段落・リスト・表・引用だけ（装飾はテーマのCSS `assets/idea-article.css` で当たる）
- タグは `mapping.py` の `THEME_TAGS` から1〜3個＋全記事共通の `kizku`
- 抜粋（一覧用）・メタディスクリプション・半角英数のURLハンドルを登録
- アイキャッチは Shopify の素材集（https://www.shopify.com/stock-photos ）から記事に合う写真を選び、Shopifyの「ファイル」に取り込んで設定（使用済みの写真は避ける）
- 公開／下書き：リポジトリの Settings → Secrets and variables → Actions → Variables に `POST_STATUS` を作り `draft` にすると下書きで登録（未設定なら公開）
- 手動実行：Actions → 「アイデア集 自動投稿」→ Run workflow（dry_run にチェックで登録せず内容だけ確認。結果は Artifacts の daily-post）
