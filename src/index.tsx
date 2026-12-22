// The Quick Access Menu panel, and the plugin's entry point (the default export at the bottom).
//
// Every button calls a method of the Python Plugin class in main.py through `api` below. The panel
// is a small set of pages (home, a list of platforms or collections, a list of games, one game),
// switched with `go(page)`; Decky rebuilds the panel each time the menu opens, so the current page
// is kept in a module variable (`lastPage`) to reopen where you were.
import {
  React, useState, useEffect, useRef, PanelSection, PanelSectionRow, ButtonItem, TextField, ToggleField, Field, DropdownItem,
  staticClasses, Navigation, callable, addEventListener, removeEventListener, toast, useQuickAccessVisible, definePlugin,
} from "./decky";
import { addCard, removeCard, takeOver, takeOverAll, repairCards, cardIsGame, cardExists, playCard } from "./cards";
import { organize, type Organized } from "./collections";
import { allowedLink } from "./links";
import { currentGame } from "./current";
import { Icon, Label, Cover, GameRow, Status, ago, duration, GREEN, AMBER, GREY } from "./ui";
import { start as startSteamPages, refresh as refreshSteamPages, setEnabled as showOnSteamPages } from "./steampage";

// The shapes the backend's methods return (see main.py), as the panel uses them.
/** A platform or collection to browse ("kind" says which, and for collections, smart or regular). */
type Collection = { kind: string; id: number; name: string; count: number };
/** A game in a list. */
type Rom = { id: number; name: string; platform: string; installed: boolean; cover?: string };
/** A game's own page: everything the panel shows about it, including its controller preset. */
type Game = Rom & {
  platform_id: number; size_mb: number; playable: boolean; app_id: number | null; downloading: number | null;
  extras: number; extras_on_pc: number; extras_dir: string; partial_bytes: number;
  syncs: boolean; saves: { ok: boolean; at: number; error: string } | null;
  about: { developers: string[]; release_date: number | null };
  preset: { platform: string; label: string; about: string; motion: boolean; on: boolean; calibrated: boolean; last: string } | null;
  progress: Progress;
  played: { last: number; seconds: number; sessions: number } | null;  // play time on this PC
  free_mb: number | null; fits: boolean;  // (not on this PC yet) free space where it would go, and whether it fits
  running: boolean;
  offline: string;  // why RomM couldn't be asked about it, when this is only what's kept on this PC ("" = RomM answered)
};
/** What RomM keeps about you and a game (RomM's own fields; rating 0 = not rated). */
type Progress = { status: string | null; backlogged: boolean; now_playing: boolean; rating: number; completion: number; last_played: number };
/** A game on the storage page: the space it takes and when it was last played here. */
type StoredGame = Rom & { size_mb: number; last_played: number; played_s: number; running: boolean };
/** A drive games download to. */
type Drive = { label: string; path: string; free_mb: number; total_mb: number };
/** Where the panel is: each page remembers the one to go back to. A list also remembers the row you
 * opened from it (`focus`), to return to that row. */
type Page =
  | { page: "home" }
  | { page: "pick"; kind: "platforms" | "collections"; focus?: string }
  | { page: "list"; title: string; kind: string; id: number | string; back: Page; focus?: number }
  | { page: "game"; id: number; back: Page; playing?: boolean; appId?: number; auto?: boolean }
  | { page: "storage"; back: Page; need?: { name: string; mb: number } };
/** What a backend method returns when it failed. */
type Err = { error: string };
/** A download in progress, as the home page lists it. */
type Download = { id: number; name: string; percent: number };
type GamePageView = Extract<Page, { page: "game" }>;
/** A save sync's outcome: files sent up and down, saves from other emulators left alone, files on RomM. */
type SavesResult = { ok: boolean; error?: string; up?: number; down?: number; other?: string[]; on_romm?: number };

/** The backend's methods (main.py), typed. Names match the Python methods. */
const api = {
  status: callable<[], { connected: boolean; url: string }>("status"),
  connect: callable<[url: string, code: string], { ok: boolean; error?: string; version?: string; warning?: string }>("connect"),
  disconnect: callable("disconnect"),
  collections: callable<[], Collection[] | Err>("collections"),
  platforms: callable<[], Collection[] | Err>("platforms"),
  roms: callable<[kind: string, key: number | string], Rom[] | Err>("roms"),
  installed: callable<[], Rom[]>("installed"),
  scan: callable<[], { found: number; relinked: string[]; lost: string[] } | Err>("scan"),
  game: callable<[id: number], Game | Err>("game"),
  download: callable<[id: number, name: string]>("download"),
  cancelDownload: callable<[id: number], boolean>("cancel_download"),
  discardPartial: callable<[id: number]>("discard_partial"),
  downloads: callable<[], Download[]>("downloads"),
  uninstall: callable<[id: number], { ok: boolean; error?: string; app_id?: number | null; deleted?: string[]; kept?: string[] }>("uninstall"),
  bios: callable<[platformId: number], { ok: boolean; count: number } | Err>("bios"),
  downloadExtras: callable<[id: number, name: string]>("download_extras"),
  setPreset: callable<[platform: string, on: boolean], { ok: boolean; error?: string }>("set_preset"),
  calibrateMotion: callable<[], { ok: boolean; error?: string }>("calibrate_motion"),
  options: callable<[], {
    steam_pages: boolean; collections: boolean; switch_extras_dir: string; switch_extras_dir_from_ryujinx: boolean;
    send_play_time: boolean; play_time: { waiting: number; error: string; sent_at: number };
  }>("options"),
  setProgress: callable<[id: number, field: string, value: string | number | boolean | null], { ok: boolean; error?: string; progress?: Progress }>("set_progress"),
  drives: callable<[], Drive[]>("drives"),
  storage: callable<[], { drives: Drive[]; games: StoredGame[] }>("storage"),
  setOption: callable<[key: string, value: string | boolean]>("set_option"),
  syncSaves: callable<[id?: number], { done: number; failed: string[] }>("sync_saves"),
  gameSaves: callable<[id: number, mode: "sync" | "push" | "pull"], SavesResult>("game_saves"),
  autoloadStatus: callable<[], string[]>("autoload_status"),
  autoloadOff: callable<[], string[]>("autoload_off"),
  summary: callable<[], { on_pc: number; platforms?: number; collections?: number }>("summary"),
};

/** The game page's save buttons: [backend mode, label, description, icon]. */
const SAVE_BUTTONS: ["sync" | "push" | "pull", string, string, "sync" | "up" | "down"][] = [
  ["sync", "Sync", "Newest copy wins, here or on RomM", "sync"],
  ["push", "Push to RomM", "This PC's saves replace RomM's", "up"],
  ["pull", "Pull from RomM", "RomM's saves replace this PC's", "down"],
];

/** "On this PC · 23" */
const counted = (label: string, n?: number) => (n === undefined ? label : `${label} · ${n}`);

/** The "Back" button at the top of every page but home. */
function Back({ go }: { go: () => void }) {
  return <PanelSectionRow><ButtonItem layout="below" onClick={go}><Label icon="back">Back</Label></ButtonItem></PanelSectionRow>;
}

/** Did the backend answer with an error ({ error: "..." }) instead of data? */
const isErr = (x: any): x is Err => x && typeof x === "object" && "error" in x;

/** What a backend method answered, with a call that failed altogether turned into an { error } too, so a
 * page always has something to show instead of "Loading…" for good. */
const orError = <T,>(request: Promise<T | Err>): Promise<T | Err> =>
  request.catch((e: unknown) => ({ error: `The plugin's background part didn't answer (${e})` }));

/** Why a page couldn't load, and a button to try again. */
function LoadProblem({ error, retry }: { error: string; retry: () => Promise<unknown> }) {
  const [trying, setTrying] = useState(false);
  return (
    <>
      <PanelSectionRow><Field description={error} /></PanelSectionRow>
      <PanelSectionRow>
        <ButtonItem layout="below" disabled={trying} onClick={async () => { setTrying(true); await retry(); setTrying(false); }}>
          <Label icon="sync">{trying ? "Trying…" : "Try again"}</Label>
        </ButtonItem>
      </PanelSectionRow>
    </>
  );
}

// The lists shown last, so going back to one shows it at once (it's then refreshed quietly)
const KEEP_LISTS = 6;
const keptLists = new Map<string, any[]>();
/** Remember a list, dropping the oldest when there are more than KEEP_LISTS. */
function keepList(key: string, items: any[]) {
  keptLists.delete(key);
  keptLists.set(key, items);
  if (keptLists.size > KEEP_LISTS) keptLists.delete(keptLists.keys().next().value!);
}

/** Back on a list: scroll to the row you opened from it and put the controller on it. Returns the ref for
 * that row. `ready`: the list's rows are there. */
function useReturnToRow(ready: boolean) {
  const row = useRef(null as HTMLDivElement | null);
  const returned = useRef(false);
  useEffect(() => {
    if (!ready || returned.current) return;
    returned.current = true;  // once: a later refresh of the list mustn't move you
    // after Steam has placed its own focus on the new page
    const timer = setTimeout(() => {
      row.current?.scrollIntoView({ block: "center" });
      row.current?.querySelector<HTMLElement>("button, [tabindex]")?.focus();
    }, 100);
    return () => clearTimeout(timer);
  }, [ready]);
  return row;
}

/** A dangerous button's two-press confirmation: the first press arms it, and it disarms by itself
 * after 5 seconds, so a stray second press much later can't delete anything. */
function useConfirm(): [boolean, (on: boolean) => void] {
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!armed) return;
    const timer = setTimeout(() => setArmed(false), 5000);
    return () => clearTimeout(timer);
  }, [armed]);
  return [armed, setArmed];
}

// ---------- pages ----------

/** First run (or after Disconnect): the RomM address and a pairing code or token. */
function Setup({ onDone }: { onDone: () => void }) {
  const [url, setUrl] = useState("");
  const [code, setCode] = useState("");
  const [msg, setMsg] = useState("");
  /** Pair with RomM (the backend exchanges a code for a token, then tests it). */
  const connect = async () => {
    setMsg("Connecting…");
    const r = await api.connect(url, code);
    setCode("");  // a code works once and a token shouldn't linger on screen: either way, it's done with
    if (r.ok) {
      if (r.warning) toast("Connected to RomM", r.warning);  // a version RomM Deck hasn't been tested with
      onDone();
    } else setMsg(r.error || "Couldn't connect");
  };
  return (
    <PanelSection title="Connect to RomM">
      <PanelSectionRow>
        <TextField label="RomM address" description="e.g. https://romm.example.com" value={url}
          onChange={(e: any) => setUrl(e.target.value)} />
      </PanelSectionRow>
      <PanelSectionRow>
        <TextField label="Pairing code or token"
          description="RomM web: Settings > Client API Tokens > Pair device. Codes expire after 60 seconds."
          value={code} onChange={(e: any) => setCode(e.target.value)} />
      </PanelSectionRow>
      <PanelSectionRow>
        <ButtonItem layout="below" onClick={connect} disabled={!url || !code}>Connect</ButtonItem>
      </PanelSectionRow>
      {msg && <PanelSectionRow><Field description={msg} /></PanelSectionRow>}
    </PanelSection>
  );
}

/** The home page: downloads in progress, ways into the library, and settings. */
function Home({ go, url, onDisconnect }: { go: (p: Page) => void; url: string; onDisconnect: () => void }) {
  const [search, setSearch] = useState("");
  const [syncing, setSyncing] = useState(false);
  const [counts, setCounts] = useState({} as { on_pc?: number; platforms?: number; collections?: number });
  useEffect(() => { api.summary().then(setCounts).catch(() => {}); }, []);
  const home: Page = { page: "home" };

  /** Sync every downloaded game's saves, then say how it went. */
  const syncAll = async () => {
    setSyncing(true);
    const r = await api.syncSaves();
    setSyncing(false);
    toast("RomM saves", r.failed.length ? `${r.failed.length} failed: ${r.failed[0]}` : `Synced ${r.done} games`);
  };

  return (
    <>
      <Downloads go={go} back={home} />
      <PanelSection title="Library">
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={() => go({ page: "list", title: "On this PC", kind: "installed", id: 0, back: home })}>
            <Label icon="pc">{counted("On this PC", counts.on_pc)}</Label>
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={() => go({ page: "pick", kind: "platforms" })}>
            <Label icon="grid">{counted("Platforms", counts.platforms)}</Label>
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={() => go({ page: "pick", kind: "collections" })}>
            <Label icon="stack">{counted("Collections", counts.collections)}</Label>
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <TextField label="Search RomM" value={search} onChange={(e: any) => setSearch(e.target.value)} />
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={!search.trim()}
            onClick={() => go({ page: "list", title: `"${search.trim()}"`, kind: "search", id: search.trim(), back: home })}>
            <Label icon="search">Search</Label>
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
      <PanelSection title="Saves">
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={syncAll} disabled={syncing}>
            <Label icon="sync">{syncing ? "Syncing…" : "Sync all saves now"}</Label>
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
      <StorageSection go={go} back={home} />
      <AutoloadSection />
      <PanelSection title="RomM">
        <PlayTimeSwitch />
        <PanelSectionRow><Field label="Server" description={url} /></PanelSectionRow>
        <DisconnectButton onDisconnect={onDisconnect} />
      </PanelSection>
    </>
  );
}

/** Forget the RomM server and token, after a second press (pairing again needs a new code). */
function DisconnectButton({ onDisconnect }: { onDisconnect: () => void }) {
  const [confirm, setConfirm] = useConfirm();
  /** Disconnect, and drop the lists kept from that server. */
  const disconnect = async () => {
    setConfirm(false);
    await api.disconnect();
    keptLists.clear();
    onDisconnect();
  };
  return (
    <PanelSectionRow>
      <ButtonItem layout="below" onClick={() => (confirm ? disconnect() : setConfirm(true))}
        description={confirm ? "You'll need a new pairing code to connect again. Your games and saves stay." : undefined}>
        <Label icon="power">{confirm ? "Press again to disconnect" : "Disconnect"}</Label>
      </ButtonItem>
    </PanelSectionRow>
  );
}

/** The folder Switch updates and DLC download into (Ryujinx's own, if it has one set). */
function ExtrasFolder() {
  const [dir, setDir] = useState("");
  const [fromRyujinx, setFromRyujinx] = useState(false);
  const [saved, setSaved] = useState("");
  useEffect(() => {
    api.options().then((o: { switch_extras_dir: string; switch_extras_dir_from_ryujinx: boolean }) => {
      setDir(o.switch_extras_dir); setSaved(o.switch_extras_dir); setFromRyujinx(o.switch_extras_dir_from_ryujinx);
    });
  }, []);
  return (
    <>
      <PanelSectionRow>
        <TextField label="Switch updates & DLC folder" value={dir} onChange={(e: any) => setDir(e.target.value)}
          description={fromRyujinx && dir === saved ? "Found in Ryujinx's settings (a folder it loads updates and DLC from)"
            : "Switch updates and DLC download here, not into roms/switch"} />
      </PanelSectionRow>
      {dir !== saved && (
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={async () => { await api.setOption("switch_extras_dir", dir); setSaved(dir); setFromRyujinx(false); }}>
            <Label icon="folder">Save folder</Label>
          </ButtonItem>
        </PanelSectionRow>
      )}
    </>
  );
}

/** The off switch for everything RomM Deck shows on Steam's game pages (src/steampage.tsx). */
function SteamPagesSwitch() {
  const [on, setOn] = useState(null as boolean | null);
  useEffect(() => { api.options().then((o) => setOn(o.steam_pages !== false)).catch(() => setOn(true)); }, []);
  return (
    <PanelSectionRow>
      <ToggleField label={<Label icon="open">RomM details on Steam game pages</Label>} checked={!!on} disabled={on === null}
        description="Description, developer, release date, rating and everything else RomM knows, on the Steam page of games with a RomM Deck card"
        onChange={async (v: boolean) => { setOn(v); showOnSteamPages(v); await api.setOption("steam_pages", v); }} />
    </PanelSectionRow>
  );
}

/** Takes over every existing Steam card RomM knows the game of, so it syncs saves (src/cards.ts). */
function CardsButton() {
  const [state, setState] = useState("");
  /** Check every non-Steam card, showing how far it's got. */
  const go = async () => {
    setState("Starting…");
    const n = await takeOverAll((done, total) => setState(`Checking card ${done + 1} of ${total}…`));
    setState("");
    if (n) refreshSteamPages();  // their Steam pages get RomM's details
    toast("Steam cards", n ? `${n} cards now sync saves automatically` : "No more cards to change");
  };
  return (
    <PanelSectionRow>
      <ButtonItem layout="below" disabled={!!state} onClick={go}
        description={state || "Makes your existing cards (EmuDeck's) pull saves before you play and push them after. Names, artwork and playtime stay."}>
        <Label icon="card">Sync saves on all my Steam cards</Label>
      </ButtonItem>
    </PanelSectionRow>
  );
}

/** What a check of Steam's collections did, for a popup. */
function organizedText(r: Organized): string {
  return [
    r.added ? `${r.added} ${r.added === 1 ? "game" : "games"} added to ${r.into.join(", ")}` : "",
    r.problems.join(". "),
  ].filter(Boolean).join(". ") || "Every game is already in a collection";
}

/** Should cards go in their platform's collection by themselves? (On unless it's been switched off.) */
const collecting = () => api.options().then((o) => o.collections !== false).catch(() => true);

/** Keeping games in their platform's Steam collection: the switch, and a check to run now (src/collections.ts). */
function CollectionsSettings() {
  const [on, setOn] = useState(null as boolean | null);
  const [state, setState] = useState("");
  useEffect(() => { collecting().then(setOn); }, []);
  /** Check every card, showing how far it's got, and say what was done. */
  const check = async () => {
    setState("Checking…");
    try {
      const r = await organize(10, (done, total) => setState(`Checking card ${done + 1} of ${total}…`));
      const others = r.unknown ? `. ${r.unknown} other non-Steam ${r.unknown === 1 ? "card isn't a game" : "cards aren't games"} it knows` : "";
      toast("Steam collections", organizedText(r) + others);
    } catch (e) {
      toast("Steam collections", `Couldn't check: ${e instanceof Error ? e.message : e}`);
    }
    setState("");
  };
  return (
    <>
      <PanelSectionRow>
        <ToggleField label={<Label icon="stack">Keep games in collections</Label>} checked={!!on} disabled={on === null}
          description="Downloads, and any game that isn't in a Steam collection yet, go in their platform's collection. Games you've put in one yourself stay where they are."
          onChange={async (v: boolean) => { setOn(v); await api.setOption("collections", v); }} />
      </PanelSectionRow>
      <PanelSectionRow>
        <ButtonItem layout="below" disabled={!!state} onClick={check}
          description={state || "Finds games that aren't in any collection, EmuDeck's too, and adds them now"}>
          <Label icon="search">Check for games without a collection</Label>
        </ButtonItem>
      </PanelSectionRow>
    </>
  );
}

/** "Steam cards & emulators": the settings that change things outside the plugin. */
function AutoloadSection() {
  const [on, setOn] = useState(null as string[] | null);
  useEffect(() => { api.autoloadStatus().then(setOn); }, []);
  /** Turn auto-load off everywhere, then check again. */
  const turnOff = async () => {
    const changed = await api.autoloadOff();
    toast("Auto-load states", changed.length ? `Turned off in ${changed.join(", ")}` : "Already off");
    setOn(await api.autoloadStatus());
  };
  return (
    <PanelSection title="Steam cards & emulators">
      <SteamPagesSwitch />
      <CollectionsSettings />
      <CardsButton />
      <ExtrasFolder />
      <PanelSectionRow>
        <ButtonItem layout="below" disabled={!on || on.length === 0} onClick={turnOff}
          description={autoloadSummary(on)}>
          <Label icon="block">Turn off auto-load states</Label>
        </ButtonItem>
      </PanelSectionRow>
    </PanelSection>
  );
}

/** A list of RomM's platforms or collections; each opens its games. */
function Pick({ view, go }: { view: Extract<Page, { page: "pick" }>; go: (p: Page) => void }) {
  const [items, setItems] = useState((keptLists.get(view.kind) ?? null) as Collection[] | Err | null);
  /** (Re)load the list. A failed refresh leaves a list that's already showing alone. */
  const load = async () => {
    const answer = await orError(view.kind === "platforms" ? api.platforms() : api.collections());
    if (!isErr(answer)) keepList(view.kind, answer);
    else if (keptLists.has(view.kind)) return;
    setItems(answer);
  };
  useEffect(() => { load(); }, [view.kind]);
  const returnTo = useReturnToRow(Array.isArray(items));
  const title = view.kind === "platforms" ? "Platforms" : "Collections";

  return (
    <PanelSection title={title}>
      <Back go={() => go({ page: "home" })} />
      {items === null && <PanelSectionRow><Field description="Loading…" /></PanelSectionRow>}
      {isErr(items) && <LoadProblem error={items.error} retry={load} />}
      {Array.isArray(items) && items.length === 0 && (
        <PanelSectionRow><Field description={`No ${title.toLowerCase()} in RomM yet`} /></PanelSectionRow>
      )}
      {Array.isArray(items) && items.map((c) => (
        <PanelSectionRow key={`${c.kind}-${c.id}`}>
          <div ref={view.focus === `${c.kind}-${c.id}` ? returnTo : undefined}>
          <ButtonItem layout="below" onClick={() => go({ page: "list", title: c.name, kind: c.kind, id: c.id,
            back: { ...view, focus: `${c.kind}-${c.id}` } })}>
            <span style={{ display: "flex", alignItems: "center", gap: "10px", width: "100%", textAlign: "left" }}>
              <Icon name={view.kind === "platforms" ? "grid" : "stack"} />
              <span style={{ flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{c.name}</span>
              <span style={{ fontSize: "12px", opacity: 0.6 }}>{c.count}{c.kind === "smart" ? " · smart" : ""}</span>
            </span>
          </ButtonItem>
          </div>
        </PanelSectionRow>
      ))}
    </PanelSection>
  );
}

/** Remove several games one by one, exactly as from each game's own page: saves synced, checked on RomM,
 * then deleted. One that can't be (a save didn't reach RomM, it's running...) is skipped and stays on the PC.
 * `step` shows how far it's got; a popup says how it went. */
async function removeGames(list: { id: number; name: string }[], step: (text: string) => void) {
  const removed: string[] = [], kept: string[] = [];
  for (const [i, g] of list.entries()) {
    step(`Removing ${i + 1} of ${list.length}: ${g.name}…`);
    const r = await api.uninstall(g.id).catch((e: unknown) => ({ ok: false, error: String(e) } as any));
    if (r.ok) { removeCard(r.app_id ?? null); removed.push(g.name); }
    else kept.push(`${g.name} (${r.error || "unknown problem"})`);
  }
  step("");
  toast("Removed from this PC", [
    removed.length ? `${removed.length} removed, saves safe on RomM` : "",
    kept.length ? `Not removed: ${kept.join("; ")}` : "",
  ].filter(Boolean).join(". "));
}

/** A list of games (a platform, a collection, a search, or what's on this PC), with removing
 * several at once on the "On this PC" list. */
function List({ view, go }: { view: Extract<Page, { page: "list" }>; go: (p: Page) => void }) {
  const key = `${view.kind}:${view.id}`;
  const [roms, setRoms] = useState((keptLists.get(key) ?? null) as Rom[] | Err | null);
  const [scanning, setScanning] = useState(false);
  const [choosing, setChoosing] = useState(false);       // picking games to remove
  const [chosen, setChosen] = useState([] as number[]);
  const [confirm, setConfirm] = useConfirm();
  const [removing, setRemoving] = useState("");           // "Removing 2 of 5: …"
  /** (Re)load the list from the backend. A failed refresh leaves a list that's already showing alone. */
  const load = async () => {
    const answer = await orError(view.kind === "installed" ? api.installed() : api.roms(view.kind, view.id));
    if (!isErr(answer)) keepList(key, answer);
    else if (keptLists.has(key)) return;
    setRoms(answer);
  };
  useEffect(() => { load(); }, [view.kind, view.id]);
  const returnTo = useReturnToRow(Array.isArray(roms));

  /** Match RomM's whole library against Emulation/roms (and relink games RomM deleted). */
  const scan = async () => {
    setScanning(true);
    const r = await api.scan();
    setScanning(false);
    toast("RomM Deck", isErr(r) ? r.error : [
      `Found ${r.found} more games on this PC`,
      r.relinked.length ? `relinked ${r.relinked.join(", ")} to their current RomM entry` : "",
      r.lost.length ? `not in RomM any more: ${r.lost.join(", ")}` : "",
    ].filter(Boolean).join("; "));
    load();
  };

  /** Remove the chosen games (see removeGames). */
  const removeChosen = async () => {
    setConfirm(false);
    await removeGames((roms as Rom[]).filter((r) => chosen.includes(r.id)), setRemoving);
    setChoosing(false); setChosen([]);
    load();
  };

  /** Choose or unchoose one game for removing. */
  const toggle = (id: number) => {
    setConfirm(false);  // the choice changed: the next press arms again
    setChosen((c: number[]) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id]));
  };
  /** A game in the list was pressed: choose it (when removing several) or open its page. */
  const pressed = (id: number) => {
    if (choosing) toggle(id);
    else go({ page: "game", id, back: { ...view, focus: id } });
  };
  const all = Array.isArray(roms) ? roms.map((r) => r.id) : [];
  let removeLabel = `Remove ${chosen.length} selected`;
  if (removing) removeLabel = "Removing…";
  else if (confirm) removeLabel = `Press again to remove ${chosen.length}`;

  return (
    <PanelSection title={view.title}>
      <Back go={() => go(view.back)} />
      {view.kind === "installed" && !choosing && (
        <>
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={scanning} onClick={scan}
              description="Matches your RomM library against Emulation/roms, and relinks games whose RomM entry was deleted">
              <Label icon="folder">{scanning ? "Looking…" : "Find games already on this PC"}</Label>
            </ButtonItem>
          </PanelSectionRow>
          {all.length > 0 && (
            <PanelSectionRow>
              <ButtonItem layout="below" onClick={() => { setChoosing(true); setChosen([]); }}
                description="Pick games, then remove them together. Each one's saves are synced and checked on RomM first.">
                <Label icon="trash">Remove several games</Label>
              </ButtonItem>
            </PanelSectionRow>
          )}
        </>
      )}
      {choosing && (
        <>
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={!chosen.length || !!removing}
              onClick={() => (confirm ? removeChosen() : setConfirm(true))}
              description={removing || (chosen.length
                ? "Syncs saves and states, checks RomM has every one, then deletes each game, its saves and its Steam card. A game with anything not on RomM is skipped."
                : "Tap games below to choose them")}>
              <Label icon="trash" color="#ff6b6b">{removeLabel}</Label>
            </ButtonItem>
          </PanelSectionRow>
          {!removing && (
            <PanelSectionRow>
              <ButtonItem layout="below" onClick={() => setChosen(chosen.length === all.length ? [] : all)}>
                <Label icon="check">{chosen.length === all.length ? "Choose none" : "Choose all"}</Label>
              </ButtonItem>
            </PanelSectionRow>
          )}
          {!removing && (
            <PanelSectionRow>
              <ButtonItem layout="below" onClick={() => { setChoosing(false); setChosen([]); setConfirm(false); }}>
                <Label icon="back">Cancel</Label>
              </ButtonItem>
            </PanelSectionRow>
          )}
        </>
      )}
      {roms === null && <PanelSectionRow><Field description="Loading…" /></PanelSectionRow>}
      {isErr(roms) && <LoadProblem error={roms.error} retry={load} />}
      {Array.isArray(roms) && roms.length === 0 && <PanelSectionRow><Field description="No games" /></PanelSectionRow>}
      {Array.isArray(roms) && roms.map((r) => (
        <PanelSectionRow key={r.id}>
          <div ref={view.focus === r.id ? returnTo : undefined}>
            <ButtonItem layout="below" disabled={!!removing} onClick={() => pressed(r.id)}>
              <GameRow id={r.id} cover={r.cover} name={r.name} onPC={r.installed && view.kind !== "installed"}
                sub={`${r.platform}${r.installed && view.kind !== "installed" ? " · on this PC" : ""}`}
                selected={choosing ? chosen.includes(r.id) : undefined} />
            </ButtonItem>
          </div>
        </PanelSectionRow>
      ))}
    </PanelSection>
  );
}

/** What the game page's status line says, and its dot's colour. */
function gameState(game: Game, playing: boolean, downloading: boolean): [string, string] {
  if (playing) return ["Playing now", GREEN];
  if (downloading) return ["Downloading", "#1a9fff"];
  if (game.installed) return ["On this PC", GREEN];
  return ["In RomM, not on this PC", GREY];
}

/** The game page's line about its saves (nothing for a game whose saves aren't synced). */
function SavesStatus({ game }: { game: Game }) {
  if (!game.syncs) return null;
  if (!game.saves) return <Status color={GREY}>Saves not synced yet</Status>;
  if (game.saves.ok) return <Status color={GREEN}>Saves synced {ago(game.saves.at)}</Status>;
  const why = game.saves.error ? `: ${game.saves.error}` : "";
  return <Status color={AMBER}>Last sync failed {ago(game.saves.at)}{why}</Status>;
}

/** The popup after a save button, in words: what moved, or why nothing did. */
function savesMessage(mode: string, label: string, r: SavesResult, game: Game): string {
  if (!r.ok) return r.error || "Failed";
  const nothingMoved = !r.up && !r.down;
  if (nothingMoved && r.other?.length) {
    return `RomM's saves for this game are from ${r.other.join(", ")}, which this PC doesn't use`;
  }
  if (mode === "pull" && !r.down) return "RomM has no saves or states for this game yet";
  if (mode === "push" && !r.up) return "No saves or states for this game on this PC yet";
  return `${label}: ${r.up} files up, ${r.down} down. RomM game #${game.id} has ${r.on_romm} saves/states from this PC`;
}

/** The text under the Calibrate motion button. */
/** The auto-load button's line: which emulators still load the last state on start, while that's being checked. */
function autoloadSummary(on: string[] | null): string {
  if (on === null) return "Checking…";
  if (on.length) return `On in: ${on.join(", ")}`;
  return "Off in every emulator";
}

/** The calibrate button's text: what it does now, which depends on whether motion was calibrated before. */
function calibrateLabel(busy: string, calibrated: boolean): string {
  if (busy === "calibrate") return "Calibrating…";
  return calibrated ? "Recalibrate motion" : "Calibrate motion";
}

/** The calibrate button's line: during calibration, the step the player is on; otherwise what calibrating is for. */
function calibrationHint(busy: string, step: string, calibrated: boolean): string {
  if (busy === "calibrate") return step || "Starting…";
  if (calibrated) return "Calibrated. Redo it if tilting goes the wrong way.";
  return "Needed once before motion works: lay it flat, then stand it up facing you.";
}

/** One game: play, download, Steam card, controller preset, saves, BIOS, remove. */
function GamePage({ view, go }: { view: GamePageView; go: (p: Page) => void }) {
  const [game, setGame] = useState(null as Game | Err | null);
  const [progress, setProgress] = useState(null as number | null);
  const [busy, setBusy] = useState("");
  const [calibration, setCalibration] = useState("");  // the step the user is on, while calibrating
  /** (Re)load the game from the backend. */
  const refresh = () => orError(api.game(view.id)).then((g: Game | Err) => {
    setGame(g);
    if (!isErr(g)) setProgress(g.downloading);
  });

  useEffect(() => {
    refresh();
    const onProgress = addEventListener("progress", (id: number, pct: number) => id === view.id && setProgress(pct));
    const onDone = addEventListener("downloaded", (id: number) => {
      if (id !== view.id) return;
      setProgress(null); setBusy("");
      setTimeout(refresh, 1500);
    });
    const onStep = addEventListener("calibration", (text: string) => setCalibration(text));
    return () => {
      removeEventListener("progress", onProgress); removeEventListener("downloaded", onDone);
      removeEventListener("calibration", onStep);
    };
  }, [view.id]);

  // Same as the home page: keep the bar current while the menu is open (asks the plugin, not RomM)
  const visible = useQuickAccessVisible();
  const downloading = progress !== null;
  useEffect(() => { if (visible) refresh(); }, [visible]);  // e.g. the game was closed since the menu was last open
  useEffect(() => {
    if (!visible || !downloading) return;
    let seen = false;  // (a download that's only just been asked for may not be listed yet)
    /** This game's current percent, from the backend's list of downloads. */
    const check = () => api.downloads().then((l) => {
      const d = l.find((x) => x.id === view.id);
      if (d) { seen = true; setProgress(d.percent); }
      else if (seen) refresh();  // finished meanwhile
    }).catch(() => {});
    check();
    const timer = setInterval(check, 1000);
    return () => clearInterval(timer);
  }, [visible, downloading, view.id]);

  /** Run one button's action: buttons are disabled meanwhile (`busy` names it), then the page reloads. */
  const run = async (label: string, fn: () => Promise<void>) => {
    setBusy(label);
    try { await fn(); } catch (e) { toast("RomM Deck", `That didn't work: ${e}`); }
    setBusy("");
    refresh();
  };

  if (game === null || isErr(game)) {
    return (
      <PanelSection>
        <Back go={() => go(view.back)} />
        {game === null ? <PanelSectionRow><Field description="Loading…" /></PanelSectionRow>
          : <LoadProblem error={game.error} retry={refresh} />}
      </PanelSection>
    );
  }

  const offline = !!game.offline;
  const playing = view.playing || game.running;
  // its card, unless someone deleted that in Steam: then the page offers to add one again
  const card = game.app_id && cardExists(game.app_id) ? game.app_id : null;

  const year = game.about?.release_date ? String(new Date(game.about.release_date * 1000).getUTCFullYear()) : "";
  const size = sizeText(game.size_mb);
  const [stateText, stateColor] = gameState(game, playing, progress !== null);

  return (
    <>
      <PanelSection>
        <Back go={() => go(view.back)} />
        <PanelSectionRow>
          <div style={{ display: "flex", gap: "12px", alignItems: "flex-start", padding: "4px 0 8px" }}>
            <Cover id={game.id} path={game.cover} width={72} />
            <div style={{ display: "flex", flexDirection: "column", gap: "5px", minWidth: 0 }}>
              <div style={{ fontWeight: "bold", fontSize: "15px", lineHeight: 1.25, wordBreak: "break-word" }}>{game.name}</div>
              <div style={{ fontSize: "12px", opacity: 0.7 }}>
                {[game.platform, year, size].filter(Boolean).join(" · ")}
              </div>
              {game.about?.developers?.length > 0 && (
                <div style={{ fontSize: "12px", opacity: 0.7 }}>{game.about.developers.join(", ")}</div>
              )}
              <Status color={stateColor}>{stateText}</Status>
              <SavesStatus game={game} />
            </div>
          </div>
        </PanelSectionRow>
        {offline && <LoadProblem error={`Showing what's kept on this PC. ${game.offline}`} retry={refresh} />}
        {progress !== null && <PanelSectionRow><Progress percent={progress} /></PanelSectionRow>}
        {progress !== null && (
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={busy === "cancel"}
              onClick={async () => { setBusy("cancel"); await api.cancelDownload(game.id); }}>
              <Label icon="close">{busy === "cancel" ? "Cancelling…" : "Cancel download"}</Label>
            </ButtonItem>
          </PanelSectionRow>
        )}
      </PanelSection>

      {(game.installed || progress === null) && (
        <PanelSection title="Play">
          {game.playable && card && !playing && progress === null && (
            <PanelSectionRow>
              <ButtonItem layout="below" disabled={!!busy} onClick={() => { Navigation.CloseSideMenus(); playCard(card); }}>
                <Label icon="play">Play</Label>
              </ButtonItem>
            </PanelSectionRow>
          )}
          {!game.installed && progress === null && (
            <PanelSectionRow>
              <ButtonItem layout="below" onClick={() => { setProgress(0); api.download(game.id, game.name); }}
                description={[
                  game.partial_bytes > 0 ? `${sizeText(game.partial_bytes / 1048576)} of it is already here from a download that was cut off.` : "",
                  !game.fits && game.free_mb !== null ? `It won't fit: ${sizeText(game.free_mb)} free.` : "",
                ].filter(Boolean).join(" ") || undefined}>
                <Label icon="download">{game.partial_bytes > 0 ? "Continue download" : "Download"}</Label>
              </ButtonItem>
            </PanelSectionRow>
          )}
          {!game.installed && progress === null && !game.fits && (
            <PanelSectionRow>
              <ButtonItem layout="below" onClick={() => go({ page: "storage", back: view, need: { name: game.name, mb: game.size_mb } })}
                description="Pick games to remove from this PC. Their saves stay safe on RomM.">
                <Label icon="storage">Make room</Label>
              </ButtonItem>
            </PanelSectionRow>
          )}
          {!game.installed && progress === null && game.partial_bytes > 0 && (
            <PanelSectionRow>
              <ButtonItem layout="below" disabled={!!busy} onClick={() => run("discard", () => api.discardPartial(game.id))}>
                <Label icon="trash">Delete the unfinished download</Label>
              </ButtonItem>
            </PanelSectionRow>
          )}

          {game.installed && !game.playable && (
            <PanelSectionRow><Field description="No emulator is set up for this platform here, so there's no Steam card." /></PanelSectionRow>
          )}

          {game.playable && !card && view.appId && (
            <PanelSectionRow>
              <ButtonItem layout="below" disabled={!!busy}
                description="Keeps this card, its artwork and playtime; it will pull saves before you play and push them after"
                onClick={() => run("card", async () => {
                  const ok = await takeOver(game.id, view.appId!);
                  if (ok) refreshSteamPages();
                  toast(game.name, ok ? "This card now syncs saves" : "Couldn't change this card");
                })}><Label icon="card">Sync saves automatically with this card</Label></ButtonItem>
            </PanelSectionRow>
          )}
          {game.playable && !card && !view.appId && (
            <PanelSectionRow>
              <ButtonItem layout="below" disabled={!!busy} onClick={() => run("card", async () => {
                const { problem } = await addCard(game.id, await collecting());
                refreshSteamPages();
                if (problem) toast(game.name, `Card added, but not in a collection: ${problem}`);
              })}
                description="Already has an EmuDeck card? Open this menu from that card's Steam page instead, so it can sync with it">
                <Label icon="card">Add Steam card</Label>
              </ButtonItem>
            </PanelSectionRow>
          )}

          {game.installed && game.playable && game.preset && (
            <PanelSectionRow>
              <ToggleField label={<Label icon="gamepad">{game.preset.label}</Label>} checked={game.preset.on} disabled={!!busy}
                description={[
                  `${game.preset.about} Applies to every ${game.platform} game${playing ? ", from the next launch" : ""}.`,
                  game.preset.on ? game.preset.last : "",
                ].filter(Boolean).join(" ")}
                onChange={(on: boolean) => run("preset", async () => {
                  const r = await api.setPreset(game.preset!.platform, on);
                  // a running emulator has already read its settings, so a change reaches it at the next launch
                  const when = playing ? ": from the next launch" : "";
                  if (!r.ok) toast(game.platform, r.error || "Failed");
                  else if (on) toast(game.platform, `Controller preset on${when}`);
                  else toast(game.platform, `Controller preset off${when}, all changes undone`);
                })} />
            </PanelSectionRow>
          )}

          {game.installed && game.playable && game.preset?.on && game.preset.motion && (
            <PanelSectionRow>
              <ButtonItem layout="below" disabled={!!busy}
                description={calibrationHint(busy, calibration, game.preset.calibrated)}
                onClick={() => run("calibrate", async () => {
                  setCalibration("");
                  const r = await api.calibrateMotion();
                  toast("Motion", r.ok ? "Calibrated" : r.error || "Calibration failed");
                })}>
                <Label icon="compass">{calibrateLabel(busy, game.preset.calibrated)}</Label>
              </ButtonItem>
            </PanelSectionRow>
          )}
        </PanelSection>
      )}

      {game.installed && game.playable && (
        <PanelSection title="Saves & states">
          <PanelSectionRow>
            <Field description={playing
              ? "Quit the game before Pull: the emulator may write over it when it closes"
              : "Push and Pull keep the replaced copy on RomM as a backup"} />
          </PanelSectionRow>
          {SAVE_BUTTONS.map(([mode, label, desc, icon]) => (
            <PanelSectionRow key={mode}>
              <ButtonItem layout="below" disabled={!!busy || offline} description={desc}
                onClick={() => run(mode, async () => {
                  const r = await api.gameSaves(game.id, mode);
                  toast(game.name, savesMessage(mode, label, r, game));
                })}><Label icon={icon}>{busy === mode ? "Working…" : label}</Label></ButtonItem>
            </PanelSectionRow>
          ))}
        </PanelSection>
      )}

      <ProgressSection game={game} />

      <PanelSection title="Manage">
        {game.installed && game.extras > 0 && progress === null && (
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={!game.extras_dir}
              description={game.extras_dir
                ? `${game.extras_on_pc} of ${game.extras} on this PC · into ${game.extras_dir}`
                : "Set the Switch updates & DLC folder on the home page first"}
              onClick={() => { setProgress(0); api.downloadExtras(game.id, game.name); }}>
              <Label icon="dlc">{game.extras_on_pc >= game.extras ? "Re-download updates & DLC" : "Download updates & DLC"}</Label>
            </ButtonItem>
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={!!busy || offline} description="Downloads this platform's files from RomM into Emulation/bios"
            onClick={() => run("bios", async () => {
              const r = await api.bios(game.platform_id);
              if (isErr(r)) toast("BIOS", r.error);
              else toast("BIOS", r.count ? `Downloaded ${r.count} files` : "RomM has none for this platform");
            })}><Label icon="chip">{busy === "bios" ? "Downloading…" : `Get ${game.platform} BIOS`}</Label></ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" description={`See its saves and states in RomM · RomM game #${game.id}`}
            onClick={() => {
              const page = `${serverUrl}/rom/${Number(game.id)}`;
              if (allowedLink(page, serverUrl)) Navigation.NavigateToExternalWeb(page);
              Navigation.CloseSideMenus();
            }}>
            <Label icon="open">Open on RomM</Label>
          </ButtonItem>
        </PanelSectionRow>
        {game.installed && <RemoveButton game={game} view={view} playing={playing} busy={busy} run={run} />}
      </PanelSection>
    </>
  );
}

// ---------- play status and play time ----------

/** RomM's play statuses, as the panel names them (RomM's own values; null = none set). */
const STATUSES: [string | null, string][] = [
  [null, "None"], ["incomplete", "Playing, not finished"], ["finished", "Finished"],
  ["completed_100", "Completed 100%"], ["retired", "Retired"], ["never_playing", "Never playing"],
];
const RATINGS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10];
const COMPLETIONS = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100];

/** The game page's "Your progress": time played here, and what RomM keeps about you and this game (status,
 * backlog, now playing, rating, completion), changed right here. */
function ProgressSection({ game }: { game: Game }) {
  const [p, setP] = useState(game.progress);
  const [busy, setBusy] = useState(false);
  useEffect(() => setP(game.progress), [game.id, game.progress]);

  /** Change one thing on RomM; the page shows it at once and goes back if RomM says no. */
  const change = async (field: keyof Progress, value: string | number | boolean | null) => {
    const before = p;
    setP({ ...p, [field]: value }); setBusy(true);
    const r = await api.setProgress(game.id, field, value).catch((e: unknown) => ({ ok: false, error: String(e) }) as any);
    setBusy(false);
    if (r.ok && r.progress) setP(r.progress);
    else { setP(before); toast(game.name, r.error || "RomM didn't take the change"); }
  };

  const lines = [
    game.played ? `Played ${duration(game.played.seconds)} on this PC, last ${ago(game.played.last)}` : "",
    p.last_played && (!game.played || Math.abs(p.last_played - game.played.last) > 120) ? `Last played anywhere ${ago(p.last_played)}` : "",
  ].filter(Boolean);
  if (game.offline && !lines.length) return null;
  return (
    <PanelSection title="Your progress">
      {lines.length > 0 && <PanelSectionRow><Field description={lines.join(" · ")} /></PanelSectionRow>}
      {game.offline ? null : <ProgressFields p={p} busy={busy} change={change} />}
    </PanelSection>
  );
}

/** What RomM keeps about you and the game, each with its control (not shown while RomM can't be reached). */
function ProgressFields({ p, busy, change }: {
  p: Progress; busy: boolean; change: (field: keyof Progress, value: string | number | boolean | null) => void;
}) {
  return (
    <>
      <PanelSectionRow>
        <DropdownItem label="Status" disabled={busy} selectedOption={p.status}
          rgOptions={STATUSES.map(([data, label]) => ({ data, label }))}
          onChange={(o: { data: string | null }) => change("status", o.data)} />
      </PanelSectionRow>
      <PanelSectionRow>
        <DropdownItem label="Rating" disabled={busy} selectedOption={p.rating}
          rgOptions={RATINGS.map((n) => ({ data: n, label: n ? `${n} / 10` : "Not rated" }))}
          onChange={(o: { data: number }) => change("rating", o.data)} />
      </PanelSectionRow>
      <PanelSectionRow>
        <DropdownItem label="Completion" disabled={busy} selectedOption={p.completion}
          rgOptions={COMPLETIONS.map((n) => ({ data: n, label: `${n}%` }))}
          onChange={(o: { data: number }) => change("completion", o.data)} />
      </PanelSectionRow>
      <PanelSectionRow>
        <ToggleField label={<Label icon="clock">Backlog</Label>} checked={p.backlogged} disabled={busy}
          onChange={(v: boolean) => change("backlogged", v)} />
      </PanelSectionRow>
      <PanelSectionRow>
        <ToggleField label={<Label icon="gamepad">Now playing</Label>} checked={p.now_playing} disabled={busy}
          description="RomM turns this on when you play it"
          onChange={(v: boolean) => change("now_playing", v)} />
      </PanelSectionRow>
    </>
  );
}

/** The switch for sending play time to RomM, and what's waiting to go if RomM couldn't take it yet. */
function PlayTimeSwitch() {
  const [on, setOn] = useState(null as boolean | null);
  const [state, setState] = useState({ waiting: 0, error: "", sent_at: 0 });
  useEffect(() => {
    api.options().then((o) => { setOn(o.send_play_time !== false); setState(o.play_time); }).catch(() => setOn(true));
  }, []);
  let description = "How long you play each game goes to your RomM, which updates its last played and now playing too. Only to your RomM.";
  if (on && state.waiting) {
    description = `${state.waiting} play session${state.waiting === 1 ? "" : "s"} waiting to go to RomM${state.error ? `: ${state.error}` : ""}.`;
  }
  return (
    <PanelSectionRow>
      <ToggleField label={<Label icon="clock">Send play time to RomM</Label>} checked={!!on} disabled={on === null}
        description={description}
        onChange={async (v: boolean) => {
          setOn(v); await api.setOption("send_play_time", v);
          if (!v) setState({ ...state, waiting: 0, error: "" });
        }} />
    </PanelSectionRow>
  );
}

// ---------- storage ----------

/** A drive's free space as a bar: "Games · 41.2 GB free of 512.0 GB". */
function DriveBar({ d }: { d: Drive }) {
  const used = d.total_mb ? Math.round(100 * (1 - d.free_mb / d.total_mb)) : 0;
  return (
    <Field label={`${d.label} · ${sizeText(d.free_mb)} free of ${sizeText(d.total_mb)}`} childrenLayout="below" bottomSeparator="none">
      <div style={{ width: "100%", height: "6px", borderRadius: "3px", background: "rgba(255,255,255,0.15)", overflow: "hidden" }}>
        <div style={{ width: `${used}%`, height: "100%", background: used > 90 ? "#ff6b6b" : "#1a9fff" }} />
      </div>
    </Field>
  );
}

/** The home page's Storage: free space, and the way to the storage page. */
function StorageSection({ go, back }: { go: (p: Page) => void; back: Page }) {
  const [drives, setDrives] = useState([] as Drive[]);
  useEffect(() => { api.drives().then(setDrives).catch(() => {}); }, []);
  return (
    <PanelSection title="Storage">
      {drives.map((d) => <PanelSectionRow key={d.path}><DriveBar d={d} /></PanelSectionRow>)}
      <PanelSectionRow>
        <ButtonItem layout="below" onClick={() => go({ page: "storage", back })}
          description="Every game on this PC by size and when you last played it, to pick what to remove">
          <Label icon="storage">Make room</Label>
        </ButtonItem>
      </PanelSectionRow>
    </PanelSection>
  );
}

/** "Played 3 days ago · 2 h", "Not played here", for a game on the storage page. */
function lastPlayedText(g: StoredGame): string {
  if (g.running) return "Playing now";
  if (!g.last_played) return "Not played here";
  return `Played ${ago(g.last_played)}${g.played_s ? ` · ${duration(g.played_s)}` : ""}`;
}

/** The storage page: every game on this PC, least recently played first, with its size; choose some and
 * remove them together (each one exactly as from its own page, so saves are safe on RomM first). */
function StoragePage({ view, go }: { view: Extract<Page, { page: "storage" }>; go: (p: Page) => void }) {
  const [data, setData] = useState(null as { drives: Drive[]; games: StoredGame[] } | Err | null);
  const [chosen, setChosen] = useState([] as number[]);
  const [confirm, setConfirm] = useConfirm();
  const [removing, setRemoving] = useState("");
  const [bySize, setBySize] = useState(false);
  const load = () => orError(api.storage()).then(setData);
  useEffect(() => { load(); }, []);

  if (!data || isErr(data)) {
    return (
      <PanelSection title="Storage">
        <Back go={() => go(view.back)} />
        {data ? <LoadProblem error={data.error} retry={load} /> : <PanelSectionRow><Field description="Adding up…" /></PanelSectionRow>}
      </PanelSection>
    );
  }

  const games = bySize ? [...data.games].sort((a, b) => b.size_mb - a.size_mb) : data.games;
  const freed = data.games.filter((g) => chosen.includes(g.id)).reduce((n, g) => n + g.size_mb, 0);
  const free = data.drives[0]?.free_mb ?? 0;
  const short = view.need ? Math.max(0, view.need.mb + 512 - free) : 0;  // (downloads keep 512 MB free)
  /** Choose or unchoose a game. */
  const toggle = (g: StoredGame) => {
    if (g.running) return;
    setConfirm(false);
    setChosen((c: number[]) => (c.includes(g.id) ? c.filter((x) => x !== g.id) : [...c, g.id]));
  };
  const remove = async () => {
    setConfirm(false);
    await removeGames(data.games.filter((g) => chosen.includes(g.id)), setRemoving);
    setChosen([]);
    load();
  };
  let label = chosen.length ? `Remove ${chosen.length} · frees ${sizeText(freed)}` : "Remove selected";
  if (removing) label = "Removing…";
  else if (confirm) label = `Press again to remove ${chosen.length}`;
  let need = "";
  if (view.need) {
    need = short <= 0 ? `${view.need.name} fits now.`
      : freed >= short ? `Enough for ${view.need.name} once these are removed.`
        : `${view.need.name} needs ${sizeText(short - freed)} more.`;
  }

  return (
    <PanelSection title="Storage">
      <Back go={() => go(view.back)} />
      {data.drives.map((d) => <PanelSectionRow key={d.path}><DriveBar d={d} /></PanelSectionRow>)}
      {need && <PanelSectionRow><Field description={need} /></PanelSectionRow>}
      <PanelSectionRow>
        <ButtonItem layout="below" disabled={!chosen.length || !!removing} onClick={() => (confirm ? remove() : setConfirm(true))}
          description={removing || (chosen.length
            ? "Syncs saves and states, checks RomM has every one, then deletes each game, its saves and its Steam card. A game with anything not on RomM is skipped."
            : "Tap games below to choose them. Least recently played first.")}>
          <Label icon="trash" color="#ff6b6b">{label}</Label>
        </ButtonItem>
      </PanelSectionRow>
      {!removing && (
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={() => setBySize(!bySize)}>
            <Label icon="storage">{bySize ? "Sort by last played" : "Sort by size"}</Label>
          </ButtonItem>
        </PanelSectionRow>
      )}
      {games.length === 0 && <PanelSectionRow><Field description="No games on this PC" /></PanelSectionRow>}
      {games.map((g) => (
        <PanelSectionRow key={g.id}>
          <ButtonItem layout="below" disabled={!!removing || g.running} onClick={() => toggle(g)}>
            <GameRow id={g.id} name={g.name} sub={`${sizeText(g.size_mb)} · ${lastPlayedText(g)}`}
              selected={chosen.includes(g.id)} />
          </ButtonItem>
        </PanelSectionRow>
      ))}
    </PanelSection>
  );
}

// Decky rebuilds the panel every time the menu opens; this remembers where you were.
let lastPage: Page = { page: "home" };
let serverUrl = "";  // RomM's address, for "Open on RomM"

/** The home page's list of what's downloading, live; each one opens its game. Hidden when nothing is. */
function Downloads({ go, back }: { go: (p: Page) => void; back: Page }) {
  const [list, setList] = useState([] as Download[]);
  const reload = useRef(null as null | (() => void));
  useEffect(() => {
    let alive = true;
    let known = new Set<number>();
    /** The current list of downloads, from the backend. */
    const load = () => api.downloads().then((l) => {
      if (!alive) return;
      known = new Set(l.map((d) => d.id));
      setList(l);
    }).catch(() => {});
    load();
    const onProgress = addEventListener("progress", (id: number, pct: number) => {
      if (!known.has(id)) { known.add(id); load(); return; }  // started elsewhere: fetch its name
      setList((l: Download[]) => l.map((d) => (d.id === id ? { ...d, percent: pct } : d)));
    });
    const onDone = addEventListener("downloaded", (id: number) => {
      known.delete(id);
      setList((l: Download[]) => l.filter((d) => d.id !== id));
    });
    reload.current = load;
    return () => { alive = false; removeEventListener("progress", onProgress); removeEventListener("downloaded", onDone); };
  }, []);
  // Progress updates can be missed while the menu is closed: catch up when it opens, and while it's
  // open with something downloading, ask the plugin (not RomM) for the current numbers every second.
  const visible = useQuickAccessVisible();
  const busy = list.length > 0;
  useEffect(() => {
    if (!visible) return;
    reload.current?.();
    if (!busy) return;
    const timer = setInterval(() => reload.current?.(), 1000);
    return () => clearInterval(timer);
  }, [visible, busy]);
  if (!list.length) return null;
  return (
    <PanelSection title="Downloading">
      {list.map((d: Download) => (
        <PanelSectionRow key={d.id}>
          <ButtonItem layout="below" onClick={() => go({ page: "game", id: d.id, back })}>
            <span style={{ display: "flex", alignItems: "center", gap: "10px", width: "100%", textAlign: "left" }}>
              <Cover id={d.id} width={28} />
              <span style={{ flex: 1, minWidth: 0 }}><Progress percent={d.percent} label={d.name} /></span>
            </span>
          </ButtonItem>
        </PanelSectionRow>
      ))}
    </PanelSection>
  );
}

/** A size in MB as the panel writes it: "700 MB", "4.2 GB". */
function sizeText(mb: number): string {
  return mb >= 1024 ? `${(mb / 1024).toFixed(1)} GB` : `${Math.round(mb)} MB`;
}

/** A download bar sized to the menu (Steam's own one runs past the right edge in here). */
function Progress({ percent, label }: { percent: number; label?: string }) {
  return (
    <Field label={`${label ? `${label} · ` : "Downloading… "}${percent}%`} childrenLayout="below" bottomSeparator="none">
      <div style={{ width: "100%", height: "6px", borderRadius: "3px", background: "rgba(255,255,255,0.15)", overflow: "hidden" }}>
        <div style={{ width: `${percent}%`, height: "100%", background: "#1a9fff", transition: "width 0.3s" }} />
      </div>
    </Field>
  );
}

/** Remove from this PC: two presses, and nothing is deleted unless RomM has every save. */
function RemoveButton({ game, view, playing, busy, run }: {
  game: Game; view: GamePageView; playing: boolean; busy: string; run: (label: string, fn: () => Promise<void>) => void;
}) {
  const [confirm, setConfirm] = useConfirm();

  /** Remove the game (and the card the menu was opened from, if it's this game's). */
  const remove = () => run("remove", async () => {
    setConfirm(false);
    // the card the menu was opened from (e.g. Steam ROM Manager's) goes too, but only if it really
    // starts this game: checked now, while the game's file is still there to match
    const alsoCard = view.appId && (await cardIsGame(view.appId, game.id)) ? view.appId : null;
    const r = await api.uninstall(game.id);
    if (!r.ok) return toast(`${game.name} not removed`, r.error || "Unknown problem");
    removeCard(r.app_id ?? null);
    if (alsoCard && alsoCard !== r.app_id) removeCard(alsoCard);
    const kept = r.kept?.length ? `; kept shared ${r.kept.join(", ")}` : "";
    toast(game.name, `Removed. ${r.deleted?.length || 0} save files deleted, all safe on RomM${kept}`);
  });

  let hint = "";
  if (playing) hint = "Quit the game first";
  else if (game.offline) hint = "Needs RomM: its saves have to be safe there first";
  let label = "Remove from this PC";
  if (busy === "remove") label = "Syncing and checking…";
  else if (confirm) label = "Press again to remove";

  return (
    <PanelSectionRow>
      <ButtonItem layout="below" disabled={!!busy || playing || !!game.offline} onClick={() => (confirm ? remove() : setConfirm(true))}
        description={hint || "Syncs saves and states, checks RomM has every one, then deletes the game, its saves and its Steam card. If anything isn't on RomM, nothing is deleted."}>
        <Label icon="trash" color="#ff6b6b">{label}</Label>
      </ButtonItem>
    </PanelSectionRow>
  );
}

/** The panel: a problem message if the backend didn't start, setup if not paired, else the current page. */
function Content() {
  const [status, setStatus] = useState(null as { connected: boolean; url: string } | null);
  const [page, setPageState] = useState(lastPage);
  const [problem, setProblem] = useState("");  // the plugin's Python side didn't answer
  /** Show a page, and remember it for the next time the menu opens. */
  const setPage = (p: Page) => { lastPage = p; setPageState(p); };
  /** Ask the backend whether it's paired with RomM (this also shows that it's running at all). */
  const load = () => api.status().then((st: { connected: boolean; url: string }) => { serverUrl = st.url; setStatus(st); });

  // Each time the menu opens: if you're on a game's Steam page (or playing it), show that game.
  // Only then, never while the menu is open, so nothing moves under you.
  const follow = async () => {
    const here = await currentGame().catch(() => null);
    const shown = lastPage;
    if (here) {
      if (shown.page === "game" && shown.id === here.romId) {
        if (shown.playing !== here.playing) setPage({ ...shown, playing: here.playing, appId: here.appId });
        return;
      }
      // a page opened this way goes back to where you were, not to the previous game
      const back = shown.page === "game" && shown.auto ? shown.back : shown;
      setPage({ page: "game", id: here.romId, playing: here.playing, appId: here.appId, back, auto: true });
    } else if (shown.page === "game" && shown.auto) {
      setPage(shown.back);  // you've left that game: don't keep showing it
    }
  };

  const visible = useQuickAccessVisible();
  useEffect(() => {
    const slow = setTimeout(() => setProblem("No answer from the plugin's background part yet."), 10000);
    load().then(() => { clearTimeout(slow); setProblem(""); },
      (e: unknown) => { clearTimeout(slow); setProblem(`The plugin's background part isn't running (${e}).`); });
    return () => clearTimeout(slow);
  }, []);
  useEffect(() => {
    if (visible && status?.connected) follow();
  }, [visible, status?.connected]);

  if (!status) return problem ? (
    <PanelSection>
      <PanelSectionRow>
        <Field label="RomM Deck didn't start"
          description={`${problem} Restart Decky (or reinstall the plugin). Details are in Decky's log for RomM Deck: ~/homebrew/logs/romm-deck/.`} />
      </PanelSectionRow>
    </PanelSection>
  ) : null;
  if (!status.connected) return <Setup onDone={load} />;
  if (page.page === "pick") return <Pick view={page} go={setPage} />;
  if (page.page === "list") return <List view={page} go={setPage} />;
  if (page.page === "game") return <GamePage view={page} go={setPage} />;
  if (page.page === "storage") return <StoragePage view={page} go={setPage} />;
  return <Home go={setPage} url={status.url} onDisconnect={load} />;
}

// ---------- plugin entry ----------

/** The plugin's icon in Decky's list. */
const PluginIcon = () => (
  <svg viewBox="0 0 24 24" width="1em" height="1em" fill="currentColor">
    <path d="M7 6h10a5 5 0 0 1 5 5v2a5 5 0 0 1-5 5c-1.6 0-2.6-.8-3.3-2h-3.4c-.7 1.2-1.7 2-3.3 2a5 5 0 0 1-5-5v-2a5 5 0 0 1 5-5zm-.5 4v1.5H5v1h1.5V14h1v-1.5H9v-1H7.5V10zm9.5.5a1 1 0 1 0 0 2 1 1 0 0 0 0-2zm2 1.5a1 1 0 1 0 0 2 1 1 0 0 0 0-2z" />
  </svg>
);

/** Decky calls this once when the plugin loads; what it returns is the panel, and onDismount
 * runs when the plugin unloads. Listeners that must work while the menu is closed live here. */
export default definePlugin(() => {
  // Steam ROM Manager puts its own command back on cards when it runs; quietly take them back
  const settle = setTimeout(async () => {
    await repairCards().catch(() => {});
    // then put games that aren't in any collection in their platform's, and say so only if some were added
    // (a problem that's still there would otherwise pop up every time; it's in the log, and the button says it)
    if (!(await collecting())) return;
    const r = await organize(60).catch(() => null);
    if (r?.added) toast("Steam collections", organizedText(r));
  }, 15000);

  // RomM's details on these games' Steam pages (off switch: the panel's home page)
  let stopSteamPages = () => {};
  try { stopSteamPages = startSteamPages(); } catch (e) { console.error("RomM Deck: Steam pages", e); }
  api.options().then((o) => showOnSteamPages(o.steam_pages !== false)).catch(() => {});

  // When a game stops (e.g. Steam's "Exit game"), make sure its saves get pushed and controller
  // settings put back, even if Steam closed our launcher along with the game.
  const gameClosed = callable<[appId: number]>("game_closed");
  // Popups about saves and controller presets, from the game launcher (via the backend)
  const onNotify = addEventListener("notify", (title: string, body: string) => toast(title, body));
  const lifetime = (window as any).SteamClient?.GameSessions?.RegisterForAppLifetimeNotifications?.(
    (n: { unAppID: number; bRunning: boolean }) => { if (!n.bRunning) gameClosed(n.unAppID).catch(() => {}); });

  // Lives as long as the plugin (not just while the panel is open), so a download
  // that finishes after you close the menu still gets its Steam card.
  const onDownloaded = addEventListener("downloaded", async (id: number, r: { ok: boolean; cancelled?: boolean; name?: string; playable?: boolean; error?: string; extras?: number }) => {
    if (r.cancelled) return toast("Download cancelled", "Nothing of it was kept");
    if (!r.ok) return toast("Download failed", r.error || "");
    let added = "Downloaded";
    if (r.playable) {
      const { collection, problem } = await addCard(id, await collecting());
      refreshSteamPages();
      added = "Downloaded and added to " + (collection || "your library");
      if (problem) added += `, but not to a collection: ${problem}`;
    }
    const extras = r.extras ? ` (${r.extras} updates/DLC in their own folder)` : "";
    toast(r.name || "Download", added + extras);
  });

  return {
    name: "RomM Deck",
    titleView: <div className={staticClasses.Title}>RomM Deck</div>,
    content: <Content />,
    icon: <PluginIcon />,
    onDismount() {
      clearTimeout(settle);
      removeEventListener("downloaded", onDownloaded);
      lifetime?.unregister?.();
      removeEventListener("notify", onNotify);
      stopSteamPages();
    },
  };
});
