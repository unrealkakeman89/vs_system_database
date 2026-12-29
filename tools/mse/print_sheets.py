"""Make a print-ready PDF: true-size cards, nine to a letter page, with cutting guides.

"Print Cards.cmd" in the repository root opens a window that does the same.

Examples (run from the repository root, with Magic Set Editor closed):
    python tools/mse/print_sheets.py DGL020 MMK054x4      these cards, four of the last
    python tools/mse/print_sheets.py DGL                  a whole set
    python tools/mse/print_sheets.py --list deck.txt      a deck copied from docs/index.html

A list has one card per line: "4x Kyle Rayner [DGL020]", "4 DGL020" or "DGL020".
Print the PDF at "Actual size" (100%), not "Fit to page".
"""

import argparse
import contextlib
import os
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import build_sets

MM = 72 / 25.4                    # PDF units in a millimetre
PAGE = (612, 792)                 # letter paper
CARD = (63 * MM, 88 * MM)
COLUMNS, ROWS = 3, 3
ZOOM = 3                          # MSE draws cards 500 pixels wide; 3 gives 600 dots per inch
CONFIG = Path(os.environ.get("APPDATA", "")) / "Magic Set Editor" / "mse.config"

ART = build_sets.DEFAULT_OUT / "art"

CODE = r"[A-Za-z]{3}-?\d{1,3}(?:v\d)?"   # DCR108v2: DCR108 with its second picture


def plain(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


def printed_code(code, line):
    """The website uses the database's numbers, which are not always the printed ones.

    "4x Batcomputer [DBM002]" is the card printed as DBM-011, while DBM002 alone, or
    with the name of the card printed as DBM-002, is that card.
    """
    moved = build_sets.RENUMBERED.get(code)
    return moved["printed"] if moved and plain(moved["name"]) in plain(line) else code


def parse_line(line):
    """'4x Kyle Rayner [DGL020]' -> ('DGL020', 4); None for a blank line or a # note."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    found = re.search(rf"\[({CODE})\]", line) or re.search(rf"\b({CODE})(?=\b|x\d)", line, re.I)
    if not found:
        raise ValueError(f"no card number in: {line}")
    code = found[1].upper().replace("-", "")
    count = re.match(r"(\d+)\s*x?\s", line, re.I) or re.search(r"(?:\s|(?<=\d))x\s*(\d+)$", line, re.I)
    number, version = re.fullmatch(r"(\d+)(.*)", code[3:]).groups()
    code = printed_code(code[:3] + number.zfill(3) + version.lower(), line)
    return code, int(count[1]) if count else 1


def choose(entries, cards):
    """Card codes in print order, repeated for each copy; and the codes we cannot make."""
    known = {c["Card Code"] for c in cards}
    sets = {c["Set Code"] for c in cards}
    wanted, unknown = [], []
    for entry in entries:
        if entry.strip().upper() in sets:
            wanted += [c["Card Code"] for c in cards if c["Set Code"] == entry.strip().upper()]
            continue
        parsed = parse_line(entry)
        if parsed is None:
            continue
        code, copies = parsed
        if code in known:
            wanted += [code] * copies
        else:
            unknown.append(code)
    return wanted, unknown


def without_art(codes):
    """Codes whose artwork is not done yet."""
    return [code for code in dict.fromkeys(codes) if not (ART / f"{code}.jpg").is_file()]


def zoomed(config, styles, zoom):
    """MSE's settings text with these styles exported at a larger size."""
    config = re.sub(rb"(?m)^stylesheet_settings:[^\n]*\n(?:\t[^\n]*(?:\n|\Z))*", b"", config)
    if config and not config.endswith(b"\n"):
        config += b"\r\n"
    return config + ("stylesheet_settings:\r\n" + "".join(
        f"\tvs-{style}:\r\n\t\tcard_zoom: {zoom}\r\n\t\tcard_normal_export: false\r\n"
        for style in styles)).encode()


@contextlib.contextmanager
def larger_export(styles=("standard", "standard-ea"), zoom=ZOOM, config=CONFIG):
    """MSE only takes the export size from its own settings, so change and restore them."""
    saved = config.with_name("mse.config.before-print")
    if saved.exists():            # an earlier run was cut off
        os.replace(saved, config)
    original = config.read_bytes()
    saved.write_bytes(original)
    try:
        config.write_bytes(zoomed(original, styles, zoom))
        yield
    finally:
        os.replace(saved, config)


def mse_is_open():
    tasks = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, errors="replace").stdout
    return "magicseteditor" in tasks.lower()


def find_mse():
    folders = [Path.home() / "Desktop" / "MSE", *Path.home().glob("OneDrive*/Desktop/MSE")]
    return next((f for f in folders if (f / "magicseteditor.com").is_file()), None)


def read_png(path):
    """Width, height and the compressed pixels, which a PDF can hold unchanged."""
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path} is not a PNG")
    width, height, bits, color, _, _, interlaced = struct.unpack(">IIBBBBB", data[16:29])
    if (bits, color, interlaced) != (8, 2, 0):
        raise ValueError(f"{path} is not a plain RGB picture")
    pixels, at = [], 8
    while at < len(data):
        size, kind = struct.unpack(">I4s", data[at:at + 8])
        if kind == b"IDAT":
            pixels.append(data[at + 8:at + 8 + size])
        at += size + 12
    return width, height, b"".join(pixels)


def spots():
    """Lower left corner of each card on the page, in reading order."""
    left = (PAGE[0] - COLUMNS * CARD[0]) / 2
    bottom = (PAGE[1] - ROWS * CARD[1]) / 2
    return [(left + column * CARD[0], bottom + (ROWS - 1 - row) * CARD[1])
            for row in range(ROWS) for column in range(COLUMNS)]


def guides():
    """Short lines in the margins, and white lines between the cards, that show where to cut.

    The cards touch black on black, and a strip cut from the middle of the sheet has
    no margin left, so without the white lines there is nothing to follow there.
    Thinner or gray ones can drown in the black ink.
    """
    left, bottom = spots()[-COLUMNS]
    right, top = left + COLUMNS * CARD[0], bottom + ROWS * CARD[1]
    near, far = 0.7 * MM, 4 * MM
    lines = []
    for column in range(COLUMNS + 1):
        x = left + column * CARD[0]
        lines += [(x, bottom - near, x, bottom - far), (x, top + near, x, top + far)]
    for row in range(ROWS + 1):
        y = bottom + row * CARD[1]
        lines += [(left - near, y, left - far, y), (right + near, y, right + far, y)]
    between = [(left + n * CARD[0], bottom, left + n * CARD[0], top) for n in range(1, COLUMNS)]
    between += [(left, bottom + n * CARD[1], right, bottom + n * CARD[1]) for n in range(1, ROWS)]
    draw = lambda lines: "".join("%.3f %.3f m %.3f %.3f l S\n" % line for line in lines)
    return "0.4 w 0 G\n" + draw(lines) + "0.75 w 1 G\n" + draw(between)


def write_pdf(pictures, order, path):
    """pictures: {code: png path}. order: codes in print order, repeated for copies."""
    objects = []

    def add(body, stream=None):
        if stream is not None:
            body = body[:-2] + b"/Length %d>>\nstream\n" % len(stream) + stream + b"\nendstream"
        objects.append(body)
        return len(objects)

    catalog, tree = add(b""), add(b"")      # filled in below
    font = add(b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>")
    images = {}
    for code in dict.fromkeys(order):       # each picture once, however many copies
        width, height, pixels = read_png(pictures[code])
        images[code] = add(
            b"<</Type/XObject/Subtype/Image/Width %d/Height %d/ColorSpace/DeviceRGB/BitsPerComponent 8"
            b"/Filter/FlateDecode/DecodeParms<</Predictor 15/Colors 3/BitsPerComponent 8/Columns %d>>>>"
            % (width, height, width), pixels)

    per_page = COLUMNS * ROWS
    sheets = [order[n:n + per_page] for n in range(0, len(order), per_page)]
    pages = []
    for number, sheet in enumerate(sheets, 1):
        draw = "".join(f"q {CARD[0]:.3f} 0 0 {CARD[1]:.3f} {x:.3f} {y:.3f} cm /{code} Do Q\n"
                       for code, (x, y) in zip(sheet, spots()))
        note = f"Print at Actual size - 100%. Each card is 63 x 88 mm. Page {number} of {len(sheets)}"
        draw += guides() + f"BT /F 7 Tf 0 1 -1 0 {6.5 * MM:.3f} {PAGE[1] / 2 - 115:.3f} Tm ({note}) Tj ET\n"
        content = add(b"<<>>", draw.encode("ascii"))
        used = "".join(f"/{code} {images[code]} 0 R" for code in dict.fromkeys(sheet))
        pages.append(add(f"<</Type/Page/Parent {tree} 0 R/MediaBox[0 0 {PAGE[0]} {PAGE[1]}]/Contents {content} 0 R"
                         f"/Resources<</Font<</F {font} 0 R>>/XObject<<{used}>>>>>>".encode()))
    # Asks the viewer not to shrink the page; Adobe Reader obeys, others may not.
    objects[catalog - 1] = f"<</Type/Catalog/Pages {tree} 0 R/ViewerPreferences<</PrintScaling/None>>>>".encode()
    kids = " ".join(f"{page} 0 R" for page in pages)
    objects[tree - 1] = f"<</Type/Pages/Count {len(pages)}/Kids[{kids}]>>".encode()

    path.parent.mkdir(parents=True, exist_ok=True)
    offsets = []
    with open(path, "wb") as out:
        out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        for number, body in enumerate(objects, 1):
            offsets.append(out.tell())
            out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
        start = out.tell()
        out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
        out.writelines(b"%010d 00000 n \n" % offset for offset in offsets)
        out.write(b"trailer\n<</Size %d/Root %d 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, catalog, start))
    return len(sheets)


def make_pdf(order, cards, name, mse=None):
    """Draw the cards with MSE and write the PDF. ValueError says what the user has to fix."""
    if not order:
        raise ValueError("there are no cards in the list")
    if no_art := without_art(order):
        raise ValueError(f"these have no artwork yet: {' '.join(no_art)}")
    mse = mse or find_mse()
    if not mse:
        raise ValueError("cannot find the Magic Set Editor folder")
    if mse_is_open():
        raise ValueError("close Magic Set Editor first")

    chosen = [c for c in cards if c["Card Code"] in set(order)]
    path = build_sets.DEFAULT_OUT / "print" / f"{name}.pdf"
    with tempfile.TemporaryDirectory() as folder:
        made = Path(folder) / "print.mse-set"
        build_sets.write_set(chosen, "Print", made, "standard", ART)
        with larger_export():
            build_sets.render(made, mse, *build_sets.finishing(chosen))
        pictures = {c["Card Code"]: made.parent / "print-images" / f"{build_sets.picture_name(c)}.png"
                    for c in chosen}
        missing = [code for code, picture in pictures.items() if not picture.is_file()]
        if missing:
            raise ValueError(f"Magic Set Editor did not draw: {' '.join(missing)}")
        try:
            pages = write_pdf(pictures, order, path)
        except PermissionError:
            raise ValueError(f"{path.name} is open in another program; close it or use another name") from None
    return path, pages


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cards", nargs="*", help="card numbers such as DGL020 or DGL020x4, or a set such as DGL")
    ap.add_argument("--list", type=Path, help="text file with one card per line")
    ap.add_argument("--name", help="name of the PDF (default: the list's name, or 'cards')")
    ap.add_argument("--mse", type=Path, help="Magic Set Editor folder (default: MSE on the desktop)")
    args = ap.parse_args()

    cards = build_sets.load_cards()
    entries = list(args.cards)
    if args.list:
        entries += args.list.read_text(encoding="utf-8-sig").splitlines()
    try:
        order, unknown = choose(entries, cards)
        if unknown:
            raise ValueError(f"not a card we make: {', '.join(unknown)}")
        if (unfinished := set(without_art(order))) and unfinished != set(order):
            order = [code for code in order if code not in unfinished]
            print(f"left out, no artwork yet: {' '.join(sorted(unfinished))}")
        path, pages = make_pdf(order, cards, args.name or (args.list.stem if args.list else "cards"), args.mse)
    except ValueError as problem:
        ap.error(str(problem))
    print(f"{len(order)} cards on {pages} pages, {path.stat().st_size / 1e6:.0f} MB -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
