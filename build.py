"""Сайт-зеркало канала Нейрон UA.

1. Забирает опубликованные посты с публичной веб-версии канала (t.me/s/<канал>).
2. Сохраняет их в posts.json.
3. Собирает статический сайт в папку _site (главная, страница на каждый пост, sitemap).

Запуск:  python build.py            (забрать посты + собрать сайт)
         python build.py --offline  (только собрать сайт из posts.json)
"""

import html
import json
import re
import shutil
import sys
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).parent
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
CHANNEL = CONFIG["channel"]
SITE_URL = CONFIG["site_url"].rstrip("/")
_path = SITE_URL.split("://", 1)[1].partition("/")[2]
BASE = ("/" + _path).rstrip("/") if _path else ""  # напр. "/neuron-ua-site"
TG_URL = f"https://t.me/{CHANNEL}"
POSTS_FILE = ROOT / "posts.json"
OUT = ROOT / "_site"
PER_PAGE = 20
UA = "Mozilla/5.0 (compatible; neuron-ua-site/1.0)"

# ---------------------------------------------------------------- сбор постов

MSG_RE = re.compile(r'<div class="tgme_widget_message [^"]*" data-post="' + re.escape(CHANNEL) + r'/(\d+)"')
TEXT_START = '<div class="tgme_widget_message_text'
DATE_RE = re.compile(r'<time datetime="([^"]+)"')


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")


def parse_page(page):
    """Возвращает {id: {"id", "date", "html"}} для постов с текстом."""
    found = {}
    starts = [(m.start(), int(m.group(1))) for m in MSG_RE.finditer(page)]
    for n, (pos, pid) in enumerate(starts):
        end = starts[n + 1][0] if n + 1 < len(starts) else len(page)
        block = page[pos:end]
        if "service_message" in block[:200]:
            continue  # «Channel created» и прочие служебные
        t = block.find(TEXT_START)
        if t < 0:
            continue  # служебное сообщение или пост без текста
        body_start = block.find(">", t) + 1
        stop = block.find("</div>", body_start)  # внутри текста вложенных div нет
        raw = block[body_start:stop if stop > 0 else None]
        d = DATE_RE.search(block)
        found[pid] = {"id": pid, "date": d.group(1) if d else "", "html": clean_html(raw)}
    return found


def fetch_all():
    """Листает канал назад, пока не кончатся посты."""
    posts, seen, before = {}, set(), None
    for _ in range(200):
        url = f"https://t.me/s/{CHANNEL}" + (f"?before={before}" if before else "")
        page = fetch(url)
        got = parse_page(page)
        all_ids = [int(x) for x in MSG_RE.findall(page)]  # включая служебные
        new = [k for k in all_ids if k not in seen]
        seen.update(all_ids)
        posts.update(got)
        if not new:
            break
        before = min(all_ids)
        if before <= 1:
            break
    return posts

# ---------------------------------------------------------------- чистка HTML

ALLOWED = {"b", "strong", "i", "em", "u", "s", "code", "pre", "blockquote", "a", "br"}


class Cleaner(HTMLParser):
    """Оставляет только простую разметку; эмодзи-картинки превращает в текст."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.stack = []  # (tag, kept)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "br":
            self.out.append("<br>")
            return
        if tag == "i" and "emoji" in (a.get("class") or ""):
            self.stack.append(("emoji", False))
            return
        if self.stack and self.stack[-1][0] == "emoji" and tag == "b":
            self.stack.append(("b", False))
            return
        if tag == "tg-emoji":
            self.stack.append((tag, False))
            return
        if tag not in ALLOWED:
            self.stack.append((tag, False))
            return
        if tag == "a":
            href = a.get("href") or ""
            if href.startswith("//"):
                href = "https:" + href
            if not href.startswith(("http://", "https://")):
                self.stack.append((tag, False))
                return
            ext = not href.startswith(TG_URL)
            rel = ' rel="nofollow noopener" target="_blank"' if ext else ""
            self.out.append(f'<a href="{html.escape(href)}"{rel}>')
        else:
            self.out.append(f"<{tag}>")
        self.stack.append((tag, True))

    def handle_endtag(self, tag):
        if tag == "br":
            return
        while self.stack:
            t, kept = self.stack.pop()
            if kept:
                self.out.append(f"</{t}>")
            if t == tag or (tag == "i" and t == "emoji"):
                break

    def handle_data(self, data):
        self.out.append(html.escape(data, quote=False))


def clean_html(raw):
    c = Cleaner()
    c.feed(raw)
    c.close()
    while c.stack:
        t, kept = c.stack.pop()
        if kept:
            c.out.append(f"</{t}>")
    return "".join(c.out).strip()


def plain_lines(h):
    text = re.sub(r"<br\s*/?>", "\n", h)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    return [ln.strip() for ln in text.split("\n") if ln.strip()]


EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF☀-➿⌀-⏿⬀-⯿️‍⃣]+"
)


def strip_emoji(s):
    return EMOJI_RE.sub("", s).strip(" :—-")


# ---------------------------------------------------------------- адреса

TRANSLIT = dict(zip(
    "абвгґдеєжзиіїйклмнопрстуфхцчшщьюяэыёъ",
    ["a", "b", "v", "h", "g", "d", "e", "ie", "zh", "z", "y", "i", "i", "i", "k", "l", "m", "n", "o",
     "p", "r", "s", "t", "u", "f", "kh", "ts", "ch", "sh", "shch", "", "iu", "ia", "e", "y", "e", ""],
))


def slugify(text, limit=60):
    s = "".join(TRANSLIT.get(ch, ch) for ch in text.lower())
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:limit].rstrip("-") or "post"


def enrich(post):
    """Добавляет заголовок, описание и адрес (адрес не меняется после первого раза)."""
    lines = plain_lines(post["html"])
    title = strip_emoji(lines[0]) if lines else f"Пост {post['id']}"
    rest = [strip_emoji(l) for l in lines[1:] if not l.startswith("🔗")]
    desc = " ".join(x for x in rest if x)
    if len(desc) > 160:
        desc = desc[:157].rsplit(" ", 1)[0] + "…"
    post["title"] = title[:110]
    post["description"] = desc or title
    post.setdefault("slug", f"{post['id']}-{slugify(title)}")
    return post


# ---------------------------------------------------------------- сборка сайта

def esc(s):
    return html.escape(s, quote=True)


def fmt_date(iso):
    months = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня",
              "серпня", "вересня", "жовтня", "листопада", "грудня"]
    try:
        d = datetime.fromisoformat(iso)
    except ValueError:
        return ""
    return f"{d.day} {months[d.month - 1]} {d.year}"


def layout(title, desc, canonical, body, extra_head=""):
    return f"""<!DOCTYPE html>
<html lang="uk">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{esc(CONFIG['site_name'])}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:locale" content="uk_UA">
<meta name="twitter:card" content="summary">
<link rel="stylesheet" href="{BASE}/style.css">
<link rel="icon" href="{BASE}/favicon.svg" type="image/svg+xml">
{CONFIG.get('extra_head', '')}{extra_head}
</head>
<body>
<header class="top">
  <div class="wrap top-in">
    <a class="logo" href="{BASE}/"><span class="dot"></span>{esc(CONFIG['site_name'])}</a>
    <a class="btn btn-sm" href="{TG_URL}" rel="noopener">Підписатися в Telegram</a>
  </div>
</header>
<main class="wrap">
{body}
</main>
<footer class="foot">
  <div class="wrap">
    <p>{esc(CONFIG['tagline'])}</p>
    <p><a href="{TG_URL}">t.me/{CHANNEL}</a></p>
  </div>
</footer>
</body>
</html>
"""


def cta():
    return f"""<aside class="cta">
  <p class="cta-t">Новини ШІ щодня в Telegram</p>
  <p class="cta-d">{esc(CONFIG['tagline'])}</p>
  <a class="btn" href="{TG_URL}" rel="noopener">Підписатися на {esc(CONFIG['site_name'])}</a>
</aside>"""


def card(p):
    return f"""<article class="card">
  <time datetime="{esc(p['date'])}">{fmt_date(p['date'])}</time>
  <h2><a href="{BASE}/p/{p['slug']}/">{esc(p['title'])}</a></h2>
  <p>{esc(p['description'])}</p>
</article>"""


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build(posts):
    OUT.mkdir(exist_ok=True)
    for old in OUT.iterdir():  # чистим содержимое (саму папку может держать локальный сервер)
        shutil.rmtree(old) if old.is_dir() else old.unlink()
    for f in (ROOT / "static").iterdir():
        shutil.copy(f, OUT / f.name)

    items = sorted(posts.values(), key=lambda p: p["id"], reverse=True)
    pages = [items[i:i + PER_PAGE] for i in range(0, len(items), PER_PAGE)] or [[]]
    urls = []

    for n, chunk in enumerate(pages, 1):
        path = "/" if n == 1 else f"/page/{n}/"
        canon = SITE_URL + path
        nav = []
        if n > 1:
            nav.append(f'<a href="{BASE}{"/" if n == 2 else f"/page/{n-1}/"}">← Новіші</a>')
        if n < len(pages):
            nav.append(f'<a href="{BASE}/page/{n+1}/">Старіші →</a>')
        intro = ""
        if n == 1:
            intro = f"""<section class="hero">
  <h1>{esc(CONFIG['h1'])}</h1>
  <p>{esc(CONFIG['tagline'])}</p>
  <a class="btn" href="{TG_URL}" rel="noopener">Підписатися в Telegram</a>
</section>"""
        body = intro + '<div class="list">' + "\n".join(card(p) for p in chunk) + "</div>"
        if nav:
            body += '<nav class="pager">' + " ".join(nav) + "</nav>"
        title = CONFIG["site_title"] if n == 1 else f"{CONFIG['site_title']} — сторінка {n}"
        write(OUT / path.strip("/") / "index.html", layout(title, CONFIG["tagline"], canon, body))
        urls.append((canon, items[0]["date"] if items and n == 1 else ""))

    for i, p in enumerate(items):
        canon = f"{SITE_URL}/p/{p['slug']}/"
        ld = {
            "@context": "https://schema.org", "@type": "NewsArticle",
            "headline": p["title"], "description": p["description"],
            "datePublished": p["date"], "dateModified": p["date"],
            "inLanguage": "uk", "mainEntityOfPage": canon,
            "author": {"@type": "Organization", "name": CONFIG["site_name"], "url": TG_URL},
            "publisher": {"@type": "Organization", "name": CONFIG["site_name"]},
        }
        head = (f'<meta property="article:published_time" content="{esc(p["date"])}">\n'
                f'<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>')
        more = [q for q in items if q is not p][:4]
        first, _, rest = p["html"].partition("<br>")
        if "<pre>" in first or len(plain_lines(first)) != 1:
            first, rest = "", p["html"]  # первая строка не похожа на заголовок
        rest = re.sub(r"^(\s*<br>)+", "", rest)
        h1 = esc(" ".join(plain_lines(first))) if first else esc(p["title"])
        body = f"""<article class="post">
  <time datetime="{esc(p['date'])}">{fmt_date(p['date'])}</time>
  <h1>{h1}</h1>
  <div class="post-body">{rest}</div>
  <p class="orig"><a href="{TG_URL}/{p['id']}" rel="noopener">Цей пост у Telegram</a></p>
</article>
{cta()}
<section class="more"><h2 class="more-h">Ще з каналу</h2><div class="list">{''.join(card(q) for q in more)}</div></section>"""
        write(OUT / "p" / p["slug"] / "index.html",
              layout(f"{p['title']} | {CONFIG['site_name']}", p["description"], canon, body, head))
        urls.append((canon, p["date"]))

    sm = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u, d in urls:
        lm = f"<lastmod>{d[:10]}</lastmod>" if d else ""
        sm.append(f"<url><loc>{esc(u)}</loc>{lm}</url>")
    sm.append("</urlset>")
    write(OUT / "sitemap.xml", "\n".join(sm))
    write(OUT / "robots.txt", f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n")
    write(OUT / "404.html", layout(f"Сторінку не знайдено | {CONFIG['site_name']}", CONFIG["tagline"],
                                   SITE_URL + "/", f"<h1>Сторінку не знайдено</h1><p><a href=\"{BASE}/\">На головну</a></p>{cta()}"))
    write(OUT / ".nojekyll", "")
    return len(items)


def main():
    stored = {}
    if POSTS_FILE.exists():
        stored = {int(k): v for k, v in json.loads(POSTS_FILE.read_text(encoding="utf-8")).items()}
    if "--offline" not in sys.argv:
        fresh = fetch_all()
        for pid, p in fresh.items():
            old = stored.get(pid, {})
            if "slug" in old:
                p["slug"] = old["slug"]
            stored[pid] = p
        print(f"Забрано з каналу: {len(fresh)} постів")
    for p in stored.values():
        enrich(p)
    data = {str(k): stored[k] for k in sorted(stored)}
    POSTS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    n = build(stored)
    print(f"Сайт зібрано: {n} постів -> {OUT}")


if __name__ == "__main__":
    main()
