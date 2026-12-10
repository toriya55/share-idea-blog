"""kizku.com の記事を office-share.jp/blogs/idea（Shopify）へ移行する

使い方（GitHub Actions から実行）
  python migrate.py standalone [--only slug1,slug2] [--dry-run]
      MIGRATE / REWRITE の記事をそのまま移す
  python migrate.py groups [--only handle1] [--dry-run]
      まとめ記事を Claude API で作成して登録する
  python migrate.py redirects
      kizku.com 用の .htaccess（リダイレクト設定）を出力する

記事はすべて「非公開（下書き）」で登録する。公開は管理画面で内容を確認してから行う。
同じハンドルの記事がすでにある場合はスキップする（何度実行しても重複しない）。
"""
import argparse
import json
import os
import re
import sys
import time
from urllib.parse import quote, unquote, urljoin, urlparse, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup

import mapping as M

API_VERSION = os.environ.get("SHOPIFY_API_VERSION", "2026-10")
# 例: xxxx.myshopify.com（https:// や末尾の / が付いていても可）
STORE = re.sub(r"^https?://|/+$", "", os.environ.get("SHOPIFY_STORE", "").strip())
CLIENT_ID = os.environ.get("SHOPIFY_CLIENT_ID", "")
CLIENT_SECRET = os.environ.get("SHOPIFY_CLIENT_SECRET", "")
BLOG_HANDLE = os.environ.get("SHOPIFY_BLOG_HANDLE", "idea")
AUTHOR = os.environ.get("ARTICLE_AUTHOR", "シェア株式会社")
ANTHROPIC_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")

UA = {"User-Agent": "Mozilla/5.0 (kizku-migration; +https://office-share.jp/)"}
KIZKU_WAIT = 2.0  # ロリポップの429対策：kizku.comへのアクセス間隔（秒）

LOG = []


def log(msg):
    print(msg, flush=True)


# ---------------------------------------------------------------- Shopify
class Shopify:
    def __init__(self):
        if not (STORE and CLIENT_ID and CLIENT_SECRET):
            sys.exit("SHOPIFY_STORE / SHOPIFY_CLIENT_ID / SHOPIFY_CLIENT_SECRET が未設定です")
        url = f"https://{STORE}/admin/oauth/access_token"
        payload = {"client_id": CLIENT_ID.strip(), "client_secret": CLIENT_SECRET.strip(),
                   "grant_type": "client_credentials"}
        log(f"接続先: {url} / client_id: {payload['client_id'][:6]}…（{len(payload['client_id'])}文字）"
            f" / secret: {len(payload['client_secret'])}文字")
        r = requests.post(url, data=payload, timeout=30)
        if r.status_code != 200:
            r2 = requests.post(url, json=payload, timeout=30)  # JSON形式でも試す
            if r2.status_code == 200:
                r = r2
        if r.status_code != 200:
            text = BeautifulSoup(r.text, "html.parser").get_text(" ", strip=True)
            sys.exit(f"アクセストークンの取得に失敗しました: {r.status_code} {text[:600]}")
        self.token = r.json()["access_token"]
        self.url = f"https://{STORE}/admin/api/{API_VERSION}/graphql.json"
        self.blog_id = self._blog_id()

    def gql(self, query, variables=None):
        for attempt in range(5):
            r = requests.post(self.url, json={"query": query, "variables": variables or {}},
                              headers={"X-Shopify-Access-Token": self.token}, timeout=60)
            if r.status_code == 429:
                time.sleep(2 + attempt * 2)
                continue
            r.raise_for_status()
            data = r.json()
            if data.get("errors"):
                if any("THROTTLED" in json.dumps(e) for e in data["errors"]):
                    time.sleep(2 + attempt * 2)
                    continue
                raise RuntimeError(json.dumps(data["errors"], ensure_ascii=False))
            return data["data"]
        raise RuntimeError("Shopify API: リトライ上限")

    def _blog_id(self):
        d = self.gql('query($q:String!){ blogs(first:5, query:$q){ nodes{ id handle title } } }',
                     {"q": f"handle:{BLOG_HANDLE}"})
        for b in d["blogs"]["nodes"]:
            if b["handle"] == BLOG_HANDLE:
                log(f"ブログ: {b['title']} ({b['id']})")
                return b["id"]
        sys.exit(f"ブログ handle={BLOG_HANDLE} が見つかりません")

    def article_exists(self, handle):
        """同じハンドルの記事があれば、その記事IDを返す（なければ None）"""
        d = self.gql('query($q:String!){ articles(first:5, query:$q){ nodes{ id handle blog{ id } } } }',
                     {"q": f"handle:{handle}"})
        for a in d["articles"]["nodes"]:
            if a["handle"] == handle and a["blog"]["id"] == self.blog_id:
                return a["id"]
        return None

    def blog_articles(self):
        """ブログ内の全記事（id, handle, title, body）"""
        out, cursor = [], None
        while True:
            d = self.gql(
                """query($id:ID!, $after:String){ blog(id:$id){ articles(first:50, after:$after){
                     nodes{ id handle title body tags } pageInfo{ hasNextPage endCursor } } } }""",
                {"id": self.blog_id, "after": cursor})
            page = d["blog"]["articles"]
            out += page["nodes"]
            if not page["pageInfo"]["hasNextPage"]:
                return out
            cursor = page["pageInfo"]["endCursor"]

    def update_body(self, article_id, body):
        d = self.gql(
            """mutation($id:ID!, $article:ArticleUpdateInput!){ articleUpdate(id:$id, article:$article){
                 article{ id } userErrors{ code field message } } }""",
            {"id": article_id, "article": {"body": body}})
        errs = d["articleUpdate"]["userErrors"]
        if errs:
            raise RuntimeError(json.dumps(errs, ensure_ascii=False))

    def update_tags(self, article_id, tags):
        d = self.gql(
            """mutation($id:ID!, $article:ArticleUpdateInput!){ articleUpdate(id:$id, article:$article){
                 article{ id tags } userErrors{ code field message } } }""",
            {"id": article_id, "article": {"tags": tags}})
        errs = d["articleUpdate"]["userErrors"]
        if errs:
            raise RuntimeError(json.dumps(errs, ensure_ascii=False))

    def update_article(self, article_id, title, body, summary="", image_url=None):
        """登録済みの記事の本文・画像を差し替える（公開状態は変えない）"""
        art = {"title": title, "body": body, "summary": summary}
        if image_url:
            art["image"] = {"url": image_url, "altText": title}
        d = self.gql(
            """mutation($id:ID!, $article:ArticleUpdateInput!){ articleUpdate(id:$id, article:$article){
                 article{ id handle } userErrors{ code field message } } }""",
            {"id": article_id, "article": art})
        errs = d["articleUpdate"]["userErrors"]
        if errs:
            raise RuntimeError(json.dumps(errs, ensure_ascii=False))
        return d["articleUpdate"]["article"]

    def upload_image(self, src, alt=""):
        """外部URLの画像をShopifyの「ファイル」に取り込み、CDNのURLを返す"""
        # 日本語などを含むファイル名はURLエンコードしないと取り込めない
        p = urlsplit(src)
        src = urlunsplit((p.scheme, p.netloc, quote(unquote(p.path), safe="/"), p.query, ""))
        d = self.gql(
            """mutation($files:[FileCreateInput!]!){ fileCreate(files:$files){
                 files{ id fileStatus } userErrors{ field message } } }""",
            {"files": [{"originalSource": src, "contentType": "IMAGE", "alt": alt[:500]}]})
        errs = d["fileCreate"]["userErrors"]
        if errs:
            log(f"   画像取り込み失敗 {src}: {errs}")
            return None
        fid = d["fileCreate"]["files"][0]["id"]
        for _ in range(30):
            time.sleep(2)
            n = self.gql('query($id:ID!){ node(id:$id){ ... on MediaImage{ fileStatus image{ url } } } }',
                         {"id": fid})["node"]
            if n and n["fileStatus"] == "READY" and n.get("image"):
                return n["image"]["url"]
            if n and n["fileStatus"] == "FAILED":
                log(f"   画像処理失敗 {src}")
                return None
        log(f"   画像処理タイムアウト {src}")
        return None

    def create_article(self, handle, title, body, summary="", description="", image_url=None,
                       tags=None, published=False):
        art = {
            "blogId": self.blog_id,
            "title": title,
            "handle": handle,
            "body": body,
            "summary": summary,
            "author": {"name": AUTHOR},
            "isPublished": published,
            "tags": tags or [],
        }
        if description:
            art["metafields"] = [{"namespace": "global", "key": "description_tag",
                                  "type": "single_line_text_field", "value": description[:320]}]
        if image_url:
            art["image"] = {"url": image_url, "altText": title}
        d = self.gql(
            """mutation($article:ArticleCreateInput!){ articleCreate(article:$article){
                 article{ id handle } userErrors{ code field message } } }""",
            {"article": art})
        errs = d["articleCreate"]["userErrors"]
        if errs:
            raise RuntimeError(json.dumps(errs, ensure_ascii=False))
        return d["articleCreate"]["article"]


# ---------------------------------------------------------------- kizku 取得・整形
def fetch_kizku(slug):
    url = f"{M.KIZKU}/idea/{slug}/"
    time.sleep(KIZKU_WAIT)
    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    title = (soup.select_one("h1") or soup.title).get_text(strip=True)
    title = re.sub(r"\s*\|\s*Kizku\s*$", "", title)
    desc = soup.select_one('meta[name="description"]')
    og = soup.select_one('meta[property="og:image"]')
    body = soup.select_one(".post_content")
    if body is None:
        raise RuntimeError(f"{slug}: 本文（.post_content）が見つかりません")
    description = desc["content"].strip() if desc and desc.get("content") else ""
    if not description or "サンプルテキスト" in description:
        # テーマの初期値のままの記事が多いため、本文の冒頭から作る
        text = re.sub(r"\s+", "", body.get_text(" "))
        description = text[:110] + ("…" if len(text) > 110 else "")
    return {
        "url": url,
        "title": title,
        "description": description,
        "og_image": og["content"] if og and og.get("content") else None,
        "body": body,
    }


def remap_link(href):
    """kizku.com 内のリンクを移行先URLに置き換える"""
    if not href:
        return href
    p = urlparse(urljoin(M.KIZKU + "/", href))
    if p.netloc not in ("kizku.com", "www.kizku.com"):
        return href
    m = re.match(r"^/idea/([^/]+)/?$", p.path)
    if m:
        t = M.slug_target(m.group(1))
        return t or urljoin(M.KIZKU, p.path)  # HOLDはkizkuのまま
    if p.path.startswith("/wp-content/"):
        return urljoin(M.KIZKU, p.path)
    return M.NEW_BLOG


def clean_body(body, shop: "Shopify | None", dry_run=False, img_cache=None):
    """WordPress(TCD)の本文HTMLをShopifyブログ向けに整える"""
    img_cache = img_cache if img_cache is not None else {}
    for t in body.select("script, style, noscript, iframe[src*='googletagmanager']"):
        t.decompose()
    # 見出し：記事タイトルがh1のため、h2が無い記事は h3→h2, h4→h3 に繰り上げる
    if not body.find("h2"):
        h3s, h4s = body.find_all("h3"), body.find_all("h4")
        for t in h3s:
            t.name = "h2"
        for t in h4s:
            t.name = "h3"
    # マーカー → 強調
    for t in body.select("span.marker, span[class*=marker]"):
        t.name = "strong"
        t.attrs = {}
    # 画像
    for img in body.find_all("img"):
        src = img.get("data-src") or img.get("src")
        if not src:
            img.decompose()
            continue
        src = urljoin(M.KIZKU + "/", src)
        alt = img.get("alt", "")
        if src not in img_cache:
            img_cache[src] = src if (dry_run or shop is None) else (shop.upload_image(src, alt) or src)
        new = {"src": img_cache[src], "alt": alt, "loading": "lazy"}
        if img.get("width"):
            new["width"] = img["width"]
        if img.get("height"):
            new["height"] = img["height"]
        img.attrs = new
    # リンク
    for a in body.find_all("a"):
        href = remap_link(a.get("href"))
        keep = {"href": href} if href else {}
        if a.get("target") == "_blank":
            keep.update({"target": "_blank", "rel": "noopener"})
        a.attrs = keep
    # class / style / id(WordPress由来) を除去
    for t in body.find_all(True):
        if t.name in ("img", "a"):
            continue
        for k in list(t.attrs):
            if k in ("class", "style", "id") or k.startswith("data-"):
                del t.attrs[k]
    # 空の段落を除去
    for p in body.find_all("p"):
        if not p.get_text(strip=True) and not p.find("img"):
            p.decompose()
    tidy_headings(body)
    html = body.decode_contents()
    html = re.sub(r"\n{3,}", "\n\n", html).strip()
    return html


# 絵文字（記号類・国旗・肌色・異体字セレクタ・ZWJ）。漢字やかなは含まない
EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\U0001FC00-\U0001FFFF☀-➿⬀-⯿"
    "←-⇿⌀-⏿■-◿⤀-⥿️︎‍⃣]"
)
H2_NUM_RE = re.compile(r"^\s*(?:\d{1,2}|[０-９]{1,2})\s*[.．、:：)）]\s*")


def tidy_headings(body):
    """見出しの絵文字・h2の手書き番号・手書きの目次を取り除く（変更があれば True）"""
    changed = False
    for h in body.find_all(["h2", "h3", "h4"]):
        for s in list(h.find_all(string=True)):
            new = EMOJI_RE.sub("", s)
            if h.name == "h2" and s is h.find(string=True):
                new = H2_NUM_RE.sub("", new)  # CSSで「01」を付けるので「1.」は二重になる
            if new != s:
                s.replace_with(new.lstrip() if s is h.find(string=True) else new)
                changed = True
        # 手書きの目次（見出し「目次」とその直後のリスト）はテーマの自動目次と重複する
        if h.get_text(strip=True) == "目次":
            nxt = h.find_next_sibling()
            if nxt is not None and nxt.name in ("ul", "ol"):
                nxt.decompose()
            h.decompose()
            changed = True
    return changed


# ---------------------------------------------------------------- 実行モード
def run_standalone(args):
    slugs = M.MIGRATE + M.REWRITE
    if args.only:
        slugs = [s for s in slugs if s in args.only]
    shop = None if args.dry_run else Shopify()
    os.makedirs("out", exist_ok=True)
    for slug in slugs:
        log(f"■ {slug}")
        try:
            existing = shop.article_exists(slug) if shop else None
            if existing and not args.force:
                log("   既に登録済み → スキップ")
                LOG.append({"slug": slug, "status": "skip"})
                continue
            k = fetch_kizku(slug)
            body = clean_body(k["body"], shop, args.dry_run)
            img = None
            if k["og_image"] and "noimage" not in k["og_image"]:
                img = k["og_image"] if args.dry_run else shop.upload_image(k["og_image"], k["title"])
            tags = ["要リライト"] if slug in M.REWRITE else []
            if args.dry_run:
                with open(f"out/{slug}.html", "w", encoding="utf-8") as f:
                    f.write(f"<h1>{k['title']}</h1>\n{body}")
                log(f"   [dry-run] {k['title']} / 本文{len(body)}字 → out/{slug}.html")
                LOG.append({"slug": slug, "status": "dry-run", "title": k["title"]})
                continue
            if existing:
                art = shop.update_article(existing, k["title"], body, summary=k["description"],
                                          image_url=img)
                log(f"   差し替えOK {art['id']}")
                LOG.append({"slug": slug, "status": "updated", "title": k["title"], "id": art["id"]})
                continue
            art = shop.create_article(slug, k["title"], body, summary=k["description"],
                                      description=k["description"], image_url=img, tags=tags)
            log(f"   登録OK（非公開） {art['id']}")
            LOG.append({"slug": slug, "status": "created", "title": k["title"], "id": art["id"]})
        except Exception as e:  # 1本失敗しても続ける
            log(f"   エラー: {e}")
            LOG.append({"slug": slug, "status": "error", "error": str(e)})


GROUP_PROMPT = """あなたはEC支援会社「シェア株式会社」の編集者です。
以下は当社の旧サイトに掲載していた、ネットショップ運営の短いアイデア記事（{n}本）です。
これらを1本のまとめ記事「{title}」に再構成してください。

# 条件
- 対象読者：中小規模のネットショップ運営者、これからECを始める事業者
- 冒頭に、この記事で何が分かるかを2〜3文で書いた導入段落（<p>）を置く
- 見出しに絵文字や記号（★◆など）は使わない。h2の先頭に「1.」などの番号も付けない（デザイン側で番号を付けるため）
- 各アイデアは <h2 id="旧スラッグ"> で1セクションにする（id は下記の slug をそのまま使う。リダイレクト先のアンカーになるため必須）
- セクションの順番は、読者が実践しやすい流れに並べ替えてよい
- 元記事の内容・具体例は残す。古い情報（年号・サービス名・料金など）は断定を避け、一般的な表現に直す
- 各セクションは 150〜400字程度。必要に応じて <h3>, <ul>, <ol>, <strong> を使う
- 画像は元記事の画像URLのうち、内容に合うものだけ <img src="..." alt="..."> で使ってよい（新しいURLは作らない）
- 最後に「まとめ」の <h2>（id なし）を置き、シェア株式会社へのEC運営の相談を自然に促す1〜2文を入れる（リンク: https://office-share.jp/pages/contact）
- 出力は次のJSONのみ（前後に説明文やコードブロック記号を付けない）
{{"title": "記事タイトル（32字前後、検索されやすい表現）", "summary": "一覧用の抜粋（80〜120字）", "meta_description": "検索結果用の説明文（100〜120字）", "body_html": "本文HTML"}}

# 元記事
{sources}
"""


def call_claude(prompt):
    if not ANTHROPIC_KEY:
        sys.exit("ANTHROPIC_API_KEY が未設定です")
    for attempt in range(3):
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": ANTHROPIC_KEY, "anthropic-version": "2023-06-01",
                     "content-type": "application/json"},
            json={"model": CLAUDE_MODEL, "max_tokens": 16000,
                  "messages": [{"role": "user", "content": prompt}]},
            timeout=300)
        if r.status_code in (429, 500, 529):
            time.sleep(10 * (attempt + 1))
            continue
        r.raise_for_status()
        text = "".join(b.get("text", "") for b in r.json()["content"])
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
        return json.loads(text)
    raise RuntimeError("Claude API: リトライ上限")


def run_groups(args):
    handles = list(M.GROUPS)
    if args.only:
        handles = [h for h in handles if h in args.only]
    shop = None if args.dry_run else Shopify()
    os.makedirs("out", exist_ok=True)
    for handle in handles:
        g = M.GROUPS[handle]
        log(f"■ {handle}（{len(g['slugs'])}本を統合）")
        try:
            if shop and shop.article_exists(handle):
                log("   既に登録済み → スキップ")
                LOG.append({"slug": handle, "status": "skip"})
                continue
            cache, parts, used = {}, [], []
            for slug in g["slugs"]:
                try:
                    k = fetch_kizku(slug)
                except Exception as e:  # 会員限定などで本文が取れない記事は除いて統合する
                    log(f"   除外: {e}")
                    continue
                body = clean_body(k["body"], shop, args.dry_run, cache)
                parts.append(f"## slug: {slug}\n### 元タイトル: {k['title']}\n{body}\n")
                used.append(slug)
            data = call_claude(GROUP_PROMPT.format(n=len(used), title=g["title"],
                                                   sources="\n".join(parts)))
            missing = [s for s in used if f'id="{s}"' not in data["body_html"]]
            if missing:
                log(f"   注意: アンカーが無いセクション {missing}")
            if args.dry_run:
                with open(f"out/{handle}.html", "w", encoding="utf-8") as f:
                    f.write(f"<h1>{data['title']}</h1>\n{data['body_html']}")
                log(f"   [dry-run] {data['title']} → out/{handle}.html")
                LOG.append({"slug": handle, "status": "dry-run", "title": data["title"],
                            "missing_anchor": missing})
                continue
            soup = BeautifulSoup(data["body_html"], "html.parser")
            tidy_headings(soup)
            first_img = soup.find("img", src=True)
            art = shop.create_article(handle, data["title"], str(soup),
                                      summary=data.get("summary", ""),
                                      description=data.get("meta_description", ""),
                                      image_url=first_img["src"] if first_img else None,
                                      tags=["まとめ"], published=True)
            log(f"   登録OK（公開） {art['id']}")
            LOG.append({"slug": handle, "status": "created", "title": data["title"],
                        "id": art["id"], "missing_anchor": missing})
        except Exception as e:
            log(f"   エラー: {e}")
            LOG.append({"slug": handle, "status": "error", "error": str(e)})


def run_cleanup(args):
    """登録済みの記事の見出しを整える（絵文字・h2の手書き番号・手書きの目次を削除）"""
    shop = Shopify()  # 読み取りは dry-run でも行う
    for a in shop.blog_articles():
        if args.only and a["handle"] not in args.only:
            continue
        soup = BeautifulSoup(a["body"] or "", "html.parser")
        before = [h.get_text(" ", strip=True) for h in soup.find_all(["h2", "h3", "h4"])]
        if not tidy_headings(soup):
            continue
        after = [h.get_text(" ", strip=True) for h in soup.find_all(["h2", "h3", "h4"])]
        log(f"■ {a['handle']}（{a['title']}）")
        for b in before:
            if b not in after:
                log(f"   - {b}")
        try:
            if args.dry_run:
                LOG.append({"slug": a["handle"], "status": "dry-run"})
                continue
            shop.update_body(a["id"], str(soup))
            log("   更新OK")
            LOG.append({"slug": a["handle"], "status": "updated"})
        except Exception as e:
            log(f"   エラー: {e}")
            LOG.append({"slug": a["handle"], "status": "error", "error": str(e)})
    if not LOG:
        log("見出しを整える必要のある記事はありませんでした")


def run_tags(args):
    """mapping.TAGS のテーマ別タグと、全記事共通の「kizku」タグを付ける（「まとめ」「要リライト」など既存のタグは残す）"""
    shop = Shopify()
    theme_tags = {t for ts in M.TAGS.values() for t in ts}
    seen = set()
    for a in shop.blog_articles():
        h = a["handle"]
        if args.only and h not in args.only:
            continue
        seen.add(h)
        keep = [t for t in (a.get("tags") or []) if t not in theme_tags]
        if h in M.TAGS:
            new = keep + M.TAGS[h]
        else:
            new = list(a.get("tags") or [])  # 自動投稿の記事などは、テーマのタグを変えない
        if M.COMMON_TAG not in new:
            new.append(M.COMMON_TAG)
        if sorted(new) == sorted(a.get("tags") or []):
            continue
        log(f"■ {h}: {a.get('tags')} → {new}")
        try:
            if not args.dry_run:
                shop.update_tags(a["id"], new)
            LOG.append({"slug": h, "status": "dry-run" if args.dry_run else "updated", "tags": new})
        except Exception as e:
            log(f"   エラー: {e}")
            LOG.append({"slug": h, "status": "error", "error": str(e)})
    for h in M.TAGS:
        if h not in seen and not args.only:
            log(f"注意: {h} はブログに見つかりませんでした")


def run_redirects(_args):
    os.makedirs("out", exist_ok=True)
    lines = [
        "# ---- kizku.com → office-share.jp/blogs/idea 301リダイレクト（ここから） ----",
        "# 「# BEGIN WordPress」より上に貼り付けてください",
        "<IfModule mod_rewrite.c>",
        "RewriteEngine On",
        "",
        "# 記事（旧URL → 新URL）",
    ]
    for slug in sorted(set(M.all_slugs())):
        t = M.slug_target(slug)
        if t is None:
            continue
        flags = "[R=301,L,NE]" if "#" in t else "[R=301,L]"
        lines.append(f"RewriteRule ^idea/{re.escape(slug)}/?$ {t} {flags}")
    lines += ["", "# 記事以外"]
    for pattern, t in M.OTHER_REDIRECTS:
        lines.append(f"RewriteRule {pattern.replace('^/', '^')} {t} [R=301,L]")
    lines += [
        "",
        "# 上記以外はブログのトップへ（WordPress管理画面・SiteGuardのログインURL・画像は除く）",
        "RewriteCond %{REQUEST_URI} !^/(wp-admin|wp-login\\.php|login_[0-9]+|wp-content|wp-includes|wp-json|wp-cron\\.php)",
    ]
    # テーマ（TCD）の会員ログイン画面 /?memberpage=… は管理画面へのログインに使うため転送しない
    lines.append("RewriteCond %{QUERY_STRING} !(^|&)memberpage=")
    if M.HOLD:
        hold = "|".join(re.escape(s) for s in M.HOLD)
        lines.append(f"RewriteCond %{{REQUEST_URI}} !^/idea/({hold})/?$")
    lines += [
        f"RewriteRule ^ {M.NEW_BLOG} [R=301,L]",
        "</IfModule>",
        "# ---- kizku.com リダイレクト（ここまで） ----",
    ]
    with open("out/htaccess.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    # 対応表
    with open("out/redirect-map.csv", "w", encoding="utf-8") as f:
        f.write("旧URL,区分,新URL\n")
        for slug in M.all_slugs():
            kind = ("MIGRATE" if slug in M.MIGRATE else "REWRITE" if slug in M.REWRITE else
                    "HOLD" if slug in M.HOLD else "DROP" if slug in M.DROP else
                    "REDIRECT" if slug in M.REDIRECT else "GROUP")
            f.write(f"{M.KIZKU}/idea/{slug}/,{kind},{M.slug_target(slug) or '（kizkuに残す）'}\n")
    log("out/htaccess.txt と out/redirect-map.csv を出力しました")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["standalone", "groups", "cleanup", "tags", "redirects"])
    ap.add_argument("--only", type=lambda s: [x.strip() for x in s.split(",") if x.strip()])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="登録済みの記事も本文・画像を差し替える")
    args = ap.parse_args()
    {"standalone": run_standalone, "groups": run_groups, "cleanup": run_cleanup, "tags": run_tags,
     "redirects": run_redirects}[args.mode](args)
    if LOG:
        os.makedirs("out", exist_ok=True)
        with open(f"out/result-{args.mode}.json", "w", encoding="utf-8") as f:
            json.dump(LOG, f, ensure_ascii=False, indent=2)
        errors = [x for x in LOG if x["status"] == "error"]
        log(f"\n完了：{len(LOG)}件（エラー {len(errors)}件）")


if __name__ == "__main__":
    main()
