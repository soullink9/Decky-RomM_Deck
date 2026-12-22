# Tests

Run everything from the repository root with `pnpm test` (after `pnpm install` once). Each suite is a plain
script that prints `PASS` or `FAIL` per check and exits non-zero if anything failed.

| Script | What it checks |
|---|---|
| `test_plugin.py` | The whole backend, through the real `Plugin` class in `main.py` (its steps are in `backend/`) |
| `test_motion.py` | The motion sensor readers, calibration and the DSU motion server |
| `test_release.py` | The release scripts in `scripts/`: notes, zip check, the Decky store (merged with a fake official store), publishing to a fake Gitea server |
| `test_cards.mjs` | Making and taking over Steam cards (`src/cards.ts`) |
| `test_collections.mjs` | Putting cards in Steam collections (`src/collections.ts`), with a stand-in for Steam's collection store |
| `test_current.mjs` | Which game the panel opens on (`src/current.ts`) |
| `test_links.mjs` | Which web pages the plugin opens (`src/links.ts`) |

Helpers:

- `backend/`: the steps of `test_plugin.py`, one module per area (downloads, save sync, game pages, Steam cards,
  removing games, controller presets, running games, interrupted downloads, play time, storage, RomM being off, security). `backend/harness.py` builds the fake home and
  loads the plugin; the other modules each have a `run()`. They run in the order `test_plugin.py` lists them, as
  one story: each step uses the games and saves the steps before it left, so one can't run on its own.
- `mock_romm.py`: a fake RomM server with a small library, collections, saves, states, firmware, the
  signed-in user, and the user's own data on games and play sessions. `test_plugin.py` starts it on a free port of `127.0.0.1`.
  The motion tests also use a free port (`ROMM_DECK_DSU_PORT`) instead of 26760, so two runs at once on one
  machine (the test and release workflows, on a runner with host networking) never collide.
- `dsu_client.py`: plays an emulator's part, asking the motion server for one reading.
- `load_source.mjs`: builds one `src/` module for the frontend tests, with the same Rollup preset as the real build.
- `fixtures/`: short excerpts of EmuDeck's default emulator settings (Cemu, Azahar, Dolphin) that the controller
  presets change and must put back exactly.

`test_plugin.py` builds a throwaway fake home folder (EmuDeck's layout, fake emulators that write save files, a
fake `systemctl`), installs the plugin into it as Decky would, and runs downloads, launches, syncs, conflicts,
removals and presets, checking the files on disk at each step. For the Wii preset's in-game check it starts
stand-in processes named like Dolphin and Steam, holding a fake Wii Remote sensor open. The folder is deleted
afterwards, or kept and printed when something fails.

What this does and does not prove:

- It exercises the plugin's own code paths, including every safety check around saves.
- It does **not** run real Steam, Decky Loader or emulators, so it can't catch a change in Steam's internals or an
  emulator's behaviour. Try changes on a real handheld too.
