import json, os, pathlib, subprocess, time
from gi.repository import Gio, GLib

out = pathlib.Path(os.environ["EVIDENCE"])
candidate = os.environ.get("WEATHER_TEST_VARIANT", "candidate") == "candidate"
app = 'imports.ui.appletManager.get_object_for_instance("42")'
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
def ev(code):
    result = bus.call_sync("org.Cinnamon", "/org/Cinnamon", "org.Cinnamon", "Eval",
        GLib.Variant("(s)", (code,)), GLib.VariantType.new("(bs)"),
        Gio.DBusCallFlags.NONE, 5000, None)
    ok, value = result.unpack()
    if not ok:
        raise RuntimeError(f"Cinnamon Eval failed: {code}: {value}")
    return json.loads(value) if value else None

def wait_for(code, seconds=60):
    end = time.monotonic()+seconds
    last = None
    while time.monotonic()<end:
        try:
            if ev(code): return True
        except Exception as exc:
            last = exc
        time.sleep(1)
    print("wait timed out:", code, last, flush=True)
    return False

def call(body):
    return ev(f"(() => {{ const a = {app}; const b = a.ui.Bar; {body} }})()")

def screenshot(name):
    time.sleep(1)
    subprocess.run(["import", "-window", "root", str(out/(name+".png"))], check=True)

def measure():
    return call("""const rect = actor => [...actor.get_transformed_position(), ...actor.get_transformed_size()].map(x=>Math.round(x*10)/10);
        const children=b.Actor.get_children(), slot=children[3];
        return {popup:rect(a.ui.menu.actor), bar:rect(b.Actor), arrow:rect(b.hourlyButton.actor), credit:rect(b.providerCreditButton.actor), slot:rect(slot), childCount:children.length, opacity:slot.get_children().map(x=>x.opacity), visible:slot.get_children().map(x=>x.visible), arrowVisible:b.hourlyButton.actor.visible};""")

try:
    assert wait_for(f"!!({app} && {app}.ui && {app}.ui.Bar)", 60), "Applet did not load"
    print("Applet loaded", flush=True)
    live = wait_for(f"!!{app}.CurrentData", 35)
    assert live, "Live provider data unavailable; comparison would be inconclusive"
    print("Live provider data:", live, flush=True)
    # Stop background refresh so only the selected indicator state changes.
    call("a.loop.Stop(); return true;")
    assert wait_for(f"!{app}.loop.runningRefresh", 35), "Refresh did not settle"
    call("a.ui.menu.open(false); return true;")
    time.sleep(2)
    baseline = None
    report = {"liveWeather": live, "states": {}}
    states = [
        ("success", "a.ui.ShowRefreshResult(true)", [255,0,0]),
        ("progress", "a.ui.ShowRefreshProgress()", [0,255,0]),
        ("error", "a.ui.ShowRefreshResult(false)", [0,0,255])
    ] if candidate else [
        ("idle", "a.ui.HideRefreshIcon()", []),
        ("progress", "a.ui.ShowRefreshIcon()", []),
        ("idle-again", "a.ui.HideRefreshIcon()", [])
    ]
    for name, action, opacity in states:
        call(action+"; return true;")
        time.sleep(1)
        m = measure()
        report["states"][name] = m
        print(name, m, flush=True)
        screenshot(name)
        (out/"geometry.json").write_text(json.dumps(report, indent=2))
        assert m["childCount"] == 4
        assert m["arrowVisible"] and m["arrow"][2] > 0 and m["popup"][2] > 0
        if candidate:
            assert m["opacity"] == opacity and all(m["visible"])
            assert m["slot"][2] > 0 and m["slot"][3] > 0
            geometry = {k:m[k] for k in ("popup","bar","arrow","credit","slot")}
            if baseline is None: baseline=geometry
            else: assert geometry == baseline, (name, baseline, geometry)
    call("b.Rebuild(a.config); b.Display(a.CurrentData,a.Provider,a.config,true); return true;")
    time.sleep(1)
    credit = call("return b.providerCreditButton.actor.label;")
    assert credit and "undefined" not in credit and "Open-Meteo" in credit, credit
    report["rebuiltCredit"] = credit
    (out/"geometry.json").write_text(json.dumps(report, indent=2))
    if candidate:
        assert measure()["opacity"] == [0,0,255], "Rebuild lost indicator state"
    screenshot("rebuilt")
    if live:
        call("void a.ui.ToggleHourlyWeather(); return true;")
        time.sleep(2)
        screenshot("hourly")
        assert call("return a.ui.HourlyWeather.Toggled;"), "Hourly toggle did not expand"
        call("void a.ui.ToggleHourlyWeather(); return true;")
        time.sleep(2)
        assert not call("return a.ui.HourlyWeather.Toggled;"), "Hourly toggle did not collapse"
    print("PASS: candidate geometry unchanged; rebuild preserves status." if candidate else "PASS: upstream comparison captured.", flush=True)
finally:
    try: screenshot("final")
    except Exception: pass
