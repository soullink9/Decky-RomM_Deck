# Play Time and Progress

RomM keeps, for each of your games, how long you've played it and a few things you set yourself: a status,
whether it's in your backlog or being played now, a rating and how far through you are. RomM Deck sends your
play time there and lets you change the rest from a game's page, so RomM shows what you do on the handheld too.

This needs the `roms.user.write` permission on RomM's token ([Installation](Installation.md#the-romm-token)).

## Play time

Every game you play through RomM Deck (a card it made, or one it took over) counts as a play session from
the moment the game starts until it closes:

- **Time asleep doesn't count.** Put the handheld to sleep mid-game and only the time awake is play time.
- Sessions under a minute (a game that didn't start, a quick look) aren't counted.
- A game left running when the handheld turned off or crashed isn't counted, since when it ended isn't known.

After the game closes, with its saves, the session goes to RomM. RomM adds it to the game's play time, moves
its **last played** and marks it **now playing** (and a game marked finished as playing again), as it does for
its own web player. If RomM can't be reached, or the token doesn't have `roms.user.write` yet, the session waits
on the handheld and goes with the next game, **Sync all saves now**, or the next time the plugin starts. RomM
ignores a session it already has, so nothing is ever counted twice.

The game's page shows the time played on this handheld and when you last played it here (and when you last
played it anywhere, if that was elsewhere). The [storage page](Library-and-Downloads.md#storage-and-making-room)
uses the same to list games you haven't played in a while first.

**Send play time to RomM** (home page, under RomM) turns sending off. Play time is still counted on the handheld,
and anything waiting is dropped instead of sent. It's only ever sent to your own RomM server.

## Your progress

Each game's page has **Your progress**, read from and saved straight to RomM:

| Setting | What it is |
|---|---|
| **Status** | None, Playing (not finished), Finished, Completed 100%, Retired or Never playing |
| **Rating** | 1 to 10, or not rated |
| **Completion** | How far through you are, in steps of 10% |
| **Backlog** | On your list to play |
| **Now playing** | RomM turns this on when you play the game; turn it off when you're done with it |

These are the same as in RomM's web UI, so a change on either side shows on the other.
