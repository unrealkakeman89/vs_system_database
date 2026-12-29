// Deck logic without any page code, so tools/site/deck.test.mjs can test it.

export const MIN_CARDS = 60, MAX_COPIES = 4;
const MAX_LINE = 999;
const CODE = "[A-Za-z]{3}-?\\d{1,3}(?:v\\d)?";

export const plain = text =>
  String(text ?? "").normalize("NFKD").toLowerCase().replace(/[^a-z0-9]/g, "");

export const title = card => [card.Name, card.Version].filter(Boolean).join(" — ");

// "4x", "4 " or "4x" at the end; everything else is the card.
function splitCount(line) {
  const front = line.match(/^(\d+)\s*[x×]?\s+(.+)$/i) || line.match(/^(\d+)[x×](.+)$/i);
  if (front) return [Number(front[1]), front[2]];
  const back = line.match(/^(.*?)(?:\s+|(?<=\d))[x×]\s*(\d+)$/i);
  return back ? [Number(back[2]), back[1]] : [1, line];
}

function tidyCode(text) {
  const [, set, number, version] = text.replace("-", "").match(/^(.{3})(\d+)(.*)$/);
  return set.toUpperCase() + number.padStart(3, "0") + version.toLowerCase();
}

/**
 * Read a list such as "4x Batcomputer [DBM011]", "4 DBM-011" or "4 Batcomputer".
 * `moved` holds cards whose number on the earlier site was not the printed one.
 * Returns {deck: Map(code -> copies), problems: [{line, why}]}.
 */
export function readList(text, cards, moved = {}) {
  const byCode = new Map(cards.map(c => [c["Card Code"], c]));
  const byName = new Map();
  const remember = (key, card) => {
    if (!byName.has(key)) byName.set(key, []);
    byName.get(key).push(card);
  };
  for (const card of cards) {
    remember(plain(title(card)), card);
    if (card.Version) remember(plain(card.Name), card);
  }
  const deck = new Map(), problems = [];

  const findByName = name => {
    const found = byName.get(plain(name)) || [];
    const different = new Set(found.map(c => plain(title(c))));
    if (different.size > 1) return { why: `${different.size} cards have this name; add the version or card number` };
    return found.length ? { card: found[0] } : { why: "no card found" };
  };

  for (const raw of String(text).split(/\r?\n/)) {
    const line = raw.replace(/^\uFEFF/, "").trim();
    if (!line || line.startsWith("#") || line.startsWith("//")) continue;
    let [count, rest] = splitCount(line), found;
    const code = rest.match(new RegExp(`\\[(${CODE})\\]`)) || rest.match(new RegExp(`(?:^|\\s)(${CODE})(?=\\s|$)`, "i"));
    if (code) {
      let key = tidyCode(code[1]);
      if (moved[key] && plain(rest).includes(moved[key].name)) key = moved[key].now;
      found = byCode.has(key) ? { card: byCode.get(key) } : { why: `${key} is not on this site` };
    }
    if (!found?.card) {
      const named = findByName(rest.replace(/\[[^\]]*\]/g, ""));
      if (named.card || !found) found = named;
    }
    if (!found.card) {   // a name may itself start with a number
      const whole = findByName(line);
      if (whole.card) { found = whole; count = 1; }
    }
    if (!found.card) problems.push({ line, why: found.why });
    else if (count < 1 || count > MAX_LINE) problems.push({ line, why: "check the number of copies" });
    else {
      const key = found.card["Card Code"];
      deck.set(key, (deck.get(key) || 0) + count);
    }
  }
  return { deck, problems };
}

/** Warnings for a deck given as [{card, qty}]; empty when it follows the rules. */
export function checkDeck(entries) {
  const total = entries.reduce((sum, e) => sum + e.qty, 0), warnings = [];
  if (!total) return warnings;
  if (total < MIN_CARDS) warnings.push(`${total} of at least ${MIN_CARDS} cards: ${MIN_CARDS - total} more needed.`);

  const copies = new Map();   // the rule counts name and version, whatever set they are from
  for (const { card, qty } of entries) {
    if (card.Version === "Army") continue;
    const key = title(card).toLowerCase(), seen = copies.get(key) || { name: title(card), qty: 0 };
    seen.qty += qty;
    copies.set(key, seen);
  }
  for (const { name, qty } of copies.values())
    if (qty > MAX_COPIES) warnings.push(`${qty} copies of ${name}: the limit is ${MAX_COPIES}.`);

  for (const { card } of entries)
    if (card.Banned === "Yes") warnings.push(`${title(card)} is banned.`);
  return warnings;
}

/** [{label, characters, others}] for cost 0 to 7, 8 and up, and cards without a cost. */
export function costCounts(entries) {
  const columns = [0, 1, 2, 3, 4, 5, 6, 7, "8+", "None"].map(label => ({ label: String(label), characters: 0, others: 0 }));
  for (const { card, qty } of entries) {
    const cost = /^\d+$/.test(card.Cost ?? "") ? Number(card.Cost) : null;
    const column = columns[cost === null ? 9 : Math.min(cost, 8)];
    column[card.Type === "Character" ? "characters" : "others"] += qty;
  }
  return columns.filter(c => c.label !== "None" || c.characters + c.others);
}
