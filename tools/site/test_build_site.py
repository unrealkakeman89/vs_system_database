"""Run from the repository root: python -m unittest discover -s tools/site -p "test_*.py" """

import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import build_site as s  # noqa: E402

sys.path.insert(0, str(s.ROOT / "tools" / "mse"))
import print_sheets  # noqa: E402


class SiteData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cards = s.site_data()["cards"]
        cls.by_code = {c["Card Code"]: c for c in cls.cards}

    def test_published_file_is_current(self):
        published = json.loads((s.DOCS / "cards.json").read_text(encoding="utf-8"))
        self.assertEqual(published, s.site_data())

    def test_the_18_sets(self):
        self.assertEqual((len(self.cards), len(self.by_code)), (3059, 3059))
        self.assertEqual(len({c["Set Code"] for c in self.cards}), 18)

    def test_corrections_reach_the_site(self):
        self.assertEqual(self.by_code["DBM011"]["Name"], "Batcomputer")
        self.assertEqual(self.by_code["EHB004"]["Version"], "Little Boy")
        self.assertIn("Alison Blaire", {c["Version"] for c in self.cards if c["Name"] == "Dazzler"})
        self.assertEqual(sum("Flavor Text" in c for c in self.cards), 2070)
        self.assertNotIn("Unaffiliated", {c.get("Team") for c in self.cards})

    def test_no_markup_is_left(self):
        for card in self.cards:
            text = " ".join(card.values())
            self.assertIsNone(re.search(r"[<>|\x01\u200b-\u200d＃’“”™]|</", text), card["Card Code"])

    def test_every_picture_and_scan_exists(self):
        for card in self.cards:
            code = card["Card Code"]
            self.assertEqual("Picture" in card, code != "DCR108v2", code)
            if "Picture" in card:
                self.assertTrue((s.DOCS / card["Picture"]).is_file(), code)
            self.assertEqual("Scan" in card, code not in ("DCR108v2", "DCR181"), code)
            if "Scan" in card:
                self.assertTrue((s.ROOT / s.SCANS / card["Scan"]).is_file(), code)

    def test_the_print_tool_reads_the_sites_lists(self):
        for card in self.cards:
            title = " — ".join(filter(None, [card["Name"], card.get("Version")]))
            self.assertEqual(print_sheets.parse_line(f"3x {title} [{card['Card Code']}]"), (card["Card Code"], 3))


if __name__ == "__main__":
    unittest.main()
