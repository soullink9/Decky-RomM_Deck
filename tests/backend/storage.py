"""The storage page: free space, what each game takes, and what's been played least recently."""
from backend.harness import *
from romm_deck import plays


async def run():
    s = await P.storage()
    drives = s["drives"]
    check(len(drives) == 1 and drives[0]["label"] == "Games" and drives[0]["free_mb"] > 0
          and drives[0]["total_mb"] >= drives[0]["free_mb"],
          f"free space on the drive games go to (the DLC folder on the same drive isn't listed twice): {drives}")
    games = {g["id"]: g for g in s["games"]}
    check(set(games) == {int(k) for k in config.load("installed")}, "every game on this PC is listed")
    one = config.load("installed")["1"]
    check(games[1]["size_mb"] == round(Path(one["path"]).stat().st_size / 1048576, 1), "a one-file game's size")
    folder_game = next((rid for rid, g in config.load("installed").items() if Path(g["path"]).is_dir()), None)
    if folder_game:
        real = sum(f.stat().st_size for f in Path(config.load("installed")[folder_game]["path"]).rglob("*") if f.is_file())
        check(games[int(folder_game)]["size_mb"] == round(real / 1048576, 1), "a game in a folder: everything in it")
    check(games[1]["last_played"] > 0 and games[1]["played_s"] > 0, "when it was last played here, and for how long")
    order = [g["last_played"] for g in s["games"]]
    check(order == sorted(order), f"least recently played first (never played here first of all): {order}")

    # a game that won't fit says so before it downloads
    g = await P.game(52)
    check(isinstance(g["free_mb"], int) and g["free_mb"] > 0, f"a game not on this PC: free space where it would go: {g['free_mb']}")
    g = await P.game(1)
    check(g["free_mb"] is None, "(a game already here: not needed)")

    # sizes don't count what a link points to elsewhere
    big = FAKE / "elsewhere.bin"; big.write_bytes(b"x" * 3_000_000)
    with config.editing("installed") as inst:
        inst["1"]["extras"] = [str(FAKE / "link-to-elsewhere")]
    (FAKE / "link-to-elsewhere").symlink_to(big)
    s = await P.storage()
    check(next(x for x in s["games"] if x["id"] == 1)["size_mb"] == games[1]["size_mb"], "a link isn't counted as the game's space")
    with config.editing("installed") as inst:
        inst["1"].pop("extras")
