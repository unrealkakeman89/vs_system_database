"""Make MSE's card list show names, versions, stats and real card numbers for VS sets.

The VS template has three copies of every list field, for cards with up to three
parts, and gives all three the same column. MSE shows the last one, which is empty
on normal cards. Its # column is the card's place in a sort by team and name, not
the printed number. This hides the spare copies and puts "DOR-001" under #.
Only the list changes; cards are drawn as before.

MSE also remembers the columns in its settings file, and that beats the template,
so the same change is made there.

Close MSE first, then run from the repository root:
    python tools/mse/fix_card_list.py "C:/path/to/MSE"
The originals are kept as data/vs.mse-game/card_fields.bak and mse.config.bak in
the MSE folder. Copy them back to undo.
"""

import os
import re
import shutil
import sys
from pathlib import Path

SHOWN = "card list visible: true"
HIDE = {f"{name}{n}" for name in ("full name", "version full", "cost", "attack", "defence", "number") for n in (1, 2)}
HIDE.add("number")
NUMBER_COLUMN = ("card list visible: true", "card list column: 6", "card list width: 70",
                 "card list name: #", "card list alignment: right")


def fix(text):
    """Return the corrected card_fields text, or the same text if already fixed."""
    newline = "\r\n" if "\r\n" in text else "\n"
    blocks = re.split(r"(?m)^(?=card field:)", text)
    seen = set()
    for i, block in enumerate(blocks):
        match = re.search(r"(?m)^\tname: (.+?)\r?$", block)
        name = match.group(1).strip() if match else ""
        if name in HIDE:
            seen.add(name)
            blocks[i] = block.replace(SHOWN, "card list visible: false")
        elif name == "number text":
            seen.add(name)
            if SHOWN not in block:
                extra = "".join(f"\t{line}{newline}" for line in NUMBER_COLUMN)
                blocks[i] = block[:match.end()] + "\n" + extra + block[match.end() + 1:]
    missing = (HIDE | {"number text"}) - seen
    if missing:
        raise SystemExit(f"this is not the VS template I know; missing fields: {sorted(missing)}")
    return "".join(blocks)


def fix_saved_columns(text):
    """Make the same change to the columns MSE remembered for the vs game."""
    game = re.search(r"(?m)^\tvs:\r?\n(?:\t\t.*\n?)*", text)
    if not game:
        return text

    def entry(match):
        name, body = match.group(1).replace("_", " "), match.group(0)
        if name in HIDE:
            return body.replace("visible: true", "visible: false")
        if name == "number text" and "visible: false" in body:
            body = body.replace("visible: false", "visible: true")
            return re.sub(r"position: \d+", "position: 6", re.sub(r"width: \d+", "width: 70", body))
        return body

    fixed = re.sub(r"(?m)^\t\t\t(\w+):\r?\n(?:\t\t\t\t.*\n?)+", entry, game.group(0))
    return text[:game.start()] + fixed + text[game.end():]


def update(path, change, backup):
    old = path.read_bytes().decode("utf-8")
    new = change(old)
    if new == old:
        print(f"already fixed: {path}")
        return
    if not backup.exists():
        shutil.copy2(path, backup)
    path.write_bytes(new.encode("utf-8"))
    print(f"fixed {path}\n  backup: {backup}")


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    mse = Path(sys.argv[1])
    template = mse / "data" / "vs.mse-game" / "card_fields"
    update(template, fix, template.with_name("card_fields.bak"))
    settings = Path(os.environ["APPDATA"]) / "Magic Set Editor" / "mse.config"
    if settings.exists():
        update(settings, fix_saved_columns, mse / "mse.config.bak")


if __name__ == "__main__":
    main()
