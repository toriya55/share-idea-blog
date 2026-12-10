"""office-share.jp のブログ「オンラインショップのアイデア集」に記事を1本自動投稿する

  python post.py [--perspective 商品|集客|導線|リピート] [--dry-run]

流れ
  1. 今日の観点（商品 → 集客 → 導線 → リピート の日替わり）を決める
  2. 既存記事のタイトルと使用済みの画像を Shopify から取得する
  3. Shopify の素材集（https://www.shopify.com/stock-photos）からアイキャッチ候補を集める
  4. Claude API で記事（タイトル・ハンドル・抜粋・タグ・本文・画像の選択）を作る
  5. 本文のHTMLを整え、画像を Shopify の「ファイル」に取り込み、記事を登録する

環境変数（GitHub Secrets）：SHOPIFY_STORE / SHOPIFY_CLIENT_ID / SHOPIFY_CLIENT_SECRET / ANTHROPIC_API_KEY
任意：POST_STATUS（publish＝公開〔既定〕／draft＝下書き）
"""
import argparse
import datetime as dt
import json
import os
import random
import re

import requests
from bs4 import BeautifulSoup

import mapping as M
import prompts as P
from migrate import Shopify, call_claude, log, tidy_headings

POST_STATUS = os.environ.get("POST_STATUS", "publish").strip() or "publish"
JST = dt.timezone(dt.timedelta(hours=9))
BROWSER_UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                            "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"}

# 観点ごとに見る素材集のカテゴリー
STOCK_CATEGORIES = {
    "商品": ["product", "retail", "business-ideas"],
    "集客": ["technology", "retail", "laptop"],
    "導線": ["laptop", "computer", "retail"],
    "リピート": ["retail", "product", "business"],
}
# 素材集のページが読めなかったときの候補
FALLBACK_PHOTOS = [
    "online-shopping", "retail-shopping-package", "business-owner-working-on-online-store",
    "online-shopping-credit-cards", "a-woman-in-her-shop", "shopping-gift-wrap", "checking-sales-data",
    "tracking-sale-on-mobile", "free-shipping-written-in-notebook", "checkout-button", "gift-card-envelopes",
    "social-media-on-cell-phone", "laptop-from-above", "macbook-air-on-desk", "tablet-coffee",
    "business-women-working", "writing-tools", "making-a-budget-tracking-finances",
]
ALLOWED_TAGS = {"h2", "h3", "h4", "p", "ul", "ol", "li", "table", "thead", "tbody", "tr", "th", "td",
                "blockquote", "strong", "a", "br"}


# ---------------------------------------------------------------- 準備
def today_perspective():
    n = dt.datetime.now(JST).date().toordinal()
    return P.ORDER[n % len(P.ORDER)]


def existing_articles(shop):
    out, cursor = [], None
    while True:
        d = shop.gql(
            """query($id:ID!, $after:String){ blog(id:$id){ articles(first:100, after:$after){
                 nodes{ handle title createdAt image{ url } } pageInfo{ hasNextPage endCursor } } } }""",
            {"id": shop.blog_id, "after": cursor})
        page = d["blog"]["articles"]
        out += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return out
        cursor = page["pageInfo"]["endCursor"]


def stock_candidates(perspective, used):
    """素材集のカテゴリーページから写真のスラッグを集める（使用済みは除く）"""
    slugs = []
    for cat in STOCK_CATEGORIES.get(perspective, ["retail"]):
        for page in (1, 2):
            url = f"https://www.shopify.com/stock-photos/{cat}" + (f"?page={page}" if page > 1 else "")
            try:
                r = requests.get(url, headers=BROWSER_UA, timeout=30)
                if r.status_code != 200:
                    log(f"   素材集 {url}: {r.status_code}")
                    break
                found = re.findall(r"/stock-photos/photos/([a-z0-9-]+)", r.text)
                slugs += [s for s in found if s not in slugs]
            except requests.RequestException as e:
                log(f"   素材集 {url}: {e}")
                break
    if len(slugs) < 10:
        log("   素材集から十分な候補が取れなかったため、予備の候補を使います")
        slugs += [s for s in FALLBACK_PHOTOS if s not in slugs]
    fresh = [s for s in slugs if not any(s in u for u in used)]
    return fresh or slugs


def photo_url(slug):
    return f"https://burst.shopifycdn.com/photos/{slug}.jpg?width=1600&format=pjpg&exif=0&iptc=0"


# ---------------------------------------------------------------- 整形
def clean_html(html):
    soup = BeautifulSoup(html, "html.parser")
    for h1 in soup.find_all("h1"):
        h1.name = "h2"
    for el in soup.find_all(True):
        if el.name not in ALLOWED_TAGS:
            el.unwrap()
            continue
        href = el.get("href") if el.name == "a" else None
        el.attrs = {}
        if href and re.match(r"^(https?://|/)", href):
            el["href"] = href
    tidy_headings(soup)
    # 空の段落を消す
    for p in soup.find_all("p"):
        if not p.get_text(strip=True):
            p.decompose()
    return str(soup).strip()


def clean_handle(handle, title, taken):
    h = re.sub(r"[^a-z0-9]+", "-", (handle or "").lower()).strip("-")
    h = re.sub(r"-{2,}", "-", h)[:60].strip("-")
    if len(h) < 3:
        h = "ec-idea-" + dt.datetime.now(JST).strftime("%Y%m%d")
    base, n = h, 2
    while h in taken:
        h, n = f"{base}-{n}", n + 1
    return h


def clean_tags(tags, perspective):
    out = [t for t in (tags or []) if t in M.THEME_TAGS]
    out = list(dict.fromkeys(out))[:3]
    if not out:
        out = [P.PERSPECTIVES[perspective]["tags"][0]]
    out.append(M.COMMON_TAG)
    return out


# ---------------------------------------------------------------- 実行
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--perspective", choices=P.ORDER)
    ap.add_argument("--dry-run", action="store_true", help="Shopifyに登録せず out/ に結果を出す")
    args = ap.parse_args()

    perspective = args.perspective or today_perspective()
    log(f"■ 観点：{perspective}")
    shop = Shopify()
    arts = existing_articles(shop)
    today = dt.datetime.now(JST).date().isoformat()
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and not args.dry_run:
        posted = [a for a in arts if a.get("createdAt") and
                  dt.datetime.fromisoformat(a["createdAt"].replace("Z", "+00:00")).astimezone(JST).date().isoformat() == today]
        if posted:
            log(f"   今日はすでに投稿済み（{posted[0]['title']}）のため、定時実行をスキップします")
            return
    taken = {a["handle"] for a in arts}
    used_images = [a["image"]["url"] for a in arts if a.get("image")]
    log(f"   既存記事：{len(arts)}本")

    cands = stock_candidates(perspective, used_images)
    random.shuffle(cands)
    cands = cands[:60]
    log(f"   画像候補：{len(cands)}件")

    topics = P.PERSPECTIVES[perspective]["topics"][:]
    random.shuffle(topics)
    prompt = P.ARTICLE_PROMPT.format(
        perspective=perspective,
        topics="\n".join(f"- {t}" for t in topics),
        existing="\n".join(f"- {a['title']}" for a in arts) or "（なし）",
        allowed=P.ALLOWED_HTML,
        tag_list="、".join(M.THEME_TAGS),
        images="\n".join(cands))
    data = call_claude(prompt)

    title = data["title"].strip()
    handle = clean_handle(data.get("handle"), title, taken)
    body = clean_html(data["body_html"])
    tags = clean_tags(data.get("tags"), perspective)
    summary = (data.get("summary") or "").strip()
    description = (data.get("meta_description") or summary).strip()
    log(f"   タイトル：{title}")
    log(f"   ハンドル：{handle} / タグ：{tags}")

    # 画像：Claude が選んだものを優先し、取り込めなければ他の候補を試す
    pick = data.get("image_slug")
    order = ([pick] if pick in cands else []) + [c for c in cands if c != pick]
    image_url, image_slug = None, None

    if args.dry_run:
        os.makedirs("out", exist_ok=True)
        image_slug = order[0] if order else None
        with open("out/preview.html", "w", encoding="utf-8") as f:
            img = f'<p><img src="{photo_url(image_slug)}" width="600"></p>' if image_slug else ""
            f.write(f"<h1>{title}</h1>\n<p>{summary}</p>\n<p>tags: {tags} / handle: {handle}</p>\n{img}\n{body}")
        with open("out/post.json", "w", encoding="utf-8") as f:
            json.dump({**data, "handle": handle, "tags": tags, "image_slug": image_slug,
                       "body_html": body}, f, ensure_ascii=False, indent=2)
        log(f"   [dry-run] 画像：{image_slug} → out/preview.html")
        return

    for slug in order[:5]:
        src = photo_url(slug)
        try:
            if requests.head(src, headers=BROWSER_UA, timeout=20, allow_redirects=True).status_code != 200:
                continue
        except requests.RequestException:
            continue
        image_url = shop.upload_image(src, alt=title)
        if image_url:
            image_slug = slug
            break
    log(f"   画像：{image_slug or '（取り込めず。画像なしで登録）'}")

    art = shop.create_article(handle, title, body, summary=summary, description=description,
                              image_url=image_url, tags=tags, published=(POST_STATUS == "publish"))
    log(f"   登録OK（{'公開' if POST_STATUS == 'publish' else '下書き'}） {art['id']}")
    log(f"   https://office-share.jp/blogs/{os.environ.get('SHOPIFY_BLOG_HANDLE', 'idea')}/{art['handle']}")


if __name__ == "__main__":
    main()
