"""Run with: python -m unittest discover tools/mse"""

import contextlib
import io
import re
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

import print_sheets as ps
import print_window as pw

CARDS = [{"Card Code": code, "Set Code": code[:3]} for code in ("DGL001", "DGL020", "MMK054")]


def tiny_png(path, color=2):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    channels = 3 if color == 2 else 4
    rows = (b"\0" + b"\x20" * 2 * channels) * 3
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 3, 8, color, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    return path


class ListTest(unittest.TestCase):
    def test_ways_to_write_a_card(self):
        for line, expected in {
            "4x Kyle Rayner - Last Green Lantern [DGL020]": ("DGL020", 4),   # docs/index.html deck text
            "4 DGL020": ("DGL020", 4),
            "dgl-20": ("DGL020", 1),
            "DGL020x3": ("DGL020", 3),
            "DGL020 x12": ("DGL020", 12),
            "2x Checkmate Safe House - Team-Up [DCR108v2]": ("DCR108v2", 2),
            "DCR108V2x3": ("DCR108v2", 3),
        }.items():
            self.assertEqual(ps.parse_line(line), expected, line)
        self.assertIsNone(ps.parse_line("  "))
        self.assertIsNone(ps.parse_line("# my deck"))
        with self.assertRaises(ValueError):
            ps.parse_line("4x Kyle Rayner")

    def test_numbers_that_differ_from_the_database(self):
        cards = [c for c in ps.build_sets.load_cards() if c["Set Code"] in ("DBM", "EHB")]
        named = {ps.plain(c["Name"] + c["Version"]): c["Card Code"] for c in cards}
        for old, card in ps.build_sets.RENUMBERED.items():   # a deck copied from the website
            self.assertEqual(ps.parse_line(f"2x {card['name']} [{old}]"), (named[ps.plain(card["name"])], 2))
        for card in cards:                                   # a deck made in our own window
            line = f"3x {card['Name']} - {card['Version']} [{card['Card Code']}]"
            self.assertEqual(ps.parse_line(line), (card["Card Code"], 3))
        self.assertEqual(ps.parse_line("DBM002"), ("DBM002", 1))

    def test_choose(self):
        self.assertEqual(ps.choose(["MMK054x2", "DGL"], CARDS), (["MMK054", "MMK054", "DGL001", "DGL020"], []))
        self.assertEqual(ps.choose(["DGL001", "ZZZ001"], CARDS), (["DGL001"], ["ZZZ001"]))

    def test_a_card_without_artwork_does_not_stop_the_others(self):
        pdf = mock.Mock(return_value=(Path(__file__), 1))
        with (mock.patch("sys.argv", ["print_sheets.py", "DGL"]), mock.patch.object(ps, "make_pdf", pdf),
              mock.patch.object(ps.build_sets, "load_cards", return_value=CARDS),
              mock.patch.object(ps, "without_art", return_value=["DGL020"]),
              contextlib.redirect_stdout(io.StringIO()) as said):
            ps.main()
        self.assertEqual(pdf.call_args.args[0], ["DGL001"])
        self.assertIn("left out, no artwork yet: DGL020", said.getvalue())

    def test_picking_cards_in_the_window(self):
        light = {"Card Code": "DGL198", "Name": "Light Armor", "Version": "Construct"}
        text = pw.change_copies("", light, 1)
        self.assertEqual(text, "1x Light Armor - Construct [DGL198]")
        text = pw.change_copies("# deck\n" + text + "\n2 MMK054", light, 1)
        self.assertEqual(text, "# deck\n2x Light Armor - Construct [DGL198]\n2 MMK054")
        self.assertEqual(pw.change_copies(text, light, -2), "# deck\n2 MMK054")
        self.assertEqual(pw.change_copies("half a line", light, 1), "half a line\n1x Light Armor - Construct [DGL198]")
        self.assertEqual(pw.change_copies("", light, -1), "")


class SettingsTest(unittest.TestCase):
    def test_only_the_export_size_changes(self):
        before = b"recent:\r\n\tfile: a\r\nstylesheet_settings:\r\n\tvs-old:\r\n\t\tcard_zoom: 1\r\nlast: b\r\n"
        after = ps.zoomed(before, ("standard", "standard-ea"), 3)
        self.assertTrue(after.startswith(b"recent:\r\n\tfile: a\r\nlast: b\r\nstylesheet_settings:\r\n"))
        self.assertEqual(after.count(b"card_zoom"), 2)
        self.assertIn(b"\tvs-standard-ea:\r\n", after)
        self.assertIn(b"card_zoom: 3", after)

    def test_settings_are_put_back(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "mse.config"
            config.write_bytes(b"mine")
            with self.assertRaises(RuntimeError), ps.larger_export(config=config):
                self.assertIn(b"card_zoom", config.read_bytes())
                raise RuntimeError
            self.assertEqual(config.read_bytes(), b"mine")

            # An earlier run was cut off before it could restore them.
            config.write_bytes(b"enlarged")
            config.with_name("mse.config.before-print").write_bytes(b"mine")
            with ps.larger_export(config=config):
                pass
            self.assertEqual(config.read_bytes(), b"mine")
            self.assertEqual([f.name for f in Path(folder).iterdir()], ["mse.config"])


class PageTest(unittest.TestCase):
    def test_nine_true_size_cards_fit_the_page(self):
        spots = ps.spots()
        self.assertEqual(len(spots), 9)
        self.assertAlmostEqual((spots[1][0] - spots[0][0]) / ps.MM, 63)
        self.assertAlmostEqual((spots[0][1] - spots[3][1]) / ps.MM, 88)
        left, bottom = spots[6]
        right, top = spots[2][0] + ps.CARD[0], spots[2][1] + ps.CARD[1]
        self.assertAlmostEqual(left, ps.PAGE[0] - right)
        self.assertAlmostEqual(bottom, ps.PAGE[1] - top)
        self.assertGreater(min(left, bottom) / ps.MM, 7)

    def test_white_lines_run_between_the_cards(self):
        margin, between = ps.guides().split("0.75 w 1 G\n")
        self.assertEqual((margin.count(" l S"), between.count(" l S")), (16, 4))
        spots = ps.spots()
        left, bottom = spots[6]
        right, top = spots[2][0] + ps.CARD[0], spots[2][1] + ps.CARD[1]
        lines = {tuple(map(float, re.findall(r"[\d.]+", line))) for line in between.splitlines()}
        wanted = [(spots[n][0], bottom, spots[n][0], top) for n in (1, 2)]
        wanted += [(left, spots[n][1], right, spots[n][1]) for n in (0, 3)]
        self.assertEqual(lines, {tuple(round(v, 3) for v in line) for line in wanted})

    def test_pdf(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            pictures = {code: tiny_png(folder / f"{code}.png") for code in ("DGL020", "MMK054")}
            pages = ps.write_pdf(pictures, ["DGL020"] * 9 + ["MMK054"], folder / "print" / "deck.pdf")
            data = (folder / "print" / "deck.pdf").read_bytes()
        self.assertEqual(pages, 2)
        self.assertEqual(data.count(b"/Subtype/Image"), 2)      # one picture however many copies
        self.assertEqual(data.count(b" Do Q"), 10)
        self.assertEqual(data.count(b"q 178.583 0 0 249.449"), 10)   # 63 x 88 mm
        table = int(re.search(rb"startxref\n(\d+)", data)[1])
        self.assertTrue(data[table:].startswith(b"xref"))
        for number, offset in enumerate(re.findall(rb"(\d{10}) 00000 n", data), 1):
            self.assertTrue(data[int(offset):].startswith(b"%d 0 obj" % number))

    def test_see_through_picture_is_refused(self):
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(ValueError):
            ps.read_png(tiny_png(Path(folder) / "a.png", color=6))


if __name__ == "__main__":
    unittest.main()
