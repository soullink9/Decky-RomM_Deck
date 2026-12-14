#!/bin/sh
# Makes romm-deck.zip, for Decky's "Install plugin from URL" (a release's download link) and "Install plugin
# from ZIP". Decky wants everything in one folder with plugin.json directly inside it; check_package.py checks
# the finished zip the way Decky reads it.
set -e
rm -rf build romm-deck.zip
mkdir -p build/romm-deck
cp -r plugin.json package.json main.py LICENSE README.md dist py_modules build/romm-deck/
# defaults/ holds files the plugin needs beyond the build (the launcher scripts in defaults/bin/); like Decky's
# own build, its contents go at the top of the plugin's folder, so the installed plugin has bin/romm_launch.py
cp -r defaults/. build/romm-deck/
find build -name '__pycache__' -prune -exec rm -rf {} +
# the same files always give the same zip, so Gitea's and GitHub's builds of a release are identical
# (scripts/build_zip.py says why that matters); Python only, so no `zip` to install on a runner
python3 scripts/build_zip.py build/romm-deck romm-deck.zip
python3 scripts/check_package.py romm-deck.zip
echo "made romm-deck.zip"
