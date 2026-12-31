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

const NO_NAME = "vs-system-deck";

/** The file for a deck with this name, without the characters Windows and phones don't allow. */
export function fileName(name) {
  const safe = String(name).replace(/[<>:"/\\|?*\p{Cc}]/gu, " ").replace(/\s+/g, " ")
    .replace(/\.txt\s*$/i, "").replace(/^[. ]+|[. ]+$/g, "");
  return (safe || NO_NAME) + ".txt";
}

/** The deck name in a file's name; browsers add " (1)" when they save the same name again. */
export function nameFromFile(file) {
  const name = file.replace(/\.txt$/i, "").replace(/\s*\(\d+\)$/, "").trim();
  return name === NO_NAME ? "" : name;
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

/** The card types, with the names the chart shows. */
export const TYPES = { "Character": "Characters", "Plot Twist": "Plot twists", "Location": "Locations", "Equipment": "Equipment" };

/** [{label, total, types: {type: cards}}] for cost 0 to 7, 8 and up, and cards without a cost. */
export function costCounts(entries) {
  const columns = [0, 1, 2, 3, 4, 5, 6, 7, "8+", "None"].map(label =>
    ({ label: String(label), total: 0, types: Object.fromEntries(Object.keys(TYPES).map(type => [type, 0])) }));
  for (const { card, qty } of entries) {
    const cost = /^\d+$/.test(card.Cost ?? "") ? Number(card.Cost) : null;
    const column = columns[cost === null ? 9 : Math.min(cost, 8)];
    column.types[card.Type] += qty;
    column.total += qty;
  }
  return columns.filter(c => c.label !== "None" || c.total);
}

const HAND = 4, DRAWS = 2;

// The chance that none of `copies` cards are among `seen` cards from the top of `size`.
function missAll(copies, seen, size) {
  let chance = 1;
  for (let n = 0; n < seen; n++) chance *= Math.max(0, size - copies - n) / (size - n);
  return chance;
}

/**
 * The chance of having drawn one of `copies` cards by a turn: four cards to start, two each
 * turn. With `mulligan`, a first hand without one goes to the bottom of the deck for a new one.
 */
export function drawChance(copies, turn, size, mulligan = false) {
  size = Math.max(size, MIN_CARDS);   // a deck being built counts as 60 cards, the rest something else
  const seen = Math.min(HAND + DRAWS * turn, size);
  if (!mulligan) return 1 - missAll(copies, seen, size);
  return 1 - missAll(copies, HAND, size) * missAll(copies, Math.min(seen, size - HAND), size - HAND);
}

/** [{cost, copies, plain, mulligan}]: characters of each cost, and the chance of one on that turn. */
export function turnChances(entries) {
  const size = entries.reduce((sum, e) => sum + e.qty, 0), copies = new Map([1, 2, 3, 4, 5, 6, 7].map(cost => [cost, 0]));
  for (const { card, qty } of entries) {
    const cost = Number(card.Cost);
    if (card.Type === "Character" && card.Cost && cost > 0) copies.set(cost, (copies.get(cost) || 0) + qty);
  }
  return [...copies].sort((a, b) => a[0] - b[0]).map(([cost, n]) =>
    ({ cost, copies: n, plain: drawChance(n, cost, size), mulligan: drawChance(n, cost, size, true) }));
}

/**
 * Returns card => the teams it is for. A character is for the teams it is on. Other cards are for
 * the teams their text names, and for the teams of a character it names ("Equip only to Batman"):
 * those that at least half of that character's cards are on.
 */
export function teamFinder(cards) {
  const characters = cards.filter(c => c.Type === "Character"), onTeams = c => c.Team ? c.Team.split(" / ") : [];
  const named = new Map();
  for (const card of characters) for (const name of card.Name.split(" ♦ ")) named.set(name, [...(named.get(name) || []), card]);
  const teams = new Map([...named].map(([name, own]) =>
    [name, [...new Set(own.flatMap(onTeams))].filter(team => own.filter(c => onTeams(c).includes(team)).length * 2 >= own.length)]));
  for (const team of characters.flatMap(onTeams)) teams.set(team, [team]);

  const escape = text => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const longestFirst = [...teams.keys()].sort((a, b) => b.length - a.length).map(escape).join("|");
  const names = new RegExp(`(?<![\\w-])(?:${longestFirst})(?![\\w-])`, "g");
  return card => {
    if (card.Type === "Character") return onTeams(card);
    // A card's own name says nothing, unless it is also the team: "Rann" gives "the Rann affiliation".
    const itself = new RegExp(escape(card.Name) + "(?! (?:team |character|affiliation))", "g");
    const text = `${card["Card Text"] ?? ""}\n${card["Current Text"] ?? ""}`.replace(itself, "");
    return [...new Set((text.match(names) || []).flatMap(name => teams.get(name)))];
  };
}

/** Cards that give teams each other's affiliation. Early sets print no "Team-Up" version. */
export const joinsTeams = card =>
  /team-up/i.test(card.Version ?? "") || /\bcrossover\b|\bboth (?:team )?affiliations\b|\bhave both of\b/i.test(card["Card Text"] ?? "");

/** {teams: [[team, characters]], noTeam, teamUps}; a character on two teams counts for both. */
export function teamCounts(entries) {
  const teams = new Map();
  let noTeam = 0, teamUps = 0;
  for (const { card, qty } of entries) {
    if (joinsTeams(card)) teamUps += qty;
    if (card.Type !== "Character") continue;
    if (!card.Team) noTeam += qty;
    else for (const team of card.Team.split(" / ")) teams.set(team, (teams.get(team) || 0) + qty);
  }
  return { teams: [...teams].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])), noTeam, teamUps };
}

/** How many characters have flight, range and concealed (optional ones included). */
export function abilityCounts(entries) {
  const counts = { characters: 0, flight: 0, range: 0, concealed: 0, optional: 0 };
  for (const { card, qty } of entries) {
    if (card.Type !== "Character") continue;
    counts.characters += qty;
    if (card.Flight === "Yes") counts.flight += qty;
    if (card.Range === "Yes") counts.range += qty;
    if (card.Concealed === "Yes" || card.Concealed === "Optional") counts.concealed += qty;
    if (card.Concealed === "Optional") counts.optional += qty;
  }
  return counts;
}
