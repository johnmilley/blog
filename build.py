#!/usr/bin/env python3
"""Build the blog: posts/*.md + pages/*.md -> output/.

    python build.py            build the site
    python build.py --drafts   include posts marked `draft: true`

BLOG_SRC / BLOG_OUT override the content and output folders (used by test.py).
BASE_PATH is the folder the site is served from, such as /blog on github.io;
empty on its own domain. GitHub Pages supplies it when deploying.
"""

import datetime as dt
import html
import json
import os
import re
import shutil
import sys
from email.utils import format_datetime
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader
from markdown_it import MarkdownIt
from markupsafe import Markup
from mdit_py_plugins.anchors import anchors_plugin
from mdit_py_plugins.footnote import footnote_plugin
from mdit_py_plugins.tasklists import tasklists_plugin
from PIL import Image, ImageDraw, ImageFont, ImageOps
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

HERE = Path(__file__).resolve().parent
SRC = Path(os.environ.get("BLOG_SRC", HERE))
OUT = Path(os.environ.get("BLOG_OUT", HERE / "output"))
SITE = yaml.safe_load((HERE / "site.yml").read_text())
URL = SITE["url"].rstrip("/")
BASE = os.environ.get("BASE_PATH", "").rstrip("/")
RESERVED = {"tags", "archive", "search", "images", "static", "cards", "404"}
SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


def fail(path, why):
    sys.exit(f"{path}: {why}")


def slugify(text):
    return re.sub(r"[^\w]+", "-", text.lower()).strip("-")


# ---------------------------------------------------------------- markdown


def code(source, lang, _attrs):
    try:
        lexer = get_lexer_by_name(lang) if lang else None
    except ClassNotFound:
        lexer = None
    return highlight(source, lexer, HtmlFormatter(nowrap=True)) if lexer else ""


def wikilink(state, silent):
    """`[[post]]`, `[[post#section|label]]`: a link if that post exists here."""
    if not state.src.startswith("[[", state.pos):
        return False
    end = state.src.find("]]", state.pos)
    if end < 0 or "\n" in state.src[state.pos : end]:
        return False
    if not silent:
        target, _, label = state.src[state.pos + 2 : end].partition("|")
        name, _, section = target.partition("#")
        post = state.env["links"].get(slugify(name))
        if post:
            href = post["path"] + (f"#{slugify(section)}" if section else "")
            state.push("link_open", "a", 1).attrs = {"href": href}
        state.push("text", "", 0).content = label or name or section
        if post:
            state.push("link_close", "a", -1)
    state.pos = end + 2
    return True


def image(self, tokens, idx, options, env):
    """Images get their real size, so text doesn't jump as they load."""
    token = tokens[idx]
    src = token.attrs["src"]
    if src.startswith("/images/"):
        file = SRC / src.lstrip("/")
        if not file.is_file():
            print(f"warning: {env['file']}: no such image {src}")
        elif file.suffix.lower() != ".svg":
            with Image.open(file) as im:
                token.attrs["width"], token.attrs["height"] = ImageOps.exif_transpose(im).size
    token.attrs["loading"] = "lazy"
    return self.image(tokens, idx, options, env)


md = MarkdownIt("commonmark", {"typographer": True, "highlight": code})
md.enable(["table", "strikethrough", "replacements", "smartquotes"])
md.use(footnote_plugin).use(tasklists_plugin)
md.use(anchors_plugin, min_level=2, max_level=4, slug_func=slugify)
md.inline.ruler.before("link", "wikilink", wikilink)
md.add_render_rule("image", image)


def plain(rendered):
    """Rendered HTML -> readable text, without footnotes or code blocks."""
    rendered = re.sub(r'<section class="footnotes".*?</section>|<sup.*?</sup>|<pre.*?</pre>', " ", rendered, flags=re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", rendered)).split())


def shorten(text, limit=155):
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:.-–—") + "…"


# ----------------------------------------------------------------- reading


def as_date(value, path):
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        fail(path, f"date should look like 2026-01-31, not {value!r}")


def as_list(value):
    items = value if isinstance(value, list) else str(value or "").split(",")
    return list(dict.fromkeys(t for t in (str(i).strip().lstrip("#").lower() for i in items) if t))


def read(path):
    text = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    meta = {}
    if m := re.match(r"---\n(.*?)\n---[ \t]*(?:\n|$)", text, re.S):
        try:
            meta = yaml.safe_load(m[1]) or {}
        except yaml.YAMLError as e:
            fail(path, f"the frontmatter is not valid YAML: {e}")
        if not isinstance(meta, dict):
            fail(path, "the frontmatter should be `key: value` lines")
        text = text[m.end() :]
    # an opening `# heading` is the title, which the template prints itself
    if m := re.match(r"\s*#[ \t]+(.+?)[ \t]*#*[ \t]*(?:\n|$)", text):
        meta.setdefault("title", m[1])
        text = text[m.end() :]
    slug = path.stem
    if not SLUG.fullmatch(slug):
        fail(path, "file names become addresses: use lowercase letters, digits, and dashes")
    if slug in RESERVED:
        fail(path, f"/{slug}/ is used by the site itself")
    return {
        "file": path.name,
        "slug": slug,
        "path": f"/{slug}/",
        "url": f"{URL}/{slug}/",
        "title": str(meta.get("title") or slug.replace("-", " ")),
        "meta": meta,
        "text": text,
    }


def render(entry, links):
    body = md.render(entry["text"], {"links": links, "file": entry["file"]})
    text = plain(body)
    entry["title"] = plain(md.renderInline(entry["title"], {"links": {}, "file": entry["file"]}))
    entry["html"] = Markup(body)
    entry["plain"] = text
    entry["words"] = len(text.split())
    entry["minutes"] = max(1, round(entry["words"] / 230))
    entry["description"] = str(entry["meta"].get("description") or shorten(text) or SITE["description"])


def load(drafts):
    posts = []
    for path in sorted((SRC / "posts").glob("*.md")):
        post = read(path)
        meta = post["meta"]
        if meta.get("draft") and not drafts:
            continue
        if not meta.get("date"):
            fail(path, "a post needs a `date:`")
        post["date"] = as_date(meta["date"], path)
        post["updated"] = as_date(meta["updated"], path) if meta.get("updated") else None
        post["tags"] = [{"name": t, "path": f"/tags/{slugify(t)}/"} for t in as_list(meta.get("tags"))]
        posts.append(post)
    # newest first; same-day posts stay in a fixed order
    posts.sort(key=lambda p: (p["date"], p["slug"]), reverse=True)
    pages = [read(p) for p in sorted((SRC / "pages").glob("*.md"))]
    if clash := {p["slug"] for p in posts} & {p["slug"] for p in pages}:
        fail("posts", f"same name as a page: {', '.join(clash)}")

    links = {}
    for entry in pages + posts:
        # `note:` is the name of the file it was written in, which [[links]] use
        for name in (entry["meta"].get("note"), entry["title"], entry["slug"]):
            if name:
                links[slugify(str(name))] = entry
    for entry in pages + posts:
        render(entry, links)
    for i, post in enumerate(posts):
        kind = post["meta"].get("type") or ("note" if post["words"] < SITE["note_words"] else "essay")
        if kind not in ("note", "essay"):
            fail(post["file"], f"type should be essay or note, not {kind!r}")
        post["note"] = kind == "note"
        post["newer"] = posts[i - 1] if i else None
        post["older"] = posts[i + 1] if i + 1 < len(posts) else None
    for post in posts:
        mine = {t["path"] for t in post["tags"]}
        shared = [(len(mine & {t["path"] for t in p["tags"]}), p) for p in posts if p is not post]
        shared = sorted((s for s in shared if s[0]), key=lambda s: -s[0])
        post["related"] = [p for _, p in shared[:3]]
    return posts, pages


# ----------------------------------------------------------------- writing


def card(title, dest):
    """The black-on-white picture shown when a link is shared."""
    def font(size, weight):
        f = ImageFont.truetype(HERE / "static/serif.woff2", size)
        f.set_variation_by_axes([weight])
        return f

    im = Image.new("L", (1200, 630), 255)
    draw = ImageDraw.Draw(im)
    for size in (84, 72, 60, 48):
        face, lines = font(size, 600), [""]
        for word in title.split():
            longer = f"{lines[-1]} {word}".strip()
            if draw.textlength(longer, face) <= 1040:
                lines[-1] = longer
            else:
                lines.append(word)
        if len(lines) * size * 1.15 <= 400:
            break
    for i, line in enumerate(lines):
        draw.text((80, 70 + i * size * 1.15), line, 0, face)
    draw.line((80, 520, 1120, 520), 0, 3)
    draw.text((80, 540), URL.split("//")[1], 0, font(34, 400))
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, optimize=True)


def build(drafts=False):
    posts, pages = load(drafts)
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(HERE / "static", OUT / "static")
    shutil.copytree(SRC / "images", OUT / "images", ignore=shutil.ignore_patterns(".gitkeep"))

    env = Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=True, trim_blocks=True, lstrip_blocks=True)
    env.filters["day"] = lambda d: f"{d:%B} {d.day}, {d.year}"
    env.filters["rfc822"] = lambda d: format_datetime(dt.datetime(d.year, d.month, d.day, 12, tzinfo=dt.timezone.utc))
    # feeds are read away from the site, so their links need the full address
    env.filters["absolute"] = lambda s: re.sub(r'(href|src)="/(?!/)', rf'\1="{URL}/', str(s))
    # several notes share the front page, so each one's anchors get its name
    env.filters["scoped"] = lambda p: Markup(re.sub(r'(id="|href="#)', rf"\1{p['slug']}-", str(p["html"])))
    env.globals.update(site=SITE, url=URL, pages=pages, preview=bool(BASE))

    def write(path, template, **context):
        dest = OUT / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        where = "/" + path.removesuffix("index.html")
        text = env.get_template(template).render(path=where, **context)
        if BASE and dest.suffix == ".html":
            text = re.sub(r'(href|src)="/(?!/)', rf'\1="{BASE}/', text)
        dest.write_text(text, encoding="utf-8")

    def person():
        return {"@type": "Person", "name": SITE["author"], "url": f"{URL}/about/"}

    for post in posts:
        picture = f"/cards/{post['slug']}.png"
        card(post["title"], OUT / picture.lstrip("/"))
        data = {
            "@context": "https://schema.org",
            "@type": "BlogPosting",
            "headline": post["title"],
            "description": post["description"],
            "datePublished": post["date"].isoformat(),
            "dateModified": (post["updated"] or post["date"]).isoformat(),
            "wordCount": post["words"],
            "keywords": [t["name"] for t in post["tags"]],
            "image": URL + picture,
            "mainEntityOfPage": post["url"],
            "author": person(),
        }
        write(f"{post['slug']}/index.html", "post.html", post=post, picture=picture, data=data)
    card(SITE["title"], OUT / "cards/site.png")

    for page in pages:
        write(f"{page['slug']}/index.html", "page.html", page=page)

    tags = {}
    for post in posts:
        for tag in post["tags"]:
            tags.setdefault(tag["path"], {**tag, "posts": []})["posts"].append(post)
    tags = sorted(tags.values(), key=lambda t: t["name"])
    for tag in tags:
        write(f"{tag['path'].strip('/')}/index.html", "tag.html", tag=tag)

    data = {
        "@context": "https://schema.org",
        "@type": "Blog",
        "name": SITE["title"],
        "description": SITE["description"],
        "url": f"{URL}/",
        "author": person(),
    }
    write("index.html", "index.html", posts=posts, data=data)
    write("archive/index.html", "archive.html", posts=posts, tags=tags)
    write("search/index.html", "search.html")
    write("404.html", "404.html")
    write("feed.xml", "feed.xml", posts=posts[:20])
    write("sitemap.xml", "sitemap.xml", posts=posts, tags=tags)
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {URL}/sitemap.xml\n")
    (OUT / "search.json").write_text(
        json.dumps(
            [
                {
                    "title": p["title"],
                    "path": p["path"],
                    "date": p["date"].isoformat(),
                    "description": p["description"],
                    "text": " ".join([*(t["name"] for t in p["tags"]), p["plain"]]),
                }
                for p in posts
            ],
            ensure_ascii=False,
        )
    )
    print(f"{len(posts)} posts, {len(pages)} pages, {len(tags)} tags -> {OUT}")


if __name__ == "__main__":
    build(drafts="--drafts" in sys.argv[1:])
