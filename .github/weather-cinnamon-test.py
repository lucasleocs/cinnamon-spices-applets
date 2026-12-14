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
    call("a.loop.Stop(); return true;")
    assert wait_for(f"!{app}.loop.runningRefresh", 35), "Refresh did not settle"
    # Both versions render precisely the same synthetic weather object, with real Luxon dates.
    fixture_date = os.environ["WEATHER_FIXTURE_DATE"]
    applied = call("""const DT = global.weatherTestDateTime;
        const date = DT.fromISO(""" + json.dumps(fixture_date) + """, {zone:"UTC"});
        if (!date.isValid) throw Error("Invalid fixture date");
        const condition = {main:"Overcast", description:"Overcast", icons:["weather-overcast"], customIcon:"cloudy-symbolic"};
        const weather = {
            date, coord:{lat:51.5085,lon:-0.1257},
            location:{city:"London",country:"United Kingdom",timeZone:"UTC"},
            sunrise:date.startOf("day").plus({hours:8}), sunset:date.startOf("day").plus({hours:16}),
            wind:{speed:4.4,degree:45}, uvIndex:1, temperature:285.15,
            pressure:1017.3, humidity:74, dewPoint:281.15, condition,
            forecasts:Array.from({length:7}, (_,i)=>({date:date.plus({days:i}),temp_min:281.15+i%3,temp_max:286.15+i%3,condition})),
            hourlyForecasts:Array.from({length:48}, (_,i)=>({date:date.plus({hours:i}),temp:285.15-i%4,condition,precipitation:{type:"rain",volume:i%3/10,chance:20+i%3*10}}))
        };
        a.currentWeatherInfo = weather;
        return !!(a.ui.Display(weather,a.config,a.Provider) && a.DisplayWeather(weather));""")
    assert applied, "Fixture display failed"
    print("FIXTURE_DATE", fixture_date, flush=True)
    call("a.ui.menu.open(false); return true;")
    time.sleep(2)
    baseline = None
    report = {"fixtureDate": fixture_date, "states": {}}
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
    call('global.log("WEATHER_TEST_EXPAND"); void a.ui.ToggleHourlyWeather(); return true;')
    time.sleep(2)
    screenshot("hourly")
    assert call("return a.ui.HourlyWeather.Toggled;"), "Hourly toggle did not expand"
    call('global.log("WEATHER_TEST_COLLAPSE"); void a.ui.ToggleHourlyWeather(); return true;')
    time.sleep(2)
    assert not call("return a.ui.HourlyWeather.Toggled;"), "Hourly toggle did not collapse"
    call('global.log("WEATHER_TEST_COLLAPSED"); return true;')
    print("PASS: candidate geometry unchanged; rebuild preserves status." if candidate else "PASS: upstream comparison captured.", flush=True)
finally:
    try: screenshot("final")
    except Exception: pass
