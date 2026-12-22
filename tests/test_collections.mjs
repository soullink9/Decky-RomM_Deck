// Steam's collections, with a stand-in that behaves as Steam's own store does: games go in through
// AsDragDropCollection() (null for a dynamic collection), nothing is kept without Save(), and saving a new
// collection replaces one with the same name.
import { loadSource } from "./load_source.mjs";
globalThis.window = globalThis;
window.SP_REACT = {}; window.DFL = {};
let fails = 0; const check = (ok, m) => { console.log((ok ? "PASS " : "FAIL ") + m); if (!ok) fails++; };

const SHORTCUT = 1073741824;
const N64 = "Nintendo 64", WII = "Nintendo Wii", SWITCH = ["Nintendo Switch", "Nintendo Switch - Ryujinx"];
const places = { 1: [N64], 2: [WII], 3: SWITCH, 4: null, 5: [N64], 6: [N64], 7: [WII] };
const logs = [], asked = [];
window.__DECKY_SECRET_INTERNALS_DO_NOT_USE_OR_YOU_WILL_BE_FIRED_deckyLoaderAPIInit = { connect: () => ({ _version: 3,
  callable: (m) => async (...a) => {
    if (m === "log_collections") logs.push(a[0]);
    if (m === "card_collections") { asked.push(a[0].map((c) => c.app_id)); return a[0].map((c) => places[c.app_id]); }
    if (m === "card") return { name: "Game", exe: "/usr/bin/python3", start_dir: "/p", options: "x", collections: places[a[0]] };
    return null;
  } }) };
window.SteamClient = { Apps: {
  RegisterForAppDetails: (id, cb) => { setTimeout(() => cb({ strShortcutExe: `exe${id}` }), 1); return { unregister() {} }; },
  AddShortcut: async () => 7,
  SetShortcutName() {}, SetShortcutExe() {}, SetShortcutStartDir() {}, SetAppLaunchOptions() {},
} };

let stored, saves, refuse;
/** A collection as Steam has it: changes are in `pending` until Save(). */
function collection(name, ids = [], { id = `uc-${name}`, dynamic = false } = {}) {
  const c = {
    id, displayName: name, bIsDynamic: dynamic, apps: new Map(ids.map((i) => [i, {}])), pending: [],
    get allApps() { return [...this.apps.keys()].map((appid) => ({ appid })); },
    AsDragDropCollection() { return dynamic ? null : { AddApps: (apps) => this.pending.push(...apps.map((a) => a.appid)) }; },
    async Save() {
      saves++;
      await new Promise((r) => setTimeout(r, 5));
      if (refuse) return;
      this.pending.splice(0).forEach((i) => this.apps.set(i, {}));
      if (!stored.includes(this)) stored = [...stored.filter((o) => o.displayName !== name), this];
    },
  };
  return c;
}
/** Start over with these collections and cards. */
function steam(collections, cards) {
  stored = collections; saves = 0; refuse = false; logs.length = 0; asked.length = 0;
  window.appStore = {
    allApps: [...cards.map((appid) => ({ appid, app_type: SHORTCUT })), { appid: 440, app_type: 1 }],
    GetAppOverviewByAppID: (id) => window.appStore.allApps.find((a) => a.appid === id) || null,
  };
  window.collectionStore = {
    get userCollections() { return stored; },
    NewUnsavedCollection: (name, _filter, apps) => { const c = collection(name); c.pending.push(...apps.map((a) => a.appid)); return c; },
  };
}
const inside = (name) => stored.filter((c) => c.displayName === name).map((c) => [...c.apps.keys()].join());
const failure = (p) => p.then(() => "", (e) => e.message);

const C = await loadSource("collections.ts");

steam([collection(N64, [9])], [1, 9]);
check(await C.addToCollection(1, [N64]) === N64 && inside(N64)[0] === "9,1", `joins a collection you have, keeping what's in it: ${inside(N64)}`);
check(await C.addToCollection(9, [WII]) === WII && inside(WII)[0] === "9", "makes the collection when there is none");
steam([collection(SWITCH[1], [9])], [3, 9]);
check(await C.addToCollection(3, SWITCH) === SWITCH[1] && stored.length === 1, "uses the platform's second name when that's the one you have");

steam([collection("Mine", [])], [1, 5, 6]);
await Promise.all([1, 5, 6].map((id) => C.addToCollection(id, [N64])));
check(inside(N64).length === 1 && inside(N64)[0] === "1,5,6", `three downloads finishing together share one new collection: ${inside(N64)}`);

steam([collection(N64, [9], { dynamic: true })], [1, 9]);
let why = await failure(C.addToCollection(1, [N64]));
check(why.includes("dynamic") && inside(N64)[0] === "9" && saves === 0, `a dynamic collection with that name isn't replaced: ${why}`);
steam([collection(N64)], [1]); refuse = true;
why = await failure(C.addToCollection(1, [N64]));
check(why.includes("didn't add") && logs.length === 1, `Steam not taking the game is noticed and logged: ${why}`);
steam([], [1]); Object.defineProperty(window.collectionStore, "userCollections", { get: () => undefined });
why = await failure(C.addToCollection(1, [N64]));
check(why.includes("can't be reached") && saves === 0, `nothing is made while Steam can't say what you have: ${why}`);

// the check
steam([collection(N64, [9]), collection("Co-op", [2]), collection("Favorites", [1, 3], { id: "favorite" }),
  collection("All", [5], { dynamic: true })], [1, 2, 3, 4, 5, 9]);
const seen = [];
let r = await C.organize(1, (done, total) => seen.push(`${done}/${total}`));
check(asked[0].join() === "1,3,4,5", `looks only at cards in no collection (Favorites and dynamic ones don't count): ${asked[0]}`);
check(r.added === 3 && r.unknown === 1 && !r.problems.length && inside(N64)[0] === "9,1,5" && inside(SWITCH[0])[0] === "3",
  `each goes to its platform's collection: ${JSON.stringify(r)}`);
check(saves === 2 && inside("Co-op")[0] === "2" && !inside(WII).length, "one save per collection; a game you put somewhere yourself is left there");
check(seen.join() === "0/4,1/4,2/4,3/4", "says how far it's got");
r = await C.organize(1);
check(r.added === 0 && saves === 2 && asked[1].join() === "4", "running it again changes nothing");

steam([collection(N64, [9], { dynamic: true })], [1, 2]);
r = await C.organize(1);
check(r.added === 1 && r.problems.length === 1 && inside(WII)[0] === "2", `one collection failing doesn't stop the others: ${JSON.stringify(r)}`);

steam([], [1]);
const late = [collection(N64, [9])];
setTimeout(() => { stored = late; }, 500);
r = await C.organize(5);
check(inside(N64).length === 1 && inside(N64)[0] === "9,1", "waits for Steam to load your collections, so none is replaced");
steam([], [2]);
r = await C.organize(1);
check(r.added === 1 && inside(WII)[0] === "2", "works when you have no collections at all");

// a new card
const A = await loadSource("cards.ts");
steam([collection(WII, [2])], [2, 7]);
check((await A.addCard(7, true)).collection === WII && inside(WII)[0] === "2,7", "a download's card goes in its platform's collection");
steam([collection(WII, [2])], [2, 7]);
check(!(await A.addCard(7, false)).collection && inside(WII)[0] === "2", "...but not when that's switched off");
steam([collection(WII, [2])], [2, 7]); refuse = true;
check((await A.addCard(7, true)).problem.includes("didn't add"), "...and a failure is reported, not hidden");

console.log(`\n${fails} failures`);
process.exit(fails ? 1 : 0);
