#!/usr/bin/env python3
"""Build a small made-up blog in a temp folder and check what comes out.

    python test.py            check
    python test.py DIR        also leave the built site in DIR, to look at
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
LOREM = "The committee met on a Tuesday and agreed about very little, which is the usual way of committees. "

ESSAY = f"""---
title: "Ridings, lists & \\"fair\\" votes"
date: 2026-03-02
updated: 2026-03-09
description: "What a voting system is for."
tags: [politics, "voting systems"]
---

# Ridings, lists & "fair" votes

{LOREM * 4}

## What a seat is

"Quoted," she said -- and cited a source.[^1] See [[my draft|the note]], [[short-note#A part]] and [[nothing here]].

![A grey square](/images/essay/square.png)

```python
def seats(votes):  # comment
    return [[v] for v in votes]
```

| Party | Seats |
| --- | ---: |
| A | 21 |

> Quoted text.

- [x] done

{(LOREM * 4 + chr(10) * 2) * 8}

[^1]: A footnote.
"""
NOTE = """---
note: My draft
date: 2026-03-05
tags: Politics, teaching
---
# A short note

Something small.[^1] <b>Raw</b> HTML stays.

## A part

[^1]: Small print.
"""


class Links(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.refs, self.ids = [], []
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.refs += [attrs[k] for k in ("href", "src") if k in attrs]
        if "id" in attrs:
            self.ids.append(attrs["id"])


def build(src, out, *args, base=""):
    env = {**os.environ, "BLOG_SRC": str(src), "BLOG_OUT": str(out), "BASE_PATH": base}
    return subprocess.run([sys.executable, HERE / "build.py", *args], env=env, capture_output=True, text=True)


def check_links(out):
    pages = {p: Links(p.read_text()) for p in out.rglob("*.html")}
    for page, links in pages.items():
        assert len(links.ids) == len(set(links.ids)), f"{page}: repeated id"
        for ref in links.refs:
            if not ref.startswith(("/", "#")):
                continue
            path, _, anchor = ref.partition("#")
            target = out / path.lstrip("/") if path else page
            if target.is_dir():
                target /= "index.html"
            assert target.is_file(), f"{page}: broken link {ref}"
            assert not anchor or anchor in pages[target].ids, f"{page}: broken anchor {ref}"


def main(tmp):
    src, out = tmp / "src", tmp / "out"
    for d in ("posts", "pages", "images/essay"):
        (src / d).mkdir(parents=True)
    Image.new("L", (300, 200), 128).save(src / "images/essay/square.png")
    (src / "pages/about.md").write_text("---\ntitle: About\n---\nHello.\n")
    posts = src / "posts"
    (posts / "ridings.md").write_text(ESSAY)
    (posts / "short-note.md").write_text(NOTE)
    (posts / "secret.md").write_text("---\ndate: 2026-03-06\ndraft: true\n---\nUnfinished.\n")

    done = build(src, out)
    assert done.returncode == 0, done.stderr
    assert "warning" not in done.stdout, done.stdout
    check_links(out)

    essay = (out / "ridings/index.html").read_text()
    assert essay.count("<h1") == 1, "the title should appear once"
    assert "“Quoted,”" in essay and "–" in essay, "typographic quotes and dashes"
    assert '<a href="/short-note/">the note</a>' in essay
    assert '<a href="/short-note/#a-part">' in essay
    assert "nothing here" in essay and "[[nothing" not in essay
    assert 'width="300" height="200"' in essay
    assert "return [[v]" in re.sub(r"<[^>]+>", "", essay), "code is left alone"
    assert '<link rel="canonical" href="https://blog.thescoff.com/ridings/">' in essay
    data = json.loads(re.search(r'ld\+json">(.*?)</script>', essay)[1])
    assert data["headline"] == 'Ridings, lists & “fair” votes' and data["dateModified"] == "2026-03-09"

    home = (out / "index.html").read_text()
    assert home.index("A short note") < home.index("Ridings"), "newest first"
    assert "Something small." in home and "committee met" not in home, "notes in full, essays summarized"
    assert 'href="#short-note-fn1"' in home and 'id="short-note-fn1"' in home
    assert "Posts about politics" in (out / "tags/politics/index.html").read_text()
    assert not (out / "secret").exists() and "secret" not in (out / "sitemap.xml").read_text()

    feed = ET.parse(out / "feed.xml").findall(".//item")
    assert len(feed) == 2
    body = feed[1].find("{http://purl.org/rss/1.0/modules/content/}encoded").text
    assert 'src="https://blog.thescoff.com/images/essay/square.png"' in body
    assert len(ET.parse(out / "sitemap.xml").getroot()) == 8
    assert Image.open(out / "cards/ridings.png").size == (1200, 630)
    assert len(json.loads((out / "search.json").read_text())) == 2

    assert "noindex" not in home
    with tempfile.TemporaryDirectory() as other:
        assert build(src, Path(other) / "blog", base="/blog").returncode == 0
        for page in (Path(other) / "blog").rglob("*.html"):
            text = page.read_text()
            assert "noindex" in text
            for ref in Links(text).refs:
                assert ref.startswith(("/blog/", "#", "https://")), f"{page}: {ref}"
        assert build(src, Path(other) / "out", "--drafts").returncode == 0
        assert (Path(other) / "out/secret/index.html").is_file()
        for name, text in {
            "Bad Name.md": "---\ndate: 2026-01-01\n---\nx",
            "archive.md": "---\ndate: 2026-01-01\n---\nx",
            "undated.md": "x",
            "broken.md": "---\ntitle: a: b\n---\nx",
        }.items():
            (posts / name).write_text(text)
            bad = build(src, Path(other) / "bad")
            assert bad.returncode and name in bad.stderr and "Traceback" not in bad.stderr, f"{name}: {bad.stderr}"
            (posts / name).unlink()
    print("ok")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        dest = Path(sys.argv[1])
        dest.mkdir(parents=True)
        main(dest)
    else:
        with tempfile.TemporaryDirectory() as d:
            main(Path(d))
