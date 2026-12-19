# Pantry Helper wiki source

This directory contains the source Markdown for the Pantry Helper GitHub wiki.

## Why this exists

The GitHub wiki is backed by a separate git repository (`pantry-helper.wiki.git`), but that wiki repo is only created after the first wiki page is created in the GitHub web UI. These files keep the wiki content versioned in the main repo so it can be published once the wiki is initialized.

## Page mapping

GitHub wiki page names map to filenames:

- `Home.md` -> wiki landing page (`Home`)
- `Architecture.md` -> `Architecture`
- `Deployment-and-Operations.md` -> `Deployment-and-Operations`
- etc.

Links in these pages use GitHub wiki-style page names (e.g. `[Architecture](Architecture)`).

## Publish to GitHub wiki (after wiki is initialized)

```bash
# from a clone of this repo
WIKI_URL=https://github.com/brandongraves08/pantry-helper.wiki.git

# clone the wiki repo (exists only after first page is created in GitHub UI)
git clone "$WIKI_URL" /tmp/pantry-helper-wiki
cp docs/wiki/*.md /tmp/pantry-helper-wiki/
# do not publish this README as a wiki page unless desired
rm -f /tmp/pantry-helper-wiki/README.md

cd /tmp/pantry-helper-wiki
git add -A
git commit -m "docs: publish pantry-helper wiki"
git push origin master
```

Notes:
- The default wiki branch is typically `master`.
- Keep content public-safe: no secrets, no internal IPs/hostnames, no private tokens.
- Update these source files in the main repo first, then republish.
