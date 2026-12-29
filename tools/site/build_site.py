"""Make the data and pictures for the website in docs/ from the finished card sets.

    python tools/site/build_site.py             card data and pictures
    python tools/site/build_site.py --data      card data only

Writes docs/cards.json (corrected text, flavor text and printed numbers for the 18
sets) and docs/cards/<set>/<card>.jpg, made from the images that
tools/mse/build_sets.py --render leaves in build/mse.
"""

import argparse
import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "mse"))

import build_sets  # noqa: E402

DOCS = ROOT / "docs"
SCANS = "Database/card_images/"

RARITY = {"C": "Common", "U": "Uncommon", "R": "Rare"}
# Rules text that was officially changed after printing; the README lists the sources.
TEXT_CHANGES = json.loads((Path(__file__).parent / "text_changes.json").read_text(encoding="utf-8"))
YES_NO = {"Y": "Yes", "N": "No", "O": "Optional"}
NO_PICTURE = {"DCR108v2"}   # nobody has a copy of this printing's art
WRONG_SCANS = {"DCR181"}    # the archive's scan of Mordru shows Blue Beetle
# Scans whose file name is not quite the card's name or number.
SCAN_NAMES = {"DOR040": "Dawn Granger, Agent of Order", "DLS040": "DLS04"}
# Capitals that overrides.json needs for the card font.
VERSIONS = {"DBM007": "Defender of Blüdhaven", "DOR011": "Defender of Blüdhaven", "DCR122": "Me Am Bizarro #1"}


def symbols(text):
    """The arrow and the diamond as they are printed, and plain quotes."""
    text = text.replace("’", "'").replace("“", '"').replace("”", '"')   # so a search finds them
    return re.sub(r"\s*<>\s*", " ♦ ", text.replace(">>>", "➔"))


def rules_text(card):
    """The proxy's rules text without Magic Set Editor's markup."""
    text = "\n".join(build_sets.rule_lines(card))
    text = re.sub(r"</?(?:b|i|font|size)[^<>]*>", "", text)
    text = text.replace("\x01", "<").replace("＃", "#").replace("\u00a0", " ")
    return symbols(re.sub("[\u200c\u200d]", "", text))


def flavor_text(card):
    text = symbols(card["Flavor Text"].replace("|", "\n").replace("\u00a0", " "))
    text = re.sub(r"_(\w+['!]?\w*)_", r"\1", text)      # upright and shouted words
    return re.sub(r"\*([^*]+)\*", r"\1", text)


def plain(text):
    """Letters and digits only; must match plain() in docs/deck.js."""
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", text).lower())


def scan_paths():
    """{set: {file name without ending: path}}, spelled as GitHub serves it."""
    listed = subprocess.run(["git", "ls-files", "-z", f"{SCANS}original"], cwd=ROOT,
                            capture_output=True, check=True).stdout.decode("utf-8")
    found = {}
    for path in filter(None, listed.split("\0")):
        folder, _, name = path.removeprefix(SCANS).removeprefix("original/").partition("/")
        found.setdefault(folder, {})[plain(name.rsplit(".", 1)[0])] = path.removeprefix(SCANS)
    return found


def scan_for(card, scans):
    if card["Card Code"] in WRONG_SCANS | NO_PICTURE:
        return ""
    files = scans.get(card["Set Code"], {})
    name = SCAN_NAMES.get(card["Card Code"], card["Name"] + card["Version"]).replace("™", "")
    return files.get(plain(card["Card Code"])) or files.get(plain(name), "")


def site_card(card, scans):
    name, identity, version = build_sets.split_name({**card, "Name": card["Name"].replace("™", "")})
    version = VERSIONS.get(card["Card Code"], version)
    hidden = build_sets.concealment(card)
    if hidden == "N" and not card["Concealed"]:
        hidden = ""
    change = TEXT_CHANGES.get(card["Card Code"], {})
    made = {
        "Card Code": card["Card Code"],
        "Set Code": card["Set Code"],
        "Card Set": card["Card Set"],
        "Name": f"{name} ♦ {identity}" if identity else name,
        "Version": version,
        "Type": card["Type"],
        "Team": "" if card["Team"] == "Unaffiliated" else re.sub(r"\s*/\s*", " / ", card["Team"]),
        "Card Text": rules_text(card),
        "Current Text": change.get("text", ""),
        "Changed By": change.get("from", ""),
        "Flavor Text": flavor_text(card),
        "Cost": card["Cost"], "ATK": card["ATK"], "DEF": card["DEF"],
        "Flight": YES_NO.get(card["Flight"], ""),
        "Range": YES_NO.get(card["Range"], ""),
        "Concealed": YES_NO.get(hidden, ""),
        "Ongoing": YES_NO.get(card["Ongoing"], ""),
        "Mutant Trait": card["Mutant Trait"],
        "Banned": YES_NO.get(card["Banned"], ""),
        "Rarity": RARITY.get(card["Rarity"], card["Rarity"]),
        "Universe": card["Universe"],
        "Picture": "" if card["Card Code"] in NO_PICTURE else f"cards/{card['Set Code']}/{card['Card Code']}.jpg",
        "Scan": scan_for(card, scans),
    }
    return {key: value.strip() for key, value in made.items() if value.strip()}


def site_data():
    scans = scan_paths()
    cards = [site_card(card, scans) for card in build_sets.load_cards()]
    # Lists saved from the earlier site use the database's numbers.
    moved = {old: {"now": new["printed"], "name": plain(new["name"])}
             for old, new in build_sets.RENUMBERED.items() if new["printed"] != old}
    return {"cards": cards, "moved": moved}


def write_data(data):
    """One card per line, so a change shows up as one line in git."""
    line = lambda value: json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    text = ('{"moved":' + line(data["moved"]) + ',\n"cards":[\n'
            + ",\n".join(map(line, data["cards"])) + "\n]}\n")
    (DOCS / "cards.json").write_text(text, encoding="utf-8", newline="\n")
    print(f"{len(data['cards'])} cards, {len(text.encode()) // 1024} KB -> {DOCS / 'cards.json'}")


def write_pictures(cards, images):
    jobs = []
    for card in cards:
        if "Picture" in card:
            made = images / f"{card['Set Code']}-images" / f"{card['Set Code']}-{card['Card Code'][3:]}.png"
            jobs.append((made, DOCS / card["Picture"]))
    missing = [str(made) for made, _ in jobs if not made.exists()]
    if missing:
        raise SystemExit(f"{len(missing)} card images are not built yet, such as {missing[0]}")
    listed = "\n".join(f"{made}\t{picture}" for made, picture in jobs)
    subprocess.run(["pwsh", "-NoProfile", "-File", str(Path(__file__).with_name("web_images.ps1"))],
                   input=listed, encoding="utf-8", check=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", action="store_true", help="leave the pictures alone")
    ap.add_argument("--images", type=Path, default=build_sets.DEFAULT_OUT,
                    help="folder holding the <set>-images folders (default: build/mse)")
    args = ap.parse_args()
    data = site_data()
    write_data(data)
    if not args.data:
        write_pictures(data["cards"], args.images)


if __name__ == "__main__":
    main()
