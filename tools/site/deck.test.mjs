// Run from the repository root: node --test tools/site/deck.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { abilityCounts, checkDeck, costCounts, drawChance, fileName, joinsTeams, nameFromFile, plain, readList, teamCounts, teamFinder, title, turnChances, TYPES } from "../../docs/deck.js";

const { cards, moved } = JSON.parse(readFileSync(new URL("../../docs/cards.json", import.meta.url), "utf8"));
const byCode = new Map(cards.map(c => [c["Card Code"], c]));
const read = text => readList(text, cards, moved);
const entries = list => Object.entries(list).map(([code, qty]) => ({ card: byCode.get(code), qty }));

test("every card survives being saved and loaded again", () => {
  const text = cards.map((c, n) => `${n % 4 + 1}x ${title(c)} [${c["Card Code"]}]`).join("\n");
  const { deck, problems } = read(text);
  assert.deepEqual(problems, []);
  assert.equal(deck.size, cards.length);
  cards.forEach((c, n) => assert.equal(deck.get(c["Card Code"]), n % 4 + 1, c["Card Code"]));
});

test("lists from the earlier site keep their cards", () => {
  assert.equal(Object.keys(moved).length, 23);
  for (const [old, { now, name }] of Object.entries(moved)) {
    const card = byCode.get(now);
    assert.equal(plain(card.Name + (card.Version ?? "")), name);
    assert.deepEqual([...read(`2x ${title(card)} [${old}]`).deck], [[now, 2]]);
  }
});

test("other ways to write a line", () => {
  for (const line of ["4x Batcomputer [DBM011]", "4 DBM-011", "4xDBM011", "DBM011 x4", "dbm11x4", "4 Batcomputer", "4x batcomputer"])
    assert.deepEqual([...read(line).deck], [["DBM011", 4]], line);
  assert.deepEqual([...read("# my deck\r\n\r\n2 MOR206\r\n1 Overload\r\n").deck], [["MOR206", 3]]);
  assert.deepEqual([...read("3 Spider-Friends Unite").deck], []);
  assert.deepEqual([...read("1 DCR108v2").deck], [["DCR108v2", 1]]);
});

test("lines it cannot use are reported, not guessed", () => {
  const { deck, problems } = read("4 Batman\n2 MEV001\nnonsense\n0 DBM011\n9999 DBM011\n1 DBM011");
  assert.deepEqual([...deck], [["DBM011", 1]]);
  assert.deepEqual(problems.map(p => p.line), ["4 Batman", "2 MEV001", "nonsense", "0 DBM011", "9999 DBM011"]);
  assert.match(problems[0].why, /add the version/);
  assert.match(problems[1].why, /MEV001 is not on this site/);
});

test("the deck's name and its file", () => {
  for (const [name, file] of [["Gotham Knights", "Gotham Knights.txt"], ["X-Men: Go!", "X-Men Go!.txt"], ["Batman/Superman", "Batman Superman.txt"],
    ["  Who?  ", "Who.txt"], ["Avengers.txt", "Avengers.txt"], ["..\\..\\deck", "deck.txt"], ["Señor 蝙蝠", "Señor 蝙蝠.txt"],
    ["", "vs-system-deck.txt"], [" ?? ", "vs-system-deck.txt"]])
    assert.equal(fileName(name), file);
  for (const [file, name] of [["Gotham Knights.txt", "Gotham Knights"], ["Gotham Knights (2).txt", "Gotham Knights"], ["Who.TXT", "Who"],
    ["vs-system-deck.txt", ""], ["vs-system-deck (1).txt", ""]])
    assert.equal(nameFromFile(file), name);
});

test("deck checks", () => {
  assert.deepEqual(checkDeck([]), []);
  assert.deepEqual(checkDeck(entries({ DWF152: 4 })), ["4 of at least 60 cards: 56 more needed."]);
  const sixty = Object.fromEntries(cards.filter(c => c["Set Code"] === "DWF").slice(0, 15).map(c => [c["Card Code"], 4]));
  assert.deepEqual(checkDeck(entries(sixty)), []);
  assert.deepEqual(checkDeck(entries({ ...sixty, DGL116: 20 })), [], "Army cards have no limit");
  assert.deepEqual(checkDeck(entries({ ...sixty, EHB041: 5 })).length, 1, "a version that only ends in Army has one");
  assert.deepEqual(checkDeck(entries({ ...sixty, MFF009: 3, MOR059: 2 })), ["5 copies of She-Hulk — Green Jeans: the limit is 4."]);
  assert.deepEqual(checkDeck(entries({ ...sixty, MOR206: 1 })), ["Overload is banned."]);
});

test("cost counts", () => {
  const columns = costCounts(entries({ DGL040: 4, DWF195: 3, DWF204: 2, MXM111: 4, DWF021: 1 }));
  const at = label => columns.find(c => c.label === label);
  const types = (...n) => Object.fromEntries(Object.keys(TYPES).map((type, i) => [type, n[i]]));
  assert.deepEqual(at("0"), { label: "0", total: 4, types: types(0, 0, 0, 4) });
  assert.deepEqual(at("2"), { label: "2", total: 3, types: types(0, 3, 0, 0) });
  assert.deepEqual(at("3"), { label: "3", total: 6, types: types(4, 0, 2, 0) });
  assert.deepEqual(at("None"), { label: "None", total: 1, types: types(1, 0, 0, 0) });
  assert.equal(costCounts(entries({ DGL040: 1 })).some(c => c.label === "None"), false);
});

test("every card has a type the chart knows", () => {
  assert.deepEqual([...new Set(cards.map(c => c.Type))].sort(), Object.keys(TYPES).sort());
});

test("draw chances agree with dealt hands", () => {
  let seed = 7;
  const random = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
  const shuffled = size => {
    const deck = Array.from({ length: size }, (_, n) => n);
    for (let n = size - 1; n; n--) { const m = Math.floor(random() * (n + 1)); [deck[n], deck[m]] = [deck[m], deck[n]]; }
    return deck;
  };
  const games = 40000;
  for (const [copies, turn] of [[4, 4], [8, 3], [6, 7]]) {
    let without = 0, withOne = 0;
    for (let n = 0; n < games; n++) {
      let deck = shuffled(60);
      const got = seen => deck.slice(0, seen).some(card => card < copies);
      if (got(4 + 2 * turn)) without++;
      if (!got(4)) deck = [...deck.slice(4), ...deck.slice(0, 4)];
      if (got(4 + 2 * turn)) withOne++;
    }
    assert.ok(Math.abs(without / games - drawChance(copies, turn, 60)) < 0.012);
    assert.ok(Math.abs(withOne / games - drawChance(copies, turn, 60, true)) < 0.012);
  }
  assert.equal(drawChance(0, 5, 60, true), 0);
  assert.equal(drawChance(60, 1, 60), 1);
  assert.equal(drawChance(4, 40, 60, true), 1);
  assert.equal(drawChance(4, 3, 4), drawChance(4, 3, 60), "a deck being built counts as 60 cards");
});

test("a character for each turn", () => {
  const rows = turnChances(entries({ DGL040: 4, DWF021: 1, DWF195: 3 }));   // cost 3, no cost, a plot twist
  assert.deepEqual(rows.map(r => [r.cost, r.copies]), [[1, 0], [2, 0], [3, 4], [4, 0], [5, 0], [6, 0], [7, 0]]);
  assert.equal(Math.round(rows[2].plain * 100), 53);
});

test("the teams a card is for", () => {
  const teams = teamFinder(cards), of = code => teams(byCode.get(code)).sort();
  for (const [code, ...expected] of [
    ["DWF053", "Arkham Inmates", "Gotham Knights"],      // a character: its own teams
    ["DGL143", "Team Superman"], ["MAV183", "Kang Council"],
    ["MOR071", "Fantastic Four"], ["MSM116", "Fantastic Four"], ["DWF054", "Gotham Knights"], ["MAV035", "Avengers"],
    ["DWF199", "Gotham Knights", "Team Superman"], ["MTU071", "Marvel Defenders", "Marvel Knights"], ["MOR127", "Doom"],
    ["DCR195", "Rann"], ["MHG210", "Negative Zone"], ["DCR031", "JSA"],
    ["MOR158"], ["DJL181"], ["MAV191"], ["MXM111"],      // only their own name, or no team
  ]) assert.deepEqual(of(code), expected, code);
});

test("cards that join teams", () => {
  const early = ["DGL201", "DGL203", "DLS172", "DOR159", "DOR162", "DOR165", "DSM156", "DSM162", "MHG203", "MMK037",
    "MMK188", "MMK189", "MMK190", "MMK212", "MOR182", "MOR195", "MOR199", "MOR201", "MOR219"];
  const found = cards.filter(c => joinsTeams(c) && !(c.Version ?? "").includes("Team-Up")).map(c => c["Card Code"]);
  assert.deepEqual(found.sort(), early);
});

test("team and ability counts", () => {
  const deck = entries({ DWF053: 4, DWF039: 2, MOR199: 3, DGL172: 1, DWF048: 2 });
  assert.deepEqual(teamCounts(deck), { teams: [["Gotham Knights", 8], ["Arkham Inmates", 4]], noTeam: 1, teamUps: 3 });
  const has = abilityCounts(deck);
  assert.equal(has.characters, 9);
  assert.ok(has.range >= 4 && has.concealed >= 2 && has.optional === 2);
});
