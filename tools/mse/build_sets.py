"""Turn Database/Card Database.json into Magic Set Editor (.mse-set) files.

Examples (run from the repository root):
    python tools/mse/build_sets.py DOR                 one set
    python tools/mse/build_sets.py --all               every set we import
    python tools/mse/build_sets.py --cards DCR009 DCR033 --name sampler
    python tools/mse/build_sets.py DOR --render --mse "C:/path/to/MSE"

Generated files are disposable: fix data in the JSON or in overrides.json and
run this again rather than editing the .mse-set by hand.
"""

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATABASE = ROOT / "Database" / "Card Database.json"
OVERRIDES = Path(__file__).with_name("overrides.json")
# Read off the printed cards; the database column is empty. "|" starts a new line.
FLAVOR = Path(__file__).with_name("flavor.json")
# The database lists the Batman Starter Deck by name, and has two Hellboys swapped;
# this gives the printed numbers.
RENUMBERED = json.loads(Path(__file__).with_name("renumbered.json").read_text(encoding="utf-8"))
# <card code>.png: see-through 500x700 drawings laid over the exported picture only.
OVERLAYS = Path(__file__).with_name("overlays")
DEFAULT_OUT = ROOT / "build" / "mse"

# Never imported: DC Legends, DC Exclusives, The Coming of Galactus,
# Marvel Legends, Marvel Exclusives, Age of Apocalypse, Marvel Evolution,
# Marvel Universe, Marvel Ultimates, Marvel Equipment.
EXCLUDED_SETS = {"DCL", "DCX", "MCG", "MVL", "MEX", "MAA", "MEV", "MUN", "MUL", "MEQ"}

# DC changed its logo during the game's life; these sets printed the old one.
DC_OLD_LOGO_SETS = {"DBM", "DOR", "DSM", "DGL"}

# Justice League prints a second team down the right edge of the card; the other
# sets stack both teams on the left.
TEAM_ON_RIGHT_SETS = {"DJL"}

# Character names end in a trademark sign in every Marvel set and this DC one.
DC_TRADEMARK_SETS = {"DWF"}

# These sets print an opening keyword on the same line as the text after it
# ("Evasion. Plot twists cost..."). Add a set once its cards have been compared.
INLINE_KEYWORD_SETS = {"DOR", "DSM", "MSM", "MMK"}

# These print each opening keyword on a line of its own, without a period.
OWN_LINE_KEYWORD_SETS = {"DGL"}

# Sets that print "+1 / +1"; the others print "+1/+1".
SPACED_STATS_SETS = {"DWF"}
# A space MSE cannot start a new line at. The card fonts draw it as a box, so borrow Georgia's.
NO_BREAK = "<font:Georgia>\u00a0</font>"

RARITY = {"C": "common", "U": "uncommon", "R": "rare", "F": "promo"}

CARD_TYPE = {
    ("Character", "N"): "characters visible character",
    ("Character", "Y"): "characters hidden concealed",
    ("Character", "O"): "characters concealed-optional concealed-optional character",
    # The style draws every kind of equipment with the same frame.
    ("Equipment", "N"): "equipment visible equipment",
    ("Equipment", "Y"): "equipment concealed equipment",
    ("Equipment", "O"): "equipment concealed-optional equipment",
    ("Location", "N"): "location",
    ("Plot Twist", "N"): "plot twist",
}
TWO_TEAM_TYPE = {
    "N": "characters visible character dual",
    "Y": "characters hidden concealed dual",
    "O": "characters concealed-optional concealed-optional dual",
}

# A line made only of these is printed bold. The template bolds most keywords
# itself but misses "Concealed" and "Loyalty" at the end of a line.
KEYWORD = (
    r"(?:Dual )?Loyalty(?:—Reveal)?|Concealed(?:—Optional)?|Cosmic(?:—Surge)?|Willpower \d+|"
    r"Reservist|Substitute|Shift|Evasion|Terraform|Hunter|Energize|Unique|Transferable|Press|Invulnerability"
)
KEYWORD_LINE = re.compile(rf"(?:{KEYWORD})(?:[,.] (?:{KEYWORD}))*")


def split_name(card):
    """Return (name, identity, version) from the combined JSON name."""
    # Whitespace on either side is enough ("Zabu -Constant Companion"), but a
    # bare hyphen is part of the name ("Bat-Signal").
    parts = [p.strip() for p in re.split(r"\s+-\s*|\s*-\s+", card["Name"].strip())]
    name, _, identity = parts[0].partition("<>")
    version = card["Version"].strip() or " • ".join(parts[1:])
    return name.strip(), identity.strip(), version


def split_teams(card):
    if card["Type"] != "Character":
        return card["Type"], ""
    if card["Team"] == "Unaffiliated":   # printed cards leave the space blank
        return "", ""
    teams =[t.strip() for t in card["Team"].split("/")]
    return teams[0], teams[1] if len(teams) > 1 else ""


def printed_number(card):
    """"DCR-108", also on DCR108v2, the same card printed with a second picture."""
    return f"{card['Set Code']}-{re.sub('v[0-9]+$', '', card['Card Code'][3:])}"


def picture_name(card):
    return f"{card['Set Code']}-{card['Card Code'][3:]}"


def logo_for(card):
    if card["Universe"] == "DC":
        return "DC-old" if card["Set Code"] in DC_OLD_LOGO_SETS else "DC-new"
    return card["Universe"]


def concealment(card):
    """N, Y (concealed) or O (concealed-optional)."""
    if card["Concealed"] in ("Y", "O"):
        return card["Concealed"]
    # A few rows say N although the card opens with the keyword.
    opening = card["Card Text"].split("|")[0].strip().rstrip(".")
    if "Concealed" in opening and KEYWORD_LINE.fullmatch(opening):
        return "O" if "Optional" in opening else "Y"
    return "N"


def card_type(card):
    if split_teams(card)[1]:
        suffix = "" if card["Set Code"] in TEAM_ON_RIGHT_SETS else " (new)"
        return TWO_TEAM_TYPE[concealment(card)] + suffix
    return CARD_TYPE[card["Type"], concealment(card)]


def rule_lines(card):
    """Card text as MSE lines, with the database's export quirks cleaned up."""
    text = card["Card Text"].strip()
    if text.startswith('"') and text.endswith('"') and '""' in text:
        text = text[1:-1].replace('""', '"')  # CSV quoting that was never undone
    text = text.replace("Concealed-Optional", "Concealed—Optional")
    text = text.replace("#", "＃")   # MSE takes a plain "#" for a symbol and drops it
    # A fan-made keyword in the template, so MSE would bold it in "Living Legacy".
    text = text.replace("Legacy", "Lega\u200ccy")   # \u200c is invisible
    text = re.sub(r"([+-]) (\d)", r"\1\2", text)  # "+ 2 ATK"
    # Reminder text prints this one small; a capital would also turn it bold.
    text = text.replace("for each Press card", "for each press card")
    # Cards print "Activate, discard a card"; "Activate, KO" keeps its capitals.
    text = re.sub(r"(Activate, [A-Z])(?=[a-z])", lambda m: m[1][:-1] + m[1][-1].lower(), text)
    if card.get("Set Code") in OWN_LINE_KEYWORD_SETS:
        # The database runs them together: "Concealed (...), Willpower 2. Pay 2 endurance"
        text = re.sub(r"(^|\|)(Concealed(?:—Optional)?(?: \([^)]*\))?), (?=Willpower \d)", r"\1\2|", text)
        text = re.sub(r"(^|\|)(Willpower \d+)\. (?=\S)", r"\1\2|", text)
        text = re.sub(r"Willpower(?! \d)", "willpower", text)   # "where X is her willpower"
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.split("|")]
    lines = [line for line in lines if line]

    # Later sets print concealment as an icon the classic frame lacks, so say it.
    hidden = {"Y": "Concealed", "O": "Concealed—Optional"}.get(concealment(card))
    if hidden and "Concealed" not in text:
        if lines and KEYWORD_LINE.fullmatch(lines[0].rstrip(".")):
            lines[0] = f"{hidden}, {lines[0]}"
        else:
            lines.insert(0, hidden)

    inline = card.get("Set Code") in INLINE_KEYWORD_SETS
    if inline:   # "Concealed. (This character comes into play...)"
        lines = [re.sub(r"^Concealed(?= \()", "Concealed.", line) for line in lines]
    result = []
    for line in lines:
        keyword = line.rstrip(".")
        if KEYWORD_LINE.fullmatch(keyword):
            result.append(f"<b>{keyword}{'.' if inline else ''}</b>")
            continue
        # MSE bolds only the word "Boost"; cards print "Boost 4:" bold.
        line, boost = re.subn(r"^Boost (\d+|X):", r"<b>Boost \1:</b>", escape(line))
        if not boost:   # "Boost—Discard a card: ..." has only the word bold.
            line, boost = re.subn(r"^Boost(?=—)", "<b>Boost</b>", line)
        line = line.replace("Ongoing: Insanity:", "Ongoing: <b>Insanity</b>:")   # nor a second keyword
        if card.get("Set Code") in SPACED_STATS_SETS:
            line = re.sub(r"([+-]\d+)/(?=[+-]\d)", rf"\1{NO_BREAK}/{NO_BREAK}", line)
        if inline:   # nor does it bold a keyword that has its reminder text behind it
            line = re.sub(r"^Concealed\.(?= \()", "<b>Concealed.</b>", line)
        else:
            line = re.sub(r"^Concealed(?= \()", "<b>Concealed</b>", line)
        # Boost and Cosmic start their own line, and "Keyword Line" in
        # overrides.json marks the odd card that prints its keyword alone.
        own_line = boost or line.startswith("Cosmic:") or card.get("Keyword Line")
        if inline and len(result) == 1 and result[0].endswith(".</b>") and not own_line:
            result[0] += f" {line}"
        else:
            result.append(line)
    return result


def looks_cut_off(text):
    """The database keeps about 255 characters, so a longer text stops mid-sentence.

    A last line made only of keywords ("Cosmic") has no period and is complete.
    """
    last_line = text.strip().rsplit("|", 1)[-1].strip()
    return len(text) >= 240 and last_line[-1:].isalnum() and not KEYWORD_LINE.fullmatch(last_line)


def problems(card):
    """Reasons a person should look at this card; empty when it is clean."""
    if card.get("Reviewed"):  # set in overrides.json: odd, but matches the real card
        return []
    found = []
    if card["Type"] == "Character":
        if not split_name(card)[2]:
            found.append("character has no version")
        if not (card["ATK"].isdigit() and card["DEF"].isdigit()):
            found.append("ATK/DEF is missing or not a number")
        if card["Flight"] not in ("Y", "N") or card["Range"] not in ("Y", "N"):
            found.append("flight/range is not Y or N")
        if card["Concealed"] not in ("Y", "N", "O"):
            found.append("concealed is not Y, N or O")
        if not card["Team"].strip():
            found.append("character has no team")
    if not card["Cost"].isdigit():
        found.append(f"cost is {card['Cost']!r}")
    if not card["Card Text"].strip():
        found.append("no card text")
    elif looks_cut_off(card["Card Text"]):
        found.append("card text is cut off")
    if card["Type"] == "Plot Twist" and (card["Ongoing"] == "Y") != ("Ongoing:" in card["Card Text"]):
        found.append("Ongoing column disagrees with card text")
    return found


def escape(text):
    # "<" would start a tag in MSE; \1 is its own escape for a literal one.
    return text.replace("<", "\x01")


def field(key, value):
    lines = value if isinstance(value, list) else [value]
    if len(lines) > 1:
        return f"\t{key}:\n" + "".join(f"\t\t{line}\n" for line in lines)
    return f"\t{key}: {lines[0] if lines else ''}\n"


def team_fields(first_key, second_key, full_key, first, second):
    """One team line: MSE stores both parts and the combined text."""
    first = f"<word-list-affiliation1>{first}</word-list-affiliation1>"
    sep = "sep" if second else "sep-soft"
    second = f"<word-list-affiliation2>{second}</word-list-affiliation2>"
    return [(first_key, first), (second_key, second), (full_key, f"{first}<{sep}> • </{sep}>{second}")]


def flavor_lines(card):
    text = escape(card["Flavor Text"])
    text = re.sub(r"(?<=\.) (?=\.)", "\u00a0", text)   # keep ". . ." on one line
    if re.search("[\u0400-\u04ff]", text):   # the card font has no Russian letters
        text = f"<font:Times New Roman><i>{text}</i></font>"
    # "_under_" in flavor.json: a word printed upright among the italics.
    text = re.sub(r"_(\w+['!]?\w*)_", r"<font:Eurostile-Medium>\1</font>", text)
    # "*Shazam!*": a line shouted in larger, bold print.
    text = re.sub(r"\*([^*]+)\*", r"<font:Eurostile-Medium><b><i><size:18>\1</size></i></b></font>", text)
    return text.split("|")


def resized(lines, size, shrink):
    """Smaller print where rules and flavor text would otherwise touch."""
    if not shrink or not any(lines):
        return lines
    lines = [f"<size:{size - int(shrink)}>{lines[0]}", *lines[1:]]
    return [*lines[:-1], lines[-1] + "</size>"]


def card_block(card, stamp, image=""):
    # The title font draws "#" as a numero sign ("Rocket Red #4").
    name, identity, version = (escape(p) for p in split_name(card))
    name, identity = (p.replace("#", "<font:Georgia>#</font>") for p in (name, identity))
    version = version.replace("#", "＃")   # the template spoils tags here by capitalizing them
    trademark = card["Universe"] == "Marvel" or card["Set Code"] in DC_TRADEMARK_SETS
    # Generic armies such as Random Punks go without; overrides.json marks them "N".
    # The first Beetle <> Mach cards print it after the first name; those are "first".
    if card["Type"] == "Character" and trademark and card.get("Trademark") != "N":
        if identity and card.get("Trademark") != "first":
            identity += "™"
        else:
            name += "™"
    full_name = f"{name}<sep> <sym>•</sym> </sep>{identity}" if identity else f"{name}<sep> </sep>"

    team1, team2 = (escape(t) for t in split_teams(card))
    teams = team_fields("team", "team 2 of 2", "team full", team1, team2)
    if team2 and card["Set Code"] in TEAM_ON_RIGHT_SETS:
        teams = team_fields("team", "team 2 of 2", "team full", team1, "")
        teams += team_fields("team 2", "team 2 of 2 2", "team 2 full", team2, "")

    fields = [
        ("has styling", "false"),
        ("notes", escape("; ".join(problems(card)))),
        ("time created", stamp),
        ("time modified", stamp),
        ("card type", card_type(card)),
        ("name", name),
        ("identity", identity),
        ("full name", full_name),
        ("cost", card["Cost"].strip("{}")),
        ("image", image),
        ("card symbol", logo_for(card)),
        ("version", version),
        ("version full", f"{version}<sep-soft> • </sep-soft>"),
        ("number text", printed_number(card)),
        ("rarity", RARITY[card["Rarity"]]),
        *teams,
    ]
    if card["Mutant Trait"]:
        trait = card["Mutant Trait"]
        fields += [
            ("type text", "Mutant"),
            ("sub type", trait),
            ("type text full", f"Mutant<sep> - </sep>{trait}"),
        ]
    shrink = card.get("Shrink Text")   # from overrides.json
    rules, flavor = resized(rule_lines(card), 12, shrink), resized(flavor_lines(card), 13, shrink)
    if card.get("Style") and card["Flavor Text"]:
        # The extended art template has no room for a flavor box, so its flavor text
        # follows the rules in the same box, a little smaller, as those cards print it.
        size = 12 - int(shrink or 0) - 1
        rules += [f"<size:{size}><i>{line}</i></size>" for line in flavor_lines(card)]
        flavor = [""]
    fields += [("rule text", rules), ("flavor text", flavor)]
    if card["Type"] == "Character":
        # "R" appears once in the database where "Y" was meant.
        flight, rng = card["Flight"] == "Y", card["Range"] in ("Y", "R")
        icon = "both" if flight and rng else "flight" if flight else "range" if rng else "none"
        fields += [("attack", card["ATK"]), ("defence", card["DEF"]), ("flightrange", icon)]
    fields.append(("illustrator", escape(card["Artist"])))
    if card.get("Style"):   # from overrides.json: a card printed with extended art
        fields.insert(0, ("stylesheet", card["Style"]))
        fields.append(("team affiliation", team1))   # printed after the version there
    return "card:\n" + "".join(field(k, v) for k, v in fields)


def set_text(cards, title, style, images):
    codes = {c["Set Code"] for c in cards}
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    head = (
        "mse version: 0.3.8\n"
        "game: vs\n"
        f"stylesheet: {style}\n"
        "set info:\n"
        + field("title", title)
        # Logos are set on each card. A set-wide Marvel logo makes the template put
        # the trademark sign after the first name instead of after the identity.
        + field("logo", "none")
        + field("code", codes.pop() if len(codes) == 1 else "")
        # The JSON already holds the printed reminder text.
        + field("automatic reminder text", "")
        + field("automatic card numbers", "no")
    )
    return head + "".join(card_block(c, stamp, images.get(c["Card Code"], "")) for c in cards)


def write_set(cards, title, path, style, art_dir):
    """Write the set and return the codes of cards that have no picture."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with_art = [c["Card Code"] for c in cards if (art_dir / f"{c['Card Code']}.jpg").is_file()]
    images = {code: f"image{n}" for n, code in enumerate(with_art, 1)}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("set", "\ufeff" + set_text(cards, title, style, images))
        for code, image in images.items():
            z.write(art_dir / f"{code}.jpg", image)
    return [c["Card Code"] for c in cards if c["Card Code"] not in images]


def renumber(cards):
    """Give cards their printed number, and put those sets in printed order."""
    places = [n for n, card in enumerate(cards) if card["Card Code"] in RENUMBERED]
    moved = [{**cards[n], "Card Code": RENUMBERED[cards[n]["Card Code"]]["printed"]} for n in places]
    for n, card in zip(places, sorted(moved, key=lambda c: c["Card Code"])):
        cards[n] = card
    return cards


def load_cards():
    cards = renumber(json.loads(DATABASE.read_text(encoding="utf-8-sig")))
    overrides = json.loads(OVERRIDES.read_text(encoding="utf-8")) if OVERRIDES.exists() else {}
    flavor = json.loads(FLAVOR.read_text(encoding="utf-8")) if FLAVOR.exists() else {}
    unknown = (set(overrides) | set(flavor)) - {c["Card Code"] for c in cards}
    if unknown:
        raise SystemExit(f"overrides.json or flavor.json names unknown cards: {sorted(unknown)}")
    for card in cards:
        card["Flavor Text"] = flavor.get(card["Card Code"], card["Flavor Text"])
        card.update(overrides.get(card["Card Code"], {}))
    return [c for c in cards if c["Set Code"] not in EXCLUDED_SETS]


def flip(picture):
    """Mirror one exported card; MSE itself cannot draw a card backwards."""
    script = (
        "Add-Type -AssemblyName System.Drawing; $f = $env:CARD_PICTURE;"
        "$m = [IO.MemoryStream]::new([IO.File]::ReadAllBytes($f));"
        "$i = [Drawing.Image]::FromStream($m); $i.RotateFlip('RotateNoneFlipX');"
        "$i.Save($f, [Drawing.Imaging.ImageFormat]::Png)"
    )
    subprocess.run(["pwsh", "-NoProfile", "-Command", script], check=True, env={**os.environ, "CARD_PICTURE": str(picture)})


def overlay(picture, drawing):
    """Lay a see-through picture over one exported card, for print MSE cannot type."""
    script = (
        "Add-Type -AssemblyName System.Drawing; $f = $env:CARD_PICTURE;"
        "$m = [IO.MemoryStream]::new([IO.File]::ReadAllBytes($f));"
        "$i = [Drawing.Image]::FromStream($m); $c = [Drawing.Bitmap]::new($i.Width, $i.Height, 'Format24bppRgb');"
        "$o = [Drawing.Image]::FromFile($env:CARD_OVERLAY); $g = [Drawing.Graphics]::FromImage($c);"
        "$g.DrawImage($i, 0, 0, $c.Width, $c.Height);"
        "$g.InterpolationMode = 'HighQualityBicubic'; $g.DrawImage($o, 0, 0, $c.Width, $c.Height); $g.Dispose();"
        "$c.Save($f, [Drawing.Imaging.ImageFormat]::Png)"
    )
    subprocess.run(["pwsh", "-NoProfile", "-Command", script], check=True,
                   env={**os.environ, "CARD_PICTURE": str(picture), "CARD_OVERLAY": str(drawing)})


def finishing(cards):
    """What MSE cannot do itself: names of mirrored cards, drawings to lay over cards,
    and pictures to rename because another card has the same printed number."""
    names = {picture_name(c): c for c in cards}
    renames, seen = {}, Counter()
    for card in cards:   # MSE calls the second "DCR-108" picture "DCR-108.1"
        number = printed_number(card)
        exported = f"{number}.{seen[number]}" if seen[number] else number
        seen[number] += 1
        if exported != picture_name(card):
            renames[exported] = picture_name(card)
    overlays = {name: OVERLAYS / f"{c['Card Code']}.png" for name, c in names.items()}
    return ([name for name, c in names.items() if c.get("Mirrored")],
            {name: drawing for name, drawing in overlays.items() if drawing.is_file()},
            renames)


def render(set_path, mse_dir, mirrored=(), overlays=None, renames=None):
    images = set_path.parent / f"{set_path.stem}-images"
    images.mkdir(exist_ok=True)
    exe = Path(mse_dir) / "magicseteditor.com"
    started = time.time()
    result = subprocess.run(
        [str(exe), "--export-images", str(set_path), str(images / "{card.number_text}.png")],
        capture_output=True, text=True, errors="replace", cwd=mse_dir,
    )
    output = (result.stdout + result.stderr).strip()
    if output:
        print(output[:3000])
    fresh = [p for p in images.glob("*.png") if p.stat().st_mtime >= started - 2]
    for exported, name in (renames or {}).items():
        (images / f"{exported}.png").replace(images / f"{name}.png")
    for name in mirrored:   # printed as a mirror image, like Bizarro
        flip(images / f"{name}.png")
        print(f"  mirrored {name}")
    for name, drawing in (overlays or {}).items():   # like Doop's alien writing
        overlay(images / f"{name}.png", drawing)
        print(f"  added {drawing.name} to {name}")
    print(f"  rendered {len(fresh)} images in {time.time() - started:.0f}s -> {images}")
    return len(fresh)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sets", nargs="*", help="set codes, e.g. DOR MSM")
    ap.add_argument("--all", action="store_true", help="every set we import")
    ap.add_argument("--cards", nargs="+", default=[], help="build one file from these card codes")
    ap.add_argument("--name", default="sampler", help="file name for --cards")
    ap.add_argument("--style", default="standard", help="MSE stylesheet (default: standard)")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--art", type=Path, default=DEFAULT_OUT / "art",
                    help="folder of <card code>.jpg pictures, made by match_art.ps1")
    ap.add_argument("--render", action="store_true", help="also export card images with MSE")
    ap.add_argument("--mse", help="folder holding magicseteditor.com (needed for --render)")
    args = ap.parse_args()
    if args.render and not args.mse:
        ap.error("--render needs --mse")

    cards = load_cards()
    known = {c["Set Code"] for c in cards}
    wanted = sorted(known) if args.all else [s.upper() for s in args.sets]
    for code in wanted:
        if code in EXCLUDED_SETS:
            ap.error(f"{code} is on the never-import list")
        if code not in known:
            ap.error(f"unknown set {code}")

    jobs = [(code, [c for c in cards if c["Set Code"] == code]) for code in wanted]
    if args.cards:
        by_code = {c["Card Code"]: c for c in cards}
        missing = [c for c in args.cards if c not in by_code]
        if missing:
            ap.error(f"unknown or excluded cards: {missing}")
        jobs.append((args.name, [by_code[c] for c in args.cards]))
    if not jobs:
        ap.error("name a set, or use --all or --cards")

    review, failed = [], False
    for name, chosen in jobs:
        path = args.out.resolve() / f"{name}.mse-set"
        title = chosen[0]["Card Set"] if name in known else name
        no_art = write_set(chosen, title, path, args.style, args.art)
        review += [(c["Card Code"], c["Name"], "; ".join(problems(c))) for c in chosen if problems(c)]
        print(f"{name}: {len(chosen)} cards, {len(chosen) - len(no_art)} with art -> {path}")
        if 0 < len(no_art) < len(chosen):
            print(f"  no art for: {' '.join(no_art)}")
        if args.render and render(path, args.mse, *finishing(chosen)) != len(chosen):
            print(f"  WARNING: expected {len(chosen)} images")
            failed = True

    with open(args.out / "review.csv", "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerows([("Card", "Name", "Check"), *review])
    print(f"{len(review)} cards to review -> {args.out / 'review.csv'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
