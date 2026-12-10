"""kizku.com → office-share.jp/blogs/idea 移行の対応表

区分
  MIGRATE  : そのまま移す（ハンドルは旧スラッグと同じ）
  REWRITE  : いったんそのまま移し、あとで書き直す（ハンドルは旧スラッグと同じ）
  HOLD     : 移すか未決定（移行もリダイレクトもしない）
  DROP     : 移さない（ブログのトップへリダイレクト）
  GROUP    : まとめ記事に統合（GROUPS のハンドル + #旧スラッグ へリダイレクト）
  REDIRECT : 別の記事へリダイレクト（移行はしない）
"""

KIZKU = "https://kizku.com"
NEW_BLOG = "https://office-share.jp/blogs/idea"

# ① そのまま移す
MIGRATE = [
    "amazon-url", "leaflets", "amazonflyer", "opencampaign", "acount-unification",
    "furusatotax", "creemajp", "trademark", "x-amazon-affiliate-ads",
    "wordpressorstudio", "longlp", "ec-background-color", "hearingsheet-for-apparel",
    "gothicfont", "foodec",
]

# ③ 書き直し予定だったが不要と決定（2026/12/10）→ 内容の近い記事へリダイレクト（REDIRECT を参照）
REWRITE = []

# ② EC支援と関係が薄い：不要と決定（2026/12/10）→ DROP へ
HOLD = []

# 移さない
DROP = [
    "list",         # パスワード保護の記事
    "ecsupport",    # 会員限定・情報が古いため移行しない（2026/12/9 決定）
    "paymentcost",  # 会員限定・情報が古いため移行しない（2026/12/9 決定）
    "hoikushi", "youtuber-rule", "ikujimedia",  # EC支援と関係が薄いため移行しない（2026/12/10 決定）
]

# 別の記事へ寄せる
REDIRECT = {
    "leaflet-template": "leaflets",
    "soldout": "product-page-ideas#soldout-page",
    # 書き直し予定だった6本（不要と決定。2026/12/10）
    "shopify-ga4": "ec-seo-basics",
    "price-setting": "product-planning-ideas",
    "amazonseo": "ec-seo-basics",
    "trademark-2": "trademark",
    "pre-order": "product-page-ideas#soldout-page",
    "member-registration": "purchase-flow-ideas",
    # 会員限定で本文が取れず、まとめ記事に入らなかった（2026/12/9）→ 近い見出しへ
    "snsfollower2": "sns-channel-ideas#snsfollower",
}

# ④ まとめ記事（ハンドル: タイトル, 統合する旧スラッグ）
GROUPS = {
    "shipping-packaging-ideas": {
        "title": "送料・梱包・同梱物を見直すネットショップのアイデア",
        "slugs": ["giftwrapping", "hakonashi", "nopackage-product", "shipping-size",
                  "shipping-reconsider", "freeshipping-campaign", "wrapping-recycle",
                  "box-design", "surprise-giftbox", "novelty-sample"],
    },
    "product-planning-ideas": {
        "title": "ネットショップで売れる商品企画のアイデア",
        "slugs": ["needs", "new-customer", "limited-item", "color-variation",
                  "trend-products", "category-no1", "gift-needs", "brand-difference",
                  "lineup-difference", "item-review", "discountstore-price",
                  "sample-document"],
    },
    "repeat-customer-ideas": {
        "title": "リピート購入を増やす商品・顧客づくりのアイデア",
        "slugs": ["repeat-purchase", "repeat-item", "repeat-product", "first-set",
                  "trial-set", "product-capacity", "regularservice-pattern",
                  "customer-list", "recommend-item", "surprise-present",
                  "goodquality-customers"],
    },
    "product-page-ideas": {
        "title": "売れる商品ページをつくる改善アイデア",
        "slugs": ["basic-itempage", "item-catchphrase", "item-explanation",
                  "product-image", "thumbnail-image", "situation-image",
                  "coordination-item", "staff-comment", "customer-review",
                  "product-difference", "howtouse-video", "popular-product",
                  "soldout-page", "search-trouble", "itemlist-page", "product-ranking"],
    },
    "purchase-flow-ideas": {
        "title": "購入までの導線を改善するネットショップのアイデア",
        "slugs": ["all-device", "unnecessary-shoppingcart", "payment-method",
                  "other-contact", "thankyou-page", "test-order", "point-countdown",
                  "error-page"],
    },
    "shop-launch-checklist": {
        "title": "ネットショップ開店準備のチェックポイント",
        "slugs": ["shop-concept", "original-shopname", "short-domain", "goal-setting",
                  "shoppingmall-ranking"],
    },
    "promotion-ideas": {
        "title": "ネットショップの販促キャンペーンのアイデア",
        "slugs": ["referralmarketing", "season-promotion", "limited-campaign",
                  "hundred-yen", "shop-coupon", "coupon-code", "sale-outlet",
                  "point-system", "hold-contest", "promotion-routine"],
    },
    "review-questionnaire-ideas": {
        "title": "レビューとアンケートを販促に活かすアイデア",
        "slugs": ["questionnaire-campaign", "customer-questionnaire",
                  "questionnaire-postcard", "review-promotion"],
    },
    "ec-seo-basics": {
        "title": "ネットショップのSEO対策の基本",
        "slugs": ["seobeginer", "basic-seo", "seo-keywords", "keywords-survey",
                  "text-link", "blog-cms", "satellite-site", "site-publish",
                  "google-map", "news-release"],
    },
    "sns-channel-ideas": {
        "title": "SNSや外部チャネルからネットショップに集客するアイデア",
        "slugs": ["snsfollower", "snsfollower2", "snscampaign", "sns-information",
                  "sns-customer", "influencer-introduction", "shoppingmall",
                  "offline-online"],
    },
    "craftbeer-ec-cases": {
        "title": "クラフトビールのEC・クラウドファンディング事例",
        "slugs": ["craftbeer-crowdfunding", "crowdfunding-pr", "craftbeercart"],
    },
}

# 記事以外のURL
OTHER_REDIRECTS = [
    # (正規表現, 転送先)
    (r"^/contact/?$", "https://office-share.jp/pages/contact"),
    (r"^/privacypolicy/?$", "https://office-share.jp/policies/privacy-policy"),
]


def slug_target(slug: str):
    """旧スラッグ → 新URL（HOLD は None）"""
    if slug in MIGRATE or slug in REWRITE:
        return f"{NEW_BLOG}/{slug}"
    if slug in REDIRECT:
        return f"{NEW_BLOG}/{REDIRECT[slug]}"
    if slug in DROP:
        return NEW_BLOG
    for handle, g in GROUPS.items():
        if slug in g["slugs"]:
            return f"{NEW_BLOG}/{handle}#{slug}"
    return None


def all_slugs():
    s = MIGRATE + REWRITE + HOLD + DROP + list(REDIRECT)
    for g in GROUPS.values():
        s += [x for x in g["slugs"] if x not in s]
    return s


# ---------------------------------------------------------------- テーマ別タグ
# 一覧ページ上部の「扱うテーマ」と揃える。関連記事は同じタグの記事を優先して表示する
COMMON_TAG = "kizku"  # すべての記事に付ける（関連記事の判定には使わない）

# 記事に付けてよいテーマ別タグ（自動投稿でもこの中から選ぶ）
THEME_TAGS = ["商品企画", "商品ページ", "購入導線", "リピート施策", "販促キャンペーン", "集客・SEO",
              "SNS", "モール・Amazon", "サイト制作・デザイン", "開業準備", "トラブル対策", "まとめ"]

TAGS = {
    # まとめ記事
    "shipping-packaging-ideas": ["購入導線", "リピート施策"],
    "product-planning-ideas": ["商品企画"],
    "repeat-customer-ideas": ["リピート施策", "商品企画"],
    "product-page-ideas": ["商品ページ"],
    "purchase-flow-ideas": ["購入導線", "サイト制作・デザイン"],
    "shop-launch-checklist": ["開業準備"],
    "promotion-ideas": ["販促キャンペーン", "リピート施策"],
    "review-questionnaire-ideas": ["販促キャンペーン", "商品ページ"],
    "ec-seo-basics": ["集客・SEO"],
    "sns-channel-ideas": ["SNS", "集客・SEO", "モール・Amazon"],
    "craftbeer-ec-cases": ["開業準備", "集客・SEO"],
    # 単独記事
    "wordpressorstudio": ["サイト制作・デザイン"],
    "x-amazon-affiliate-ads": ["SNS", "モール・Amazon"],
    "trademark": ["モール・Amazon", "トラブル対策"],
    "creemajp": ["トラブル対策"],
    "furusatotax": ["商品ページ", "商品企画"],
    "acount-unification": ["SNS", "開業準備"],
    "opencampaign": ["販促キャンペーン", "開業準備"],
    "amazonflyer": ["モール・Amazon", "販促キャンペーン"],
    "amazon-url": ["モール・Amazon"],
    "leaflets": ["販促キャンペーン", "リピート施策"],
    "foodec": ["集客・SEO"],
    "gothicfont": ["サイト制作・デザイン"],
    "hearingsheet-for-apparel": ["サイト制作・デザイン"],
    "longlp": ["サイト制作・デザイン", "商品ページ"],
    "ec-background-color": ["サイト制作・デザイン"],
    # 書き直し予定（非公開）
    "shopify-ga4": ["Shopify", "集客・SEO"],
    "price-setting": ["商品企画"],
    "amazonseo": ["モール・Amazon", "集客・SEO"],
    "trademark-2": ["モール・Amazon", "トラブル対策"],
    "pre-order": ["商品企画", "購入導線"],
    "member-registration": ["購入導線", "リピート施策"],
}
