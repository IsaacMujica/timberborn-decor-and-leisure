#!/usr/bin/env bash
# Writes blueprints, icons and texts into DecorAndLeisure/, builds the small toolbar group DLL, checks, and zips to dist/.
# Needs Git Bash on Windows, and the icon parts that tools/build_models.py writes first.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd -W)"; MOD="${MOD:-$HERE/../DecorAndLeisure}"; TOOLS="$HERE/../tools"
MANAGED="${TIMBERBORN_MANAGED:?set TIMBERBORN_MANAGED to Timberborn_Data/Managed}"
VER=$(python -c "import re;print(re.search(r'\"Version\": \"([0-9.]+)\"', open(r'$TOOLS/build_blueprints.py',encoding='utf-8').read()).group(1))")
cd "$TOOLS"
python build_blueprints.py "$MOD"                     # blueprints, icons (group icon too), csv, manifest
python "$HERE/toolbar_group.py" make "$MOD" --id DecorAndLeisure --order 112 --name-key DecorAndLeisure.ToolGroup \
  --icon Sprites/DecorAndLeisure/ToolGroup --list "$HERE/ToolbarGroup.txt"
dotnet build "$HERE/DecorAndLeisure.ToolbarGroup.csproj" -c Release -o "$HERE/bin" -p:TimberbornManagedDirectory="$MANAGED"
cp "$HERE/bin/DecorAndLeisure.ToolbarGroup.dll" "$MOD/"
python check_mod.py "$MOD" "${STOCK_BLUEPRINTS:?set STOCK_BLUEPRINTS to the extracted Modding/Blueprints.zip}" "$MANAGED/../resources.assets"
python "$HERE/toolbar_group.py" check "$MOD" --list "$HERE/ToolbarGroup.txt"
mkdir -p "$HERE/../dist"
(cd "$MOD/.." && python -c "import shutil;shutil.make_archive(r'$HERE/../dist/DecorAndLeisure-$VER','zip','.','DecorAndLeisure')")
sha256sum "$HERE/../dist/DecorAndLeisure-$VER.zip"
