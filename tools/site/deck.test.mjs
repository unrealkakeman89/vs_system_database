// Run from the repository root: node --test tools/site/deck.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { checkDeck, costCounts, plain, readList, title } from "../../docs/deck.js";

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
  const columns = costCounts(entries({ DGL040: 4, DWF195: 3, DWF021: 1 }));
  const at = label => columns.find(c => c.label === label);
  assert.deepEqual(at("3"), { label: "3", characters: 4, others: 0 });
  assert.deepEqual(at("2"), { label: "2", characters: 0, others: 3 });
  assert.deepEqual(at("None"), { label: "None", characters: 1, others: 0 });
  assert.equal(costCounts(entries({ DGL040: 1 })).some(c => c.label === "None"), false);
});
