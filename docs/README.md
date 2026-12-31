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

## Search

Several types, costs and teams can be picked; a card has to match one of each. Choosing a team finds its characters and the plot twists, locations and equipment that are for it: cards whose text names the team, or names a character who is mostly on that team ("Equip only to Batman"). "No team affiliation" finds unaffiliated characters and cards that name no team. The rule is `teamFinder` in `deck.js`; it is worked out from `cards.json` when the page loads.

The search is kept for the tab (`sessionStorage`), so it survives a refresh but a new visit starts clean.

## Themes

Each theme is one `[data-theme=…]` line of colors at the top of `index.html`, plus an option in the Theme list. Doom is the default and sits in `:root`. `pick` is the color of filters in use, so it has to differ from the rest of its theme. Card type colors are the same in every theme.

## Banned cards and changed text

Cards on the banned list and cards whose text changed after printing are flagged, not removed. Pictures and proxies keep the printed text; a flagged card's details show both texts.

`tools/site/text_changes.json` holds the current wordings, taken from the documents in `Documents/Original`. Its `from` says where each one comes from:

- `errata`: `VS System ERRATA.txt`, and the cards that trigger when "attacked", which the comprehensive rules say all received errata. The wording is from the Official Card Reference of December 22, 2008.
- `reference`: not announced as errata, but the Official Card Reference words the card so that it plays differently.
- `players`: added to the errata list after Upper Deck stopped making the game.

Changes that don't affect play are not flagged: the reference's newer house style, "free" for "pay 0 endurance", and "Non-Unique" printed as a version.

## Decks

The deck and its name are kept in the browser. A list can be downloaded as a `.txt` file named after the deck (`vs-system-deck.txt` without a name), loaded again, or opened with `Print Cards.cmd` in the repository root to make a printable PDF. The checks follow the comprehensive rules: at least 60 cards, no more than four with the same name and version (except Army cards), and no cards marked banned.

Opening a `.txt` file names the deck after the file. A pasted list has no name, so it clears the name of the deck it replaces.

"Deck stats" shows the chance of drawing a character of each cost by that turn (four cards to start, two each turn, with and without the mulligan), the characters on each team, and how many have flight, range and concealed.

After changing `deck.js`, raise the number in `./deck.js?v=4` in `index.html`, so browsers don't pair a new page with an old copy.

## Test

```
node --test tools/site/deck.test.mjs
python -m unittest discover -s tools/site -p "test_*.py"
```
