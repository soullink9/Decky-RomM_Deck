"""End-to-end test of the plugin against the fake RomM, in a fake home folder.

The checks live in tests/backend/, one module per area. They run in this order, as one story: each step picks up
the games, saves and settings the steps before it left behind, so a step can't be run on its own.
"""
import asyncio, shutil, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from backend import harness  # builds the fake home and loads the plugin
from backend import (downloads, save_sync, game_pages, steam_cards, removing_games, controller_presets,
                     running_games, interrupted_downloads, play_time, storage, offline, security)

STEPS = [downloads, save_sync, game_pages, steam_cards, removing_games, controller_presets, running_games, interrupted_downloads, play_time, storage, offline, security]


async def run_all():
    for step in STEPS:
        print(f"\n# {step.__doc__}")
        await step.run()

asyncio.run(run_all())
print(f"\n{harness.failures} failures")
if harness.failures:
    print(f"(the fake home is kept for a look: {harness.FAKE})")
else:
    shutil.rmtree(harness.FAKE, ignore_errors=True)
sys.exit(1 if harness.failures else 0)
