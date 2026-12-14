#!/usr/bin/env bash
set -euo pipefail
UUID=weather@mockturtl
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-$(mktemp -d)}"
mkdir -p "$HOME/.local/share/cinnamon/applets" "$HOME/.config/cinnamon/spices/$UUID"
cp -a "$UUID/files/$UUID" "$HOME/.local/share/cinnamon/applets/"
# Instrument only the disposable installed copy, never the tracked bundle.
# Preconfigure a known public location, without using runner IP geolocation.
python3 - <<'PY'
import json, pathlib
uuid = "weather@mockturtl"
root = pathlib.Path.home()/".local/share/cinnamon/applets"/uuid
bundle = root/"3.8/weather-applet.js"
source = bundle.read_text()
anchor = "function main(metadata, orientation, panelHeight, instanceId) {"
assert source.count(anchor) == 1 and "class DateTime {" in source
# Expose the real Luxon class and avoid background provider calls in this UI-only test.
bundle.write_text(source.replace(anchor, "global.weatherTestDateTime = DateTime;\nWeatherLoop.prototype.Start = async function() {};\n" + anchor, 1))
schema = json.loads((root/"3.8/settings-schema.json").read_text())
for key, value in schema.items():
    if "default" in value: value["value"] = value["default"]
schema["manualLocation"]["value"] = True
schema["location"]["value"] = "51.5085,-0.1257"
schema["dataService"]["value"] = "OpenMeteo"
dest = pathlib.Path.home()/".config/cinnamon/spices"/uuid/"42.json"
dest.write_text(json.dumps(schema))
PY
gsettings set org.cinnamon panels-enabled "['1:0:bottom']"
gsettings set org.cinnamon enabled-applets "['panel1:right:0:$UUID:42']"
gsettings set org.cinnamon next-applet-id 43
gsettings set org.cinnamon development-tools true
cinnamon --replace >"$EVIDENCE/cinnamon.log" 2>&1 &
shell_pid=$!
trap 'kill "$shell_pid" 2>/dev/null || true' EXIT
/usr/bin/python3 .github/weather-cinnamon-test.py 2>&1 | tee "$EVIDENCE/test.log"
