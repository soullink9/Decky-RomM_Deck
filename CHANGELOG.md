# Changelog

## 0.7.1 (2026-12-24)

Nothing changes in how the plugin works.

### Security

- Updated the tools that build the plugin, which clears the security alerts about two of them (`minimatch` and
  `glob`). They were never part of the installed plugin.

## 0.7.0 (2026-12-22)

### Added

- **Keep games in collections** (home page, on by default): each time the plugin loads, any game card that isn't in
  a Steam collection goes in its platform's ("Nintendo 64", "Sony PlayStation 2"), so the same game on two
  platforms is easy to tell apart. This covers EmuDeck's cards too, and games RomM doesn't have. A game that's
  already in one of your own collections stays where you put it.
- **Check for games without a collection** does the same at once, and says what it added and where.

### Fixed

- Downloaded games could end up in no collection at all: the plugin added them in a way Steam can ignore, and
  didn't say it had failed. It now checks that Steam really has the game in the collection. The popup after a
  download names the collection, or says why the game isn't in one.
- Several downloads finishing together could each make the same new collection.

## 0.6.1 (2026-12-21)

### Added

- **Play** on a game's page starts the game through its Steam card, saves and all, without going to its Steam
  page first.
- **Games on this PC open without RomM.** When RomM can't be reached, or no longer has the game, its page shows
  what's kept on the handheld and says why; you can still play it and change its controller preset. What needs
  RomM (saves, BIOS files, removing) is greyed out until **Try again** reaches it.
- **Lists keep your place.** Going back from a game shows the list at once, on the game you opened. The same goes
  for platforms and collections.

### Changed

- **Disconnect** asks for a second press, and says a new pairing code will be needed.
- A game whose Steam card was deleted in Steam offers **Add Steam card** again.

### Fixed

- A game's page that couldn't load showed only the error, with no **Back**, and came back each time the menu was
  opened. Every page that can't load now has **Back** and **Try again**.
- A page could stay on "Loading…", or its buttons greyed out, when the plugin's background part failed to answer.

## 0.6.0 (2026-12-21)

### Added

- **Play time goes to RomM.** Every game played through RomM Deck is sent to your RomM as a play session when it
  closes (which game, when, and how long it was really played: time with the handheld asleep doesn't count).
  RomM adds it to the game's play time, moves its last played and marks it as being played. If RomM can't be
  reached the session waits on the handheld and goes later; RomM never counts one twice. Sessions under a minute,
  or across a restart, aren't counted. **Send play time to RomM** on the home page turns it off. It only ever goes
  to your own RomM.
- **Your progress** on each game's page: set the game's status (playing, finished, completed 100%, retired, never
  playing), rating, completion, backlog and now playing, saved straight to RomM. The page also shows the time played
  on this handheld and when it was last played.
- **Storage and Make room.** The home page shows the free space on the drive games download to. **Make room** lists
  every game on this PC with the space it takes and when it was last played here, least recently played first (or
  biggest first); choose some and remove them together, each with the usual checks that its saves are safe on RomM.
- A game that won't fit in the free space says so on its page, with **Make room**, before you download it. The
  storage page then says when enough has been chosen.

### Needs

- Play time and **Your progress** need the `roms.user.write` permission on RomM's token. Tokens made for earlier
  versions don't have it: make a new token with it and pair again (everything else works without it, and play time
  waits on the handheld until then).

## 0.5.15 (2026-12-20)

### Added

- **Downloads that get cut off continue.** If the Wi-Fi drops, the handheld sleeps or RomM restarts part way, the
  download tries again by itself three times over about a minute, asking RomM only for the part that's missing.
  If it still can't finish, what arrived is kept and the game's page offers **Continue download** (or **Delete the
  unfinished download**). This works for games RomM keeps as one file and for each file of a Switch game with
  updates and DLC; multi-disc and other multi-file games, which RomM zips as it sends them, still start over. A
  file RomM has replaced in the meantime downloads from the start.
- **Cancel download** on a game's page while it downloads. The part downloaded so far is deleted.
- **Connect checks RomM's version** and says when it's older or newer than the versions RomM Deck is tested with
  (5.4 and 5.5). It still connects either way.

### Changed

- When RomM stops accepting the handheld's token (it expired or was revoked), the panel now says "RomM no longer
  accepts this device. Disconnect and pair again." instead of "RomM said 401". A token missing a permission says
  so too.
- An HTTPS certificate the handheld doesn't trust (usually a self-signed one) is explained in plain words, with
  what to do, instead of Python's SSL message. Certificates were, and still are, always checked.
- **Connect** refuses an address that can't work (no server name, a port that isn't a number, a scheme other than
  `http://` or `https://`) and says how to type it. An address without `http` in front still gets `https://`,
  now also when the server's name itself starts with "http".
- The logs say more: when `systemctl` can't run while a controller preset turns the motion server on or off, and
  when a file changed during a game but isn't counted as its save, with why.
- For real Wii Remotes in Game Mode, `launch.log` now also describes what Dolphin ran in, so a Game Mode start can
  be compared with a Desktop Mode one: whether it was Game Mode, a short list of Dolphin's session variables, the
  Dolphin flatpak's device access, the Bluetooth radio, and every Nintendo device with its driver and who has it open.

### Fixed

- A download that ended before RomM's stated size (the connection closed early with no error) was taken as a
  whole file. It's now treated as cut off.

### Maintenance

- The backend test is split into one module per area in `tests/backend/`; `tests/test_plugin.py` runs them in order.
- The tests also run on GitHub, for each push and pull request (`.github/workflows/test.yml`), so pull requests
  sent there get results.

## 0.5.14 (2026-12-14)

### Maintenance

The plugin now follows the layout and build of Decky's plugin template and the Decky store's rules (it still
isn't on the store). What it does is unchanged.

- The frontend is built the way Decky's template builds it: pnpm with a committed `pnpm-lock.yaml`, Rollup with
  Decky's preset (`@decky/rollup`), and Decky's own libraries `@decky/api` and `@decky/ui` instead of reaching
  into Decky Loader's internals directly. esbuild and `build.mjs` are gone. Commands are now `pnpm install`,
  `pnpm test` and `pnpm run package`; both CI systems install pnpm 12.29.0 and use the lockfile as it is.
  `dist/` now also holds `index.js.map`, so errors in Steam's console point at the right line of `src/`.
- The launcher scripts moved from `bin/` to `defaults/bin/`, where Decky's template keeps files beyond the build.
  The installed plugin is laid out exactly as before (`bin/romm_launch.py`), so existing Steam cards keep
  working, and the zip check now refuses a zip without them.
- `plugin.json` names a store image (the plugin's icon, on GitHub), which the Decky store requires.
- `LICENSE` lists this project's license first and the plugin template's original license after it, as the
  template asks.
- The backend uses Decky's `DECKY_PLUGIN_SETTINGS_DIR`, `DECKY_PLUGIN_LOG_DIR` and `DECKY_PLUGIN_RUNTIME_DIR`
  when they're set; the game launcher, which Steam starts without them, still finds the same folders.
- Added the template's `decky.pyi` (type hints for the backend's `decky` module; not shipped), and `.gitignore`
  entries for the Decky CLI and pnpm's store.

## 0.5.13 (2026-12-13)

### Fixed

- The release zip's `package.json` now names the plugin's repository, `https://github.com/soullink9/Decky-RomM_Deck`,
  so plugin listings such as DeckyHub can match an installed copy to this plugin, verify it and offer updates
  ([#1](https://github.com/soullink9/Decky-RomM_Deck/issues/1)). The zip check run by `npm run package` now refuses
  a zip without it. The plugin itself is unchanged.

## 0.5.12 (2026-12-13)

### Maintenance

Build and CI updates only; the plugin itself is unchanged.

- GitHub's release workflow uses `actions/setup-node` v7.2.0 (was v7.1.0), still pinned to an exact commit.
- Everything else was already the newest release and stays as it is: esbuild 0.28.2, `actions/checkout` v7.0.1,
  `actions/setup-python` v7.1.0, Node 26 (the current LTS; Node 27 is still in alpha) and the Gitea workflows'
  `python:3.10-trixie` and `node:26-trixie` images. The backend still uses only Python's standard library.

## 0.5.11 (2026-12-12)

### Fixed

- Opening a platform, collection or search works again with newer RomM servers. RomM now sends at most 1,000
  games per request and answered "RomM said 422" to the plugin's single big request; lists are now fetched
  1,000 games at a time.

## 0.5.10 (2026-11-29)

### Security

Fixes for the alerts from GitHub's code scanning. They all need a RomM server that sends harmful data; nothing
changes in how the plugin is used.

- Saves and states downloaded from RomM are only written where they can be this game's saves, the same check a
  file on this PC passes before it's synced. A save zip can't replace a game file (melonDS keeps saves next to
  the games) or another game's save, and a file it names is never taken as this game's and uploaded to RomM.
- Save downloads stop when they wouldn't fit on the disk (512 MB is always left free), like game downloads.
- RomM's platform folder name must be a plain folder name, and a game found on this PC must be in a platform
  folder inside Emulation/roms.
- RomM's game ids must be whole numbers before they're stored or used in a file path (the Steam page's
  screenshots).
- Switch updates and DLC that were already in the folder, and weren't downloaded for this game, are never
  replaced and never counted as the game's own, so Remove leaves them alone.
- The Steam page's Activity shows achievement badges only from RetroAchievements, over https.

## 0.5.9 (2026-11-25)

### Maintenance

Build and CI updates only; the plugin itself is unchanged.

- Tests, builds and releases run on Node 26 (the current LTS) instead of Node 22.
- The Gitea workflows' images move from Debian bookworm to trixie (`python:3.10-trixie`, `node:26-trixie`). The
  backend is still tested on Python 3.10, the version Decky runs it on.
- GitHub's release workflow uses `actions/checkout` v7.0.1, `actions/setup-python` v7.1.0 and
  `actions/setup-node` v7.1.0, still pinned to exact commits.
- esbuild stays at 0.28.2, already the newest release.

## 0.5.8 (2026-11-22)

### Security

Fixes from a security review. Nothing changes in how the plugin is used: plain `http` RomM servers on the home
network keep working, and Steam launch options of taken-over cards still run exactly as Steam would run them.

- The RomM token only goes to your RomM server. If RomM redirects a request to another host or port, the
  request goes there without it. Redirects to anything but `http`/`https` are refused.
- File names from RomM (games, Switch updates and DLC, BIOS files, single saves) must be plain names, with no
  folders in them.
- Zips from RomM are checked before anything is unpacked: absolute paths, `..`, links and special files, names
  that appear twice, and anything that would land outside the game's folder stop the download. Zipped saves are
  checked the same way before any of their files is used.
- Downloads stop when they wouldn't fit on the disk (512 MB is always left free), and a zip must fit once
  unpacked. JSON answers, cover art and screenshots, and save downloads have size limits.
- The same game can't download twice at once.
- The plugin's settings files (`settings.json` holds the token) are readable by your user only. Files written
  by an older version are made private when the plugin starts.
- Settings files and emulator settings are flushed to the disk before they replace the old ones, so a power
  loss can't leave an empty file. An emulator's settings file keeps its permissions.
- Saves are compared by SHA-256 instead of SHA-1. Saves synced by an older version aren't seen as changed: their
  SHA-1 is still recognised, and replaced at their next sync.
- Steam game page buttons open only your RomM server's pages, RetroAchievements, HowLongToBeat and YouTube, and
  RomM's ids in those links are escaped.
- The motion server ignores anything that doesn't come from the handheld itself.
- The pairing code (or token) is cleared from the setup page once it's been used.

### Development

- GitHub's release workflow pins its actions to exact commits. Gitea's workflows use no actions.
- esbuild is pinned to an exact version (0.28.2).
- New frontend test: `tests/test_links.mjs`.

## 0.5.7 (2026-11-16)

### Controller presets

- "Use my real Wii Remotes" also turns off Dolphin's Bluetooth passthrough for that game, since with passthrough
  on Dolphin ignores the real Wii Remote setting. Like the rest of the preset, it's on Dolphin's command line
  and leaves Dolphin's files alone.
- A game's own Dolphin settings (its Properties in Dolphin) that pick emulated Wii Remotes win over the preset.
  The popup now names such games, and `launch.log` has what they set.

## 0.5.6 (2026-11-15)

### Development

- The tests use free ports for the fake RomM server and the motion server, so the test and release workflows
  can run at once on a runner with host networking. The v0.5.5 release failed because both bound 127.0.0.1:8765.

## 0.5.5 (2026-11-15)

### Install

- The self-hosted Decky store names only GitHub: every download link and icon on the `store` branch is
  GitHub's, and Gitea's address is never written there, since Gitea's push mirror copies that branch to
  GitHub too. A new version appears in the store once its GitHub release has the zip (checked every hour),
  instead of linking to the Gitea release until then. The `PUBLIC_GITEA_URL` variable is gone, and the store
  no longer asks Gitea for its public address.
- The `store` branch is now a single commit, replaced (force-pushed) on every update, so links from earlier
  versions of the store don't stay in its history. A branch that still has history is replaced at the next
  hourly refresh.

## 0.5.4 (2026-11-14)

### Install

- The self-hosted Decky store sends the handheld to GitHub for downloads: each version links to its GitHub
  release as soon as GitHub has it (checked every hour), and to the Gitea release until then. The store list
  itself stays on Gitea, since GitHub can't serve one to Decky.
- The store is never published without the official Decky store's listing, so the handheld can't lose the
  official plugins or their updates. The official store is asked with its own user agent.
- `romm-deck.zip` is now byte-for-byte reproducible, so Gitea's and GitHub's builds of a release are identical.
- The store branch has a README saying what it is.
- The store's Gitea links use the address Gitea is published at, asked of Gitea itself, instead of the
  runner's internal address; no variable needed.

## 0.5.3 (2026-11-13)

Initial release: the first public beta of RomM Deck, a Decky Loader plugin for RomM and EmuDeck. The
[documentation](README.md#documentation) covers every feature below.

### Install

- Install from a link: Decky's **Install plugin from URL** with the address in the
  [installation guide](docs/Installation.md), which always gets the newest release, or the address in a
  release's notes for that version.
- Every `romm-deck.zip` is checked the way Decky's installer reads it before it's published.

### Library and downloads

- Browse your RomM server by platform, collection (regular and smart) or search, from the Quick Access menu.
- Download a game into the right `Emulation/roms` folder, with a Steam card, RomM's cover art and the
  same Steam collection Steam ROM Manager uses. Downloads keep going with the menu closed, and show
  on the home page with a progress bar.
- Switch updates and DLC download into the folder Ryujinx loads them from, not `roms/switch`.
- Games already in `Emulation/roms` are recognised (same file, same name in another format, Switch
  title id, or a matching name, only when exactly one file fits), including PS3 games kept as folders.
- Games whose RomM entry was deleted are moved to the RomM entry that matches their file, with their
  Steam card and save history.
- BIOS and firmware download from RomM into `Emulation/bios` (Switch keys also go to Ryujinx).

### Saves and save states

- Saves and save states sync with RomM: pulled before a game starts, pushed after it closes, plus
  Sync, Push to RomM and Pull from RomM on each game, and "Sync all saves now".
- Works however the game is closed, including Steam's "Exit game", a crash or a power-off.
- No version of a save is ever lost: conflicts and replaced copies are kept on RomM as
  `conflict-…` and `backup-…` files.
- Existing EmuDeck cards can sync saves too: the plugin takes them over and runs their original
  command, keeping names, artwork and playtime.
- Remove from this PC (one game, or several at once) only deletes anything once RomM holds an
  identical copy of every save. Shared memory cards are never deleted, and every deleted file is logged.
- Turn off "load the last state on start" in every emulator that has it.
- Popups in Game Mode when saves sync and when a controller preset goes on and off.

### Steam game pages

- For games with a RomM Deck card, Steam's game page shows RomM's description, developer, publisher,
  release date, rating, feature icons and every other detail RomM has.
- RomM's screenshots in the Screenshots section.
- An Activity list: your RomM notes, RetroAchievements unlocks and awards, saves and states in RomM,
  last played, and the last save sync.
- Game Info buttons link to the game in RomM, RetroAchievements, HowLongToBeat and its trailer.
- One switch on the home page turns all of it off.

### Controller presets

- Motion (gyro and tilt) from the ROG Ally / Xbox Ally's own sensor for Switch (Ryujinx), Wii U (Cemu)
  and 3DS (Azahar), served to the emulator while the game runs, with a one-time calibration.
- "Use my real Wii Remotes" for Wii (Dolphin), on any device, over Bluetooth or a Mayflash DolphinBar in mode 4.
  The setting goes on Dolphin's command line, which wins over EmuDeck's controller auto-mapping and changes
  nothing in Dolphin's files. A popup when the game starts says whether a Wii Remote sensor is usable, and a
  second one, half a minute in, says what the running Dolphin has: the setting, the sensor, another program
  holding it, and what Dolphin itself reported about Wii Remotes.
- Every setting a preset changes in a file is put back after the game, also after a crash, and changes you
  make in the emulator meanwhile are kept. Switching a preset during a game takes effect at the next launch.

### Panel

- Opens on the game whose Steam page you're on, or the one you're playing.
- Cover art in every list, status lines for downloads and saves.

### Repository

- Documentation under `docs/`, an [architecture overview](ARCHITECTURE.md), a [contributor guide](CONTRIBUTING.md)
  and a [code of conduct](CODE_OF_CONDUCT.md).
- Tests that run without Steam or Decky: the whole backend against a fake RomM server, the motion server, the
  frontend's Steam card handling, and the release scripts.
- Self-hosted first: a Gitea runner tests every push and publishes releases with nothing downloaded from GitHub
  (`.gitea/workflows/`), and the same release is published on GitHub when its tag arrives there.
- A Decky plugin store on the `store` branch: every release plus the official Decky store's listing, refreshed
  regularly, for a Decky that uses a self-hosted store. See
  [CONTRIBUTING](CONTRIBUTING.md#a-decky-store-on-gitea).
- A bug-report form and a brand icon (`assets/brand/`).

### Known limitations

- Ally motion aiming can feel slow or reversed in some games; the axis mapping for handheld
  orientation is still being worked on.
- Real Wii Remotes started from Game Mode don't connect on some setups, although choosing "Real Wii Remote" in
  Dolphin's own window works; the popups and `launch.log` help find out why.
- Steam game page features rely on Steam's internal UI, which can change with a Steam update; the
  plugin falls back to Steam's own page if anything doesn't match.
- RetroAchievements unlocks need a RomM API token with the `me.read` permission.
