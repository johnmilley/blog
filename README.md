# blog

The source of <https://blog.thescoff.com>. Every push to `main` builds the site
and puts it on GitHub Pages.

## Writing

From [text](https://github.com/johnmilley/text) on the desktop: open a note and
press `Ctrl+Alt+S`. Publishing the same note again updates the post.

By hand: add `posts/some-address.md` and push. The file name is the address.

```yaml
---
title: "The title"          # or start the text with a # heading
date: 2026-01-31            # required
description: "One sentence, up to about 155 characters, for search results."
tags: [politics, teaching]
updated: 2026-02-14         # optional
type: note                  # optional: essay or note; by length if left out
draft: true                 # optional: keeps it off the site
---
```

- Essays are summarized on the front page. Notes appear there in full.
- `[[another post]]` links to a post by title or address. If there is no such
  post it is plain text.
- Images go in `images/some-address/`, written `![what it shows](/images/some-address/x.jpg)`.
- Footnotes are `[^1]`.
- `pages/*.md` are standing pages such as About. They join the menu.
- This repository is public, so drafts and old versions in it are too.

## Building

```sh
python3 -m venv venv && venv/bin/pip install -r requirements.txt
venv/bin/python build.py --drafts
python3 -m http.server -d output
venv/bin/python test.py
```

The title, author, and description are in `site.yml`.

The font is Source Serif 4 ([license](static/serif-LICENSE.txt)).

## Moving to blog.thescoff.com

Until then the site is at <https://johnmilley.github.io/blog/>, marked so that
search engines skip it.

1. Repository settings → Pages → custom domain: `blog.thescoff.com`.
2. Namecheap → Advanced DNS: a CNAME record, host `blog`, value `johnmilley.github.io`.
3. Actions → Build and deploy → Run workflow, so links are built for the domain.
4. When Pages offers it, tick "Enforce HTTPS".
