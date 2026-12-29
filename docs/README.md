# Vs. System Card Browser

Static card browser and deck builder for the 18 sets from Marvel Origins (2004) to World's Finest (2007). No dependencies or API key required.

## Run locally

From the repository root, run `python -m http.server 8000 --directory docs` and visit http://localhost:8000. Only the original scans need internet access.

## Publish

GitHub Pages serves this folder from `master` (Settings > Pages > Deploy from a branch > master > /docs) at https://unrealkakeman89.github.io/vs_system_database/.

## Data

`cards.json` and the pictures in `cards/` are generated, so don't edit them by hand. They come from `Database/Card Database.json` plus the corrections, flavor text and printed card numbers in `tools/mse`. After changing any of those, rebuild:

```
python tools/mse/build_sets.py --all --render --mse "<Magic Set Editor folder>"
python tools/site/build_site.py
```

Add `--data` to the second command to update the text without the pictures.

The "Original scans" setting loads the archive's scans from GitHub at commit 097e2b93147ed3ea8f621a99c58b588007c4349e. DCR108v2 has no picture, because no copy of its art was available.

## Decks

The deck is kept in the browser. A list can be downloaded, loaded again, or opened with `Print Cards.cmd` in the repository root to make a printable PDF. The checks follow the comprehensive rules: at least 60 cards, no more than four with the same name and version (except Army cards), and no cards marked banned.

## Test

```
node --test tools/site/deck.test.mjs
python -m unittest discover -s tools/site -p "test_*.py"
```
