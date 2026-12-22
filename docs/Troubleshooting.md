# Troubleshooting

## Logs

| Log | What's in it |
|---|---|
| Decky's log for RomM Deck: `~/homebrew/logs/romm-deck/` (the newest `.log` file) | The plugin itself: pairing, downloads, syncs from the panel, Steam page details |
| `~/homebrew/logs/romm-deck/launch.log` | Every game start: the save pull and push, the exact command run, and the emulator's own messages |
| `~/homebrew/logs/romm-deck/motion.log` | The motion server, while a motion preset is on |
| `~/homebrew/logs/romm-deck/removed.log` | Every file the plugin has ever deleted, with the time |

Before sharing a log, remove your RomM address and anything else private.

## Common questions

**The panel only says "RomM Deck didn't start".**
The plugin's Python side didn't load. Restart the handheld (which restarts Decky), or reinstall the
plugin. The reason is in Decky's log for RomM Deck.

**"Couldn't reach RomM" or a connection error.**
Check the handheld can reach RomM's address (open it in Steam's browser). Use the address exactly as you'd type
it in a browser, including `http://` and the port if RomM isn't on 443. Pairing codes expire after 60 seconds:
make a new one if pairing fails. Games on this PC still open and play meanwhile.

**"RomM no longer accepts this device".**
The token expired or was deleted in RomM's web UI. Press **Disconnect** on the home page (twice), then pair again with
a new code. "Its token is missing a permission" means the token works but can't do that one thing: give it the
permissions in [Installation](Installation.md#the-romm-token), or make a new token, and pair again.

**"RomM's HTTPS certificate isn't trusted".**
RomM uses a certificate the handheld doesn't trust, usually a self-signed one. Use RomM's `http://` address on
your home network instead, or give RomM a certificate from a public authority (for example Let's Encrypt).

**A game I already have doesn't show as on this PC.**
Run **On this PC → Find games already on this PC**. If it still isn't found, the file's name is too different
from RomM's, or two files could be the same game, in which case the plugin won't guess. Rename the file to
RomM's file name. See [Library and Downloads](Library-and-Downloads.md#games-already-on-the-pc).

**A game doesn't start from its card.**
`launch.log` shows the command and what the emulator said. The most common reasons are an emulator not
installed in EmuDeck, or missing BIOS files (**Get <platform> BIOS** on the game's page).

**My saves didn't sync.**
The game page says when the last sync was and why it failed. "Saves not synced yet" means the game hasn't been
played through RomM Deck yet: start it from its card once. Saves for Xbox games aren't synced (see
[Platforms and Emulators](Platforms-and-Emulators.md)).

**"RomM's saves for this game are from …, which this PC doesn't use".**
RomM has saves for this game from a different emulator (another device or app). They're left alone; nothing is
overwritten.

**Remove says a save "didn't reach RomM".**
Nothing was deleted. Press **Sync** on the game's page, then try again. If it keeps happening, check that the
token has the `assets.write` permission.

**A game loads an old save state instead of my save.**
Press **Turn off auto-load states** on the home page. See
[Saves and States](Saves-and-States.md#auto-load-states).

**Motion doesn't work, or "Controller preset not applied".**
The popup when the game starts says why. Usually it's **Calibrate motion** (on the game's page) that's needed.
If another program is using the motion port, the popup says so too. See
[Controller Presets](Controller-Presets.md).

**Wii: the game uses an emulated Wii Remote, not my real ones.**
"Use my real Wii Remotes" works for Wii games started from a RomM Deck card (or an EmuDeck card RomM Deck has
taken over, as long as it runs EmuDeck's Dolphin launcher), and only while it's turned on in that game's page.
Turning it on or off during a game takes effect the next time the game starts. There are two popups to go by.

When the game starts, *Controller preset on* says what's plugged in. No such popup means the preset wasn't used
for that launch.

- *a DolphinBar has to be in mode 4*: no Wii Remote sensor in Wii Remote mode is plugged in. On a Mayflash
  DolphinBar, press its mode button until the LED for mode 4 lights. In modes 1 to 3 it turns the remote into a
  mouse, keyboard or gamepad, which then moves an emulated remote.
- *on the USB sensor*: Dolphin can use the DolphinBar; press 1+2 (or the DolphinBar's sync button) on each remote.
- *Dolphin isn't allowed to open the Wii Remote sensor on USB*: the system doesn't let apps use the DolphinBar's
  Wii Remote slots, so remotes on it can't connect. Remotes over Bluetooth still can.
- *Dolphin's own settings for <game id>.ini choose emulated remotes*: that game has its own Wii Remote setting in
  Dolphin (right-click the game, **Properties**), which wins over the preset. Clear Wii Remote 1-4 there, or set
  them to Real Wii Remote.

About half a minute in, a second popup says what RomM Deck found in the Dolphin that's actually running, then
what Dolphin itself reported (the preset switches on Dolphin's Wii Remote messages for that game):

| The popup says | What it means |
|---|---|
| *…and has the USB sensor open* | Dolphin is set up and using the DolphinBar |
| *…hasn't opened the USB sensor yet* | Dolphin is set up but hasn't connected to the DolphinBar: press 1+2, check mode 4 |
| *…but steam also has the Wii Remote sensor open* | Another program is using the DolphinBar too and can take the remotes' signals first |
| *…the Wii Remote sensor's device file can't be opened* | The system has hidden the DolphinBar from apps, or doesn't allow them to use it |
| *Dolphin was started without the real Wii Remote setting* | The card started Dolphin some other way than EmuDeck's launcher: start it from its RomM Deck card |
| *Dolphin found a Wii Remote* | Dolphin has a remote; press 1+2 if the game doesn't respond yet |
| *Dolphin hasn't seen a Wii Remote yet* | No remote has answered: press 1+2 (or the sync button), check mode 4 |
| *Dolphin isn't allowed to open the Wii Remote sensor* | Dolphin itself was refused the DolphinBar |
| *The remote is paired with the system's Bluetooth* | Linux's own Wii Remote driver has it: forget it in Bluetooth settings |

`launch.log` has the details: Dolphin's command line, which programs had each DolphinBar slot open, and every
Wii Remote message Dolphin wrote. It also describes what Dolphin ran in, to compare a start from Game Mode with
one from Desktop Mode: whether gamescope (Game Mode) was running, a short list of Dolphin's session variables
(the names only, for ones that hold addresses), the Dolphin flatpak's device access, whether the Bluetooth radio
is blocked, and every Nintendo device the system sees (USB or Bluetooth) with its kernel driver and which
programs have it open. Search `launch.log` for `Wii Remote check:`.

**Installing from a URL stops at "Parsing zip file".**
Decky got something that isn't the plugin's zip. Use the address in
[Installation](Installation.md#installing-the-plugin), which ends in `/romm-deck.zip`; the address of a
release's page doesn't work. A pre-release isn't the latest release, so use the address in its release notes.

**A game isn't in any Steam collection.**
Press **Check for games without a collection** on the home page; the popup says what it did. If Steam wouldn't take
a game, the reason is in Decky's log for RomM Deck, on a line starting with `Steam collections:`. A dynamic
collection with the platform's name can't be added to, because Steam fills it itself: rename that one.

**My EmuDeck card went back to its old command.**
Steam ROM Manager puts its own commands back when it runs. RomM Deck takes the card back the next time it loads,
or press **Sync saves on all my Steam cards**.

## Steam game pages

If RomM's details, buttons or Activity don't show on a game's page:

1. Check **RomM details on Steam game pages** is on (home page).
2. The details arrive in the background the first time: close and reopen the page after a few seconds.
3. Check the card is a RomM Deck card (the game's panel page shows it as on this PC).
4. Look in Decky's log for RomM Deck for a line starting with `Steam page:`. It describes what the plugin found
   on Steam's page when it couldn't find its place; include it when you report the problem.

## Known issues

- **Gyro aiming** can feel slow or reversed in some games. See
  [Controller Presets](Controller-Presets.md#known-limitations).
- **Real Wii Remotes from Game Mode**: on some setups Dolphin still uses an emulated remote when the game is
  started from Steam, while choosing "Real Wii Remote" in Dolphin's own window works. The cause is still being
  found; the popups above and `launch.log` help pin it down.
- **Steam updates** can change Steam's internal page code. The Steam page features then fall back to Steam's
  normal page until the plugin is updated.

## Reporting a problem

[Open an issue](https://github.com/soullink9/Decky-RomM_Deck/issues/new/choose) and fill in the form. Include
your device, Decky Loader, RomM and RomM Deck versions, and the relevant log lines.
