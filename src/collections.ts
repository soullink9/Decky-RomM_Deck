// Steam collections: each game's card goes in its platform's collection ("Nintendo 64"), so the same game on
// two platforms is easy to tell apart. New cards go in as they're made; `organize` finds cards that aren't in
// any collection, whoever made them.
//
// Steam has no public way to do this: `collectionStore` is what its own library uses. Two things about it
// matter here. A collection takes games through AsDragDropCollection(), which gives null for a dynamic one
// (Steam fills those itself). And saving a new collection replaces one with the same name, so nothing is
// created before Steam has loaded the ones you have. Every change is read back, never assumed.
import { appDetails, SHORTCUT } from "./steamcards";
import { callable, sleep } from "./decky";

/** For each card, the names its platform's collection can have (null: not a game RomM Deck can place). */
const cardCollections = callable<[cards: { app_id: number; exe: string; options: string }[]], (string[] | null)[]>("card_collections");
const logCollections = callable<[text: string]>("log_collections");

/** What a check did: cards added, the collections they went in, cards it couldn't place, and what went wrong. */
export type Organized = { added: number; into: string[]; unknown: number; problems: string[] };

const w = window as any;
/** Steam's own lists, kept as collections too: being in one doesn't say what a game is. */
const BUILT_IN = ["favorite", "hidden", "uncategorized"];

/** The user's own collections, or null while Steam can't say. */
function userCollections(): any[] | null {
  const all = w.collectionStore?.userCollections;
  return all ? Array.from(all as Iterable<any>).filter((c) => c && !BUILT_IN.includes(c.id)) : null;
}

/** Where games are added to a collection; null for a dynamic one. */
const editable = (c: any) => (c.AsDragDropCollection ? c.AsDragDropCollection() : c);

const holds = (c: any, appId: number): boolean =>
  !!c.apps?.has?.(appId) || Array.from((c.allApps || []) as Iterable<any>).some((a) => a.appid === appId);

/** A card as Steam's library lists it; a new one takes a moment to show up. */
async function overview(appId: number) {
  for (let i = 0; i < 40; i++) {
    const app = w.appStore?.GetAppOverviewByAppID?.(appId);
    if (app) return app;
    await sleep(250);
  }
  throw new Error("Steam didn't list the new card");
}

/** The cards that collections called `name` don't hold, once Steam has had a moment to take them. */
async function missingFrom(name: string, apps: any[]) {
  let missing = apps;
  for (let i = 0; i < 12; i++) {
    const found = (userCollections() || []).filter((c) => c.displayName === name);
    missing = apps.filter((a) => !found.some((c) => holds(c, a.appid)));
    if (!missing.length) break;
    await sleep(250);
  }
  return missing;
}

/** Add cards to the first of `names` you already have, or to a new collection with the first name.
 * Returns the collection's name. */
async function add(names: string[], appIds: number[]): Promise<string> {
  const apps = await Promise.all(appIds.map(overview));
  const mine = userCollections();
  if (!mine) throw new Error("Steam's collections can't be reached");
  const existing = names.flatMap((n) => mine.filter((c) => c.displayName === n));
  let collection = existing.find((c) => editable(c));
  // (a new one with a dynamic collection's name would replace it)
  if (existing.length && !collection) throw new Error(`"${existing[0].displayName}" is a dynamic collection, which only Steam fills`);
  if (!collection) {
    collection = w.collectionStore.NewUnsavedCollection(names[0], undefined, apps);
    if (!collection) throw new Error(`Steam didn't make the collection "${names[0]}"`);
    await collection.Save();
  } else {
    editable(collection).AddApps(apps);
    await collection.Save();
  }
  const name = collection.displayName || names[0];
  if ((await missingFrom(name, apps)).length) throw new Error(`Steam didn't add the game to "${name}"`);
  return name;
}

// One change at a time: two downloads finishing together would otherwise each make the same new collection.
let last: Promise<unknown> = Promise.resolve();
/** Run `fn` after every change before it has finished. */
function inTurn<T>(fn: () => Promise<T>): Promise<T> {
  const result = last.then(fn);
  last = result.catch(() => {});
  return result;
}

/** Why something failed, in words. */
export const reason = (e: unknown) => (e instanceof Error ? e.message : String(e));

/** Put a new card in its platform's collection. Returns the collection's name; throws if Steam didn't take it. */
export const addToCollection = (appId: number, names: string[]) => inTurn(async () => {
  try {
    return await add(names, [appId]);
  } catch (e) {
    logCollections(`card ${appId} not added to ${names[0]}: ${reason(e)}`).catch(() => {});
    throw e;
  }
});

/** Has Steam loaded its library and your collections? Waits up to `tries` seconds for both. If there are still
 * no collections by then, you have none. */
async function loaded(tries: number) {
  for (let i = 0; i < tries; i++) {
    if (w.appStore?.allApps?.length && userCollections()?.length) return true;
    await sleep(1000);
  }
  return !!w.appStore?.allApps?.length && !!userCollections();
}

/** Put every game card that isn't in any collection into its platform's. A card that's already in one of your
 * collections is left alone, wherever you put it. `wait`: how many seconds to give Steam to load. */
export const organize = (wait = 10, progress: (done: number, total: number) => void = () => {}) =>
  inTurn(async (): Promise<Organized> => {
    if (!(await loaded(wait))) throw new Error("Steam's collections can't be reached");
    const mine = userCollections()!.filter((c) => !c.bIsDynamic && editable(c));
    const loose = w.appStore.allApps.filter((a: any) => a.app_type === SHORTCUT && !mine.some((c) => holds(c, a.appid)));
    const result: Organized = { added: 0, into: [], unknown: 0, problems: [] };
    if (!loose.length) return result;

    const cards = [];
    for (const [i, app] of loose.entries()) {
      progress(i, loose.length);
      const d = await appDetails(app.appid);
      cards.push({ app_id: app.appid, exe: d?.exe || "", options: d?.options || "" });
    }
    const places = await cardCollections(cards);

    const groups = new Map<string, { names: string[]; appIds: number[] }>();  // one save per collection
    for (const [i, names] of places.entries()) {
      if (!names) { result.unknown++; continue; }
      const group = groups.get(names[0]) || { names, appIds: [] };
      group.appIds.push(cards[i].app_id);
      groups.set(names[0], group);
    }
    for (const { names, appIds } of groups.values()) {
      try {
        result.into.push(await add(names, appIds));
        result.added += appIds.length;
      } catch (e) { result.problems.push(reason(e)); }
    }
    logCollections(`${loose.length} cards in no collection: ${result.added} added to ${result.into.join(", ") || "none"}, `
      + `${result.unknown} not known games${result.problems.map((p) => `; ${p}`).join("")}`).catch(() => {});
    return result;
  });
