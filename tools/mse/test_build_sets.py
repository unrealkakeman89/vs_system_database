"""Run from the repository root: python -m unittest discover tools/mse"""

import tempfile
import unittest
import zipfile
from pathlib import Path

import build_sets as b


class SplitName(unittest.TestCase):
    def check(self, raw, expected, version=""):
        self.assertEqual(b.split_name({"Name": raw, "Version": version}), expected)

    def test_shapes_found_in_the_database(self):
        self.check("Bat-Signal", ("Bat-Signal", "", ""))
        self.check("Batman - Caped Crusader", ("Batman", "", "Caped Crusader"))
        self.check("Barbara Gordon <> Oracle - Information Network",
                   ("Barbara Gordon", "Oracle", "Information Network"))
        self.check("Zabu -Constant Companion", ("Zabu", "", "Constant Companion"))
        self.check("Ego Gem - Unique - Infinity Gem", ("Ego Gem", "", "Unique • Infinity Gem"))
        self.check("Barbara Gordon <> Oracle", ("Barbara Gordon", "Oracle", "Bird of Prey"), "Bird of Prey")


class SplitTeams(unittest.TestCase):
    def test_teams(self):
        for team, expected in [("Teen Titans", ("Teen Titans", "")), ("X-Men/Avengers", ("X-Men", "Avengers")),
                               ("Unaffiliated", ("", ""))]:
            self.assertEqual(b.split_teams({"Type": "Character", "Team": team}), expected)
        self.assertEqual(b.split_teams({"Type": "Location", "Team": ""}), ("Location", ""))


class RuleText(unittest.TestCase):
    def lines(self, text, concealed="N"):
        return b.rule_lines({"Card Text": text, "Concealed": concealed, "Type": "Character"})

    def test_keyword_only_lines_are_bold(self):
        self.assertEqual(self.lines("Loyalty|Draw a card."), ["<b>Loyalty</b>", "Draw a card."])
        self.assertEqual(self.lines("Unique, Concealed-Optional."), ["<b>Unique, Concealed—Optional</b>"])

    def test_csv_quotes_are_undone(self):
        self.assertEqual(self.lines('"It has ""Activate >>> Draw a card."""'),
                         ['It has "Activate >>> Draw a card."'])

    def test_cost_after_activate_is_lower_case(self):
        self.assertEqual(self.lines("Activate, Discard a card >>> Draw a card."),
                         ["Activate, discard a card >>> Draw a card."])
        self.assertEqual(self.lines("Activate, KO Genosha >>> Draw two cards."),
                         ["Activate, KO Genosha >>> Draw two cards."])

    def test_boost_is_bold_up_to_the_colon(self):
        self.assertEqual(self.lines("Boost 4: When Cloak comes into play, draw a card."),
                         ["<b>Boost 4:</b> When Cloak comes into play, draw a card."])
        self.assertEqual(self.lines("Boost—Discard a card: When Spot enters play, draw a card."),
                         ["<b>Boost</b>—Discard a card: When Spot enters play, draw a card."])

    def test_keyword_shares_the_line_in_sets_that_print_it_so(self):
        def lines(text, **extra):
            return b.rule_lines({"Card Text": text, "Concealed": "N", "Set Code": "MSM", **extra})
        self.assertEqual(lines("Evasion|Draw a card.|Lose 1."), ["<b>Evasion.</b> Draw a card.", "Lose 1."])
        self.assertEqual(lines("Evasion|Boost 1: Draw a card."), ["<b>Evasion.</b>", "<b>Boost 1:</b> Draw a card."])
        self.assertEqual(lines("Evasion|Draw a card.", **{"Keyword Line": "Y"}), ["<b>Evasion.</b>", "Draw a card."])
        self.assertEqual(lines("Loyalty. Evasion|Cosmic: Draw a card."), ["<b>Loyalty. Evasion.</b>", "Cosmic: Draw a card."])

    def test_concealed_icon_becomes_a_keyword(self):
        self.assertEqual(self.lines("Shift|Draw a card.", "Y"), ["<b>Concealed, Shift</b>", "Draw a card."])
        self.assertEqual(self.lines("Draw a card.", "O"), ["<b>Concealed—Optional</b>", "Draw a card."])

    def test_concealed_text_beats_a_wrong_column(self):
        self.assertEqual(b.concealment({"Card Text": "Concealed, Substitute.|Draw.", "Concealed": "N"}), "Y")
        self.assertEqual(b.concealment({"Card Text": "Concealed cards are nice.", "Concealed": "N"}), "N")


class WholeDatabase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cards = b.load_cards()

    def test_excluded_sets_and_planets_are_gone(self):
        self.assertEqual(len(self.cards), 3718)
        self.assertFalse(b.EXCLUDED_SETS & {c["Set Code"] for c in self.cards})
        self.assertNotIn("Planet", {c["Type"] for c in self.cards})

    def test_every_card_converts(self):
        for card in self.cards:
            with self.subTest(card["Card Code"]):
                block = b.card_block(card, "2026-01-01 00:00:00")
                self.assertTrue(block.startswith("card:\n"))
                # Every line must stay indented or MSE reads it as a new section.
                self.assertTrue(all(l.startswith("\t") for l in block.splitlines()[1:]))

    def test_trademark_follows_the_printed_card(self):
        by_code = {c["Card Code"]: c for c in self.cards}
        for code, name in [("MOR109", "Doom Guards™"), ("MOR171", "Random Punks"), ("DOR001", "Alfred Pennyworth")]:
            self.assertIn(f"\tname: {name}\n", b.card_block(by_code[code], "2026-01-01 00:00:00"))

    def test_trademark_position_with_an_identity(self):
        by_code = {c["Card Code"]: c for c in self.cards}
        diamond = "<sep> <sym>•</sym> </sep>"
        for code, name in [("MAV083", f"Beetle™{diamond}Mach 1"), ("MAV006", f"Dane Whitman{diamond}Black Knight™")]:
            self.assertIn(f"\tfull name: {name}\n", b.card_block(by_code[code], "2026-01-01 00:00:00"))

    def test_avengers_text_matches_print(self):
        lines = {c["Card Code"]: b.rule_lines(c) for c in self.cards if c["Set Code"] == "MAV"}
        self.assertEqual(lines["MAV049"][0], "<b>Loyalty, Reservist, Willpower 4</b>")
        self.assertIn("each reservist card you revealed", lines["MAV002"][1])
        self.assertIn('+2 ATK" this turn.', lines["MAV201"][0])
        self.assertTrue(lines["MAV208"][2].startswith("<b>Boost X:</b>"))

    def test_marvel_knights_keywords_match_print(self):
        lines = {c["Card Code"]: b.rule_lines(c) for c in self.cards if c["Set Code"] == "MMK"}
        self.assertEqual(lines["MMK054"], ["<b>Loyalty.</b>", "<b>Concealed.</b>", "<b>Invulnerability.</b>"])
        self.assertTrue(lines["MMK009"][0].startswith("<b>Loyalty.</b> At the start"))
        self.assertEqual(lines["MMK007"][0], "<b>Loyalty.</b>")
        self.assertEqual(lines["MMK006"][0], "<b>Concealed.</b> (This character comes into play in the hidden area.)")

    def test_text_the_database_cut_off_is_reported(self):
        long_text = "Whenever a character you control becomes stunned, draw a card. " * 4
        self.assertTrue(b.looks_cut_off(long_text + "At the start of the"))
        self.assertFalse(b.looks_cut_off(long_text))
        for keyword in ("Cosmic ", "Cosmic—Surge"):   # a keyword line has no period
            self.assertFalse(b.looks_cut_off(long_text + "|" + keyword))
        self.assertFalse([c["Card Code"] for c in self.cards if "card text is cut off" in b.problems(c)])

    def test_green_lantern_keywords_get_their_own_line(self):
        lines = {c["Card Code"]: b.rule_lines(c) for c in self.cards if c["Set Code"] == "DGL"}
        self.assertEqual(lines["DGL022"][0], "<b>Concealed</b> (This character comes into play in the hidden area.)")
        self.assertEqual(lines["DGL022"][1], "<b>Willpower 2</b>")
        self.assertTrue(lines["DGL022"][2].startswith("Pay 2 endurance"))
        self.assertEqual(lines["DGL078"][:2], ["<b>Concealed—Optional</b>", "<b>Willpower 3</b>"])
        self.assertEqual(lines["DGL004"][1], "Boodikka gets +X ATK while attacking, where X is her willpower.")
        self.assertFalse(b.OWN_LINE_KEYWORD_SETS & b.INLINE_KEYWORD_SETS)

    def test_upright_word_in_flavor_text(self):
        card = next(c for c in self.cards if c["Card Code"] == "DGL184")
        self.assertEqual(b.flavor_lines(card), ["Sometimes you have to think <font:Eurostile-Medium>under</font> the box."])
        self.assertEqual(b.flavor_lines({"Flavor Text": "this guy _hasn't_ been on?"}),
                         ["this guy <font:Eurostile-Medium>hasn't</font> been on?"])

    def test_shouted_flavor_text_is_large_and_bold(self):
        self.assertEqual(b.flavor_lines({"Flavor Text": '*"SHAZAM!"*'}),
                         ['<font:Eurostile-Medium><b><i><size:18>"SHAZAM!"</size></i></b></font>'])

    def test_number_sign_survives_mse(self):
        card = {c["Card Code"]: c for c in b.load_cards()}["DJL059"]
        self.assertIn("\tname: Rocket Red <font:Georgia>#</font>4\n", b.card_block(card, "2026-01-01 00:00:00"))
        self.assertIn("Rocket Red ＃4 gets +1 DEF", b.rule_lines(card)[0])

    def test_justice_league_matches_print(self):
        by_code = {c["Card Code"]: c for c in b.load_cards()}
        self.assertEqual(b.split_teams(by_code["DJL047"]), ("JLI", "Shadowpact"))
        self.assertEqual(by_code["DJL028"]["Type"], "Location")
        self.assertIn("Boost 2: When Fire comes into play", by_code["DJL048"]["Card Text"])

    def test_x_men_matches_print(self):
        by_code = {c["Card Code"]: c for c in self.cards}
        self.assertIn("have target opponent lose 5 endurance", by_code["MXM132"]["Card Text"])
        self.assertIn("face-down reservist resources", by_code["MXM083"]["Card Text"])
        block = b.card_block(by_code["MXM096"], "2026-01-01 00:00:00")
        self.assertIn("Mutant<sep> - </sep>Physical", block)

    def test_name_made_of_keywords_stays_plain(self):
        # MSE bolds "Phase" and "Shift"; CARDNAME prints the name without that.
        phase_shift = next(c for c in self.cards if c["Card Code"] == "MXM172")
        self.assertIn("CARDNAME has the Energy trait", b.rule_lines(phase_shift)[1])

    def test_flavor_text_reaches_the_card(self):
        by_code = {c["Card Code"]: c for c in self.cards}
        block = b.card_block(by_code["DOR026"], "2026-01-01 00:00:00")
        self.assertIn('\tflavor text: "He\'ll be here."\n', block)
        block = b.card_block(by_code["MOR107"], "2026-01-01 00:00:00")
        self.assertIn('\tflavor text:\n\t\t"He\'s the one man I called friend."\n\t\t–Dr. Doom\n', block)
        self.assertIn("\tflavor text: \n", b.card_block(by_code["DOR001"], "2026-01-01 00:00:00"))

    def test_every_overlay_belongs_to_a_card(self):
        codes = {c["Card Code"] for c in self.cards}
        names = [p.stem for p in b.OVERLAYS.glob("*.png")]
        self.assertIn("MMK054", names)
        self.assertEqual([n for n in names if n not in codes], [])

    def test_each_card_gets_its_own_picture(self):
        cards = [c for c in self.cards if c["Card Code"] in ("DOR001", "DOR002", "DOR003")]
        with tempfile.TemporaryDirectory() as tmp:
            art = Path(tmp)
            (art / "DOR001.jpg").write_bytes(b"one")
            (art / "DOR003.jpg").write_bytes(b"three")
            path = art / "out" / "x.mse-set"
            self.assertEqual(b.write_set(cards, "x", path, "standard", art), ["DOR002"])
            got = {}
            with zipfile.ZipFile(path) as z:
                for block in z.read("set").decode("utf-8-sig").split("card:\n")[1:]:
                    pairs = [line.strip().split(": ", 1) for line in block.splitlines() if ": " in line]
                    values = {p[0]: p[1] for p in pairs if len(p) == 2}
                    image = values.get("image")
                    got[values["number text"]] = z.read(image) if image else None
        self.assertEqual(got, {"DOR-001": b"one", "DOR-002": None, "DOR-003": b"three"})

    def test_number_sign_and_legacy(self):
        cards = {c["Card Code"]: c for c in self.cards}
        self.assertIn("version: ME AM BIZARRO ＃1\n", b.card_block(cards["DCR122"], "now"))
        self.assertIn("name: Rocket Red <font:Georgia>#</font>4", b.card_block(cards["DJL059"], "now"))
        self.assertNotIn("Legacy", " ".join(b.rule_lines(cards["DCR039"])))

    def test_worlds_finest_prints_paired_stats_with_spaces(self):
        cards = {c["Card Code"]: c for c in self.cards}
        # With spaces that MSE cannot break the line at.
        self.assertIn(f"gets +2{b.NO_BREAK}/{b.NO_BREAK}+2.", b.rule_lines(cards["DWF159"])[-1])
        self.assertIn("+2/+2", " ".join(b.rule_lines(cards["MTU024"])))

    def test_worlds_finest_bold_words(self):
        cards = {c["Card Code"]: c for c in self.cards}
        self.assertTrue(b.rule_lines(cards["DWF187"])[0].startswith("Ongoing: <b>Insanity</b>: Free"))
        # These two words are a name and plain text here, not keywords.
        self.assertNotIn("Shift", " ".join(b.rule_lines(cards["DWF100"])))
        self.assertNotIn("Unique", " ".join(b.rule_lines(cards["DWF195"])))

    def test_second_picture_of_a_card(self):
        both = [c for c in self.cards if c["Card Code"] in ("DCR108", "DCR108v2")]
        self.assertEqual([b.printed_number(c) for c in both], ["DCR-108", "DCR-108"])
        self.assertEqual(b.finishing(both)[2], {"DCR-108.1": "DCR-108v2"})
        self.assertEqual(b.finishing(both[1:])[2], {"DCR-108": "DCR-108v2"})
        self.assertEqual(b.finishing(both[:1])[2], {})

    def test_heralds_of_galactus_matches_print(self):
        cards = {c["Card Code"]: c for c in b.load_cards()}
        galactus = b.card_block(cards["MHG011"], "now")
        self.assertIn("\tstylesheet: standard-ea\n", galactus)
        self.assertIn("\tteam affiliation: Heralds of Galactus\n", galactus)
        self.assertNotIn("stylesheet", b.card_block(cards["MHG012"], "now"))
        self.assertIn("for each press card", b.card_block(cards["MHG045"], "now"))
        self.assertNotIn("each Press card", b.card_block(cards["MHG045"], "now"))

    def test_no_card_has_more_than_two_teams(self):
        self.assertLessEqual(max(c["Team"].count("/") for c in self.cards), 1)

    def test_batman_starter_deck_uses_printed_numbers(self):
        cards = [c for c in b.load_cards() if c["Set Code"] == "DBM"]
        self.assertEqual([c["Card Code"] for c in cards], [f"DBM{n:03}" for n in range(1, 29)])
        names = {c["Card Code"]: (c["Name"], c["Version"]) for c in cards}
        self.assertEqual(names["DBM002"], ("Batman", "Vengeance"))
        self.assertEqual(names["DBM011"], ("Batcomputer", ""))
        self.assertEqual([c["Card Code"] for c in cards if c.get("Style")], ["DBM003", "DBM019"])

    def test_extended_art_flavor_goes_in_the_rules_box(self):
        cards = {c["Card Code"]: c for c in b.load_cards()}
        doom = b.card_block(cards["MFF015"], "now")
        rules, flavor = doom.split("\trule text:")[1].split("\tflavor text:")
        self.assertIn("<i>\"He blames Reed for ruinin' his face.", rules)
        self.assertNotIn("He blames Reed", flavor)
        self.assertNotIn("The little guy", b.card_block(cards["MFF002"], "now").split("\tflavor text:")[0])
        self.assertIn("day .\u00a0.\u00a0. nothin's", b.card_block(cards["MFF012"], "now"))
        self.assertIn("\tname: Personal Nemesis\n", b.card_block(cards["MFF028"], "now"))


if __name__ == "__main__":
    unittest.main()
