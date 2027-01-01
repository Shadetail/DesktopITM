"""Tests for DesktopITM.ahk. Run: python tests/run_tests.py  (Windows, AutoHotkey v1.1, about 4 s)

Runs altered copies of the script from a temp folder, so a running DesktopITM is left alone.
- curve: compares the generated tables with an independent calculation; touches no display.
- logic: plays through the hotkeys and the background check on three simulated displays.
- flow:  on every real HDR display with a neutral table, runs on / dropped by Windows / step / off /
         exit-while-on with a lift of about 0.5%, which is not visible. Other displays are skipped.
         NVIDIA's reference mode is faked here, because really switching it makes Windows re-read the
         display's modes.
- mode:  reads NVIDIA's real color mode of each display and changes nothing.
Everything runs in parallel; each flow test only touches its own display.
"""
import ctypes
import os
import pathlib
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
AHK = os.environ.get("AHK_EXE", r"C:\Program Files\AutoHotkey\AutoHotkey.exe")
SRC = (ROOT / "DesktopITM.ahk").read_text(encoding="utf-8")
TIMER = "SetTimer, Watch, 500\n"

gdi = ctypes.WinDLL("gdi32")
gdi.CreateDCW.restype = ctypes.c_void_p
gdi.CreateDCW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_void_p]
gdi.GetDeviceGammaRamp.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
gdi.DeleteDC.argtypes = [ctypes.c_void_p]

FAKE_NVIDIA = ('global FakeMode := {}, FakeOk := true\n', r'''
ColorMode(dev) {
    return FakeMode.HasKey(dev) ? FakeMode[dev] : 4
}
SetColorMode(dev, mode) {
    Log("MODE " dev " " mode)
    if FakeOk
        FakeMode[dev] := mode = 1 ? 4 : mode
    return FakeOk
}
''')
FAKE_DISPLAYS = ('global FakeMouse := "A", FakeTables := {}, FakeHdr := {}, FakeWhite := {}, Writes := {}, PressDuringRead := false\n', r'''
DeviceUnderMouse() {
    return FakeMouse
}
ReadDisplay(dev, ByRef hdr, ByRef white) {
    hdr := FakeHdr[dev], white := FakeWhite[dev]
    return FakeHdr.HasKey(dev)
}
ReadTable(dev) {
    if PressDuringRead {                ; the hotkey interrupts the background check right here
        PressDuringRead := false
        Toggle()
    }
    return FakeTables[dev].Clone()
}
WriteTable(dev, t) {
    FakeTables[dev] := t.Clone()
    Writes[dev] += 1
    return true
}
''')


def swap(text, old, new):
    assert text.count(old) == 1, f"{old!r} found {text.count(old)} times"
    return text.replace(old, new)


def read_ramp(dev):
    dc = gdi.CreateDCW(None, dev, None, None)
    if not dc:
        return None
    ramp = (ctypes.c_ushort * 768)()
    ok = gdi.GetDeviceGammaRamp(dc, ramp)
    gdi.DeleteDC(dc)
    return list(ramp) if ok else None


def run_copy(folder, name, body, changes=(), fake_nvidia=True, fake_displays=False, ahk=AHK):
    """Run the script with its hotkeys removed and `body` in place of idling; return the lines it wrote.

    With simulated displays the background check doesn't run by itself; `body` calls Watch().
    """
    text, start, functions = SRC, "" if fake_displays else TIMER, ""
    for wanted, (setup, fakes) in ((fake_nvidia, FAKE_NVIDIA), (fake_displays, FAKE_DISPLAYS)):
        if wanted:
            start, functions = setup + start, functions + fakes
            for line in fakes.split("\n"):
                if line.endswith(") {") and not line.startswith(" "):
                    text = swap(text, "\n" + line, "\nReal" + line)
    text = swap(text, TIMER + "return\n", start + body + "\nExitApp\n\nLog(text) {\n"
                '    FileAppend, % text "`n", % A_ScriptDir "\\out.txt"\n}\n' + functions)
    text = "\n".join(line for line in text.split("\n") if not line.startswith("^!"))
    text = swap(text, "    ToolTip, %text%\n    SetTimer, OsdOff, % -ms\n", '    Log("OSD " StrReplace(text, "`n", " "))\n')
    text = text.replace('WinExist("A")', "1")       # don't react to whatever the user is doing
    for old, new in changes:
        text = swap(text, old, new)
    folder = folder / name
    folder.mkdir()
    (folder / "test.ahk").write_text(text, encoding="utf-8", newline="\n")
    done = subprocess.run([ahk, "/ErrorStdOut", str(folder / "test.ahk")], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0 and not done.stdout.strip(), f"{name}: {done.stdout}"
    return (folder / "out.txt").read_text(encoding="utf-8-sig").splitlines()


M1, M2, C1, C2, C3 = 2610 / 16384, 2523 / 32, 3424 / 4096, 2413 / 128, 2392 / 128


def pq_enc(nits):
    y = (nits / 10000) ** M1
    return ((C1 + C2 * y) / (1 + C3 * y)) ** M2


def pq_dec(code):
    p = code ** (1 / M2)
    return 10000 * (max(p - C1, 0) / (C2 - C3 * p)) ** (1 / M1)


def lookup(lut, code):
    i = min(int(code * 255), 254)
    return lut[i] + (lut[i + 1] - lut[i]) * (code * 255 - i)


def test_curve(folder):
    body = r'''
for _, s in [[80, 1000, 1.0], [80, 1800, 2.0], [80, 160, 4.0], [80, 500, 0.5], [200, 1000, 1.5], [480, 630, 1.0]
    , [80, 4000, 1.0], [80, 8000, 1.0], [80, 10000, 1.0], [80, 10000, 0.5], [80, 10000, 4.0], [100, 10000, 1.0], [203, 10000, 1.0]] {
    t := CurveTable(s[1], s[2], s[3])
    line := "CURVE " s[1] " " s[2] " " s[3] " " WhiteLands(t, s[1])
    for i, value in t
        line .= " " value
    Log(line)
}
'''
    lines = run_copy(folder, "curve", body, fake_displays=True)
    assert len(lines) == 13, lines
    for line in (x.split() for x in lines):
        white, peak, shape, told = map(float, line[1:5])
        name = f"white {white:.0f}, peak {peak:.0f}, shape {shape}"
        table = [int(x) for x in line[5:]]
        assert len(table) == 768 and table[:256] == table[256:512] == table[512:], f"{name}: channels differ"
        raw = table[:256]
        lut = [x / 65535 for x in raw]
        assert lut == sorted(lut), f"{name}: not monotonic"
        assert max((x >> 8) - i for i, x in enumerate(raw)) <= 128, f"{name}: Windows would refuse this"
        lands = pq_dec(lookup(lut, pq_enc(white)))
        assert abs(lands - told) < 1, f"{name}: the script thinks white lands at {told:.0f}, not {lands:.0f}"
        above = int(pq_enc(white) * 255) + 1        # the entry just above SDR white
        capped = raw[above] == min(65535, (above + 128) * 256 + 255)
        assert lands < peak * 1.002, f"{name}: white lands at {lands:.0f}"
        # White may only fall short of the peak when the table has no room left (near 10,000 nits).
        assert lands > peak * 0.998 or (capped and peak > 5000), f"{name}: white lands at {lands:.0f}"
        worst = 0
        for step in range(1, 1000):
            level = step / 1000
            want = pq_enc(white * level * (peak / white) ** (level ** shape))
            worst = max(worst, abs(lookup(lut, pq_enc(white * level)) - want) * 4095)
        assert worst < 4 or capped, f"{name}: off by {worst:.1f} 12-bit steps"
        print(f"  curve ok: {name}: white lands at {lands:.0f} nits, worst error {worst:.2f} 12-bit steps")
    return "curve: passed"


# What happens, then how the displays should look. A and B are HDR, C is SDR. A starts in NVIDIA's reference
# mode ("ref"), B with a calibration table ("cal"). "-" is a neutral table, a number is where SDR white lands.
LOGIC = [
    ("start", "", "A - ref | B cal | C -"),
    ("on for A, lifts its reference mode", 'FakeMouse := "A", Toggle()', "A 1000 | B cal | C -"),
    ("on for B, A stays on", 'FakeMouse := "B", Toggle()', "A 1000 | B 1000 | C -"),
    ("wheel on B changes only B", "StepPeak(1)", "A 1000 | B 1250 | C -"),
    ("wheel on A changes only A", 'FakeMouse := "A", StepPeak(-1)', "A 800 | B 1250 | C -"),
    ("off for A, back to reference mode", "Toggle()", "A - ref | B 1250 | C -"),
    ("wheel while A is off", "StepPeak(-1)", "A - ref | B 1250 | C -"),
    ("on for A with its own peak", "Toggle()", "A 630 | B 1250 | C -"),
    ("nothing happens on the SDR display", 'FakeMouse := "C", Toggle(), StepPeak(1), StepShape(1)', "A 630 | B 1250 | C -"),
    ("reference mode switched on by hand for A", "FakeMode.A := 2, Watch()", "A - ref | B 1250 | C -"),
    ("Windows drops B's table", "FakeTables.B := NeutralTable(), Watch()", "A - ref | B 1250 | C -"),
    ("B leaves HDR", "FakeHdr.B := false, Watch()", "A - ref | B cal | C -"),
    ("on for B again", 'FakeHdr.B := true, FakeMouse := "B", Toggle()', "A - ref | B 1250 | C -"),
    ("SDR brightness of B goes to 200 nits", "FakeWhite.B := 200, Watch()", "A - ref | B 1250 | C -"),
    ("the peak stays above an SDR white of 480", "FakeWhite.B := 480, StepPeak(-30)", "A - ref | B 630 | C -"),
    ("off for B", "Toggle(), FakeWhite.B := 80", "A - ref | B cal | C -"),
    ("the driver won't leave reference mode", 'FakeOk := false, FakeMouse := "A", Toggle()', "A - ref | B cal | C -"),
    ("leftover curve of a killed copy", "FakeOk := true, FakeTables.A := CurveTable(80, 1000, 1), Toggle(), Toggle()", "A - ref | B cal | C -"),
    ("hotkey in the middle of a check", 'FakeMouse := "B", Toggle(), PressDuringRead := true, Watch()', "A - ref | B cal | C -"),
    ("both on before exiting", 'Toggle(), FakeMouse := "A", Toggle()', "A 630 | B 630 | C -"),
]


def test_logic(folder):
    body = r'''
FakeTables := {A: NeutralTable(), B: NeutralTable(), C: NeutralTable()}, FakeHdr := {A: true, B: true, C: false}
FakeWhite := {A: 80, B: 80, C: 80}, FakeMode := {A: 2, B: 4, C: 4}, Writes := {A: 0, B: 0, C: 0}
global Calibration := NeutralTable()
Loop 768
    Calibration[A_Index] := Max(0, Calibration[A_Index] - 20)
FakeTables.B := Calibration.Clone()
'''
    for label, action, _ in LOGIC:
        body += (action + "\n" if action else "") + f'Log("STATE {label}: " State())\n'
    body += r'''
Writes := {A: 0, B: 0, C: 0}, Rewrites := 0
Loop 5
    Watch()
quiet := Writes.A + Writes.B
OnDisplayChange()
Loop 30
    Watch()
Log("WRITES quiet " quiet ", after a display change " Writes.A " " Writes.B " " Writes.C)
OnExit("Final")
ExitApp

Final() {
    Log("STATE after exit: " State())
}
State() {
    for _, dev in ["A", "B", "C"] {
        t := FakeTables[dev], lands := Round(WhiteLands(t, FakeWhite[dev]))
        what := Same(t, NeutralTable()) ? "-" : Same(t, Calibration) ? "cal" : lands
        text .= (A_Index > 1 ? " | " : "") dev " " what (FakeMode[dev] = 2 ? " ref" : "")
    }
    return text
}
Same(a, b) {
    for i, value in a
        if (value != b[i])
            return false
    return true
}
'''
    lines = run_copy(folder, "logic", body, fake_displays=True)
    states = dict(x[6:].split(": ", 1) for x in lines if x.startswith("STATE"))
    steps = LOGIC + [("after exit", "", "A - ref | B cal | C -")]
    wrong = [f"{label}: expected [{want}], got [{states.get(label)}]" for label, _, want in steps if states.get(label) != want]
    assert not wrong, "\n  ".join(["logic"] + wrong)
    assert "WRITES quiet 0, after a display change 6 6 0" in lines, lines
    assert sum("not in HDR mode" in x for x in lines) == 3, lines
    return f"logic: passed, {len(steps)} situations"


def test_flow(folder, dev):
    before = read_ramp(dev)
    if before is None:
        return None
    if before != [i * 257 for i in range(256)] * 3:
        return f"flow {dev}: skipped, a curve is already loaded"
    changes = [
        ("global Peaks := [160, 200, 250, 320, 400, 500, 630, 800, 1000, 1250, 1500, 1800, 2200, 2700, 3300, 4000, 5000, 6300, 8000, 10000]",
         "global Peaks := [80.2, 80.4, 80.6]"),
        ("on: false, peak: 9,", "on: false, peak: 2,"),
        ("global MinLift := 1.25 ", "global MinLift := 0 "),
        ("dev := DeviceUnderMouse()", f'dev := "{dev}"'),
    ]
    body = r'''
dev := "%DEV%"
ReadDisplay(dev, hdr, white)
if (!hdr || white != 80) {
    Log("SKIP hdr=" hdr " white=" Round(white))
    ExitApp
}
own := NeutralTable()            ; stands in for a calibration that was loaded before
Loop 768
    own[A_Index] := Max(0, own[A_Index] - 20)
WriteTable(dev, own)
Toggle()
d := Displays[dev]
Log("on=" TableLoaded(dev, d.table) " own=" TableLoaded(dev, own))
WriteTable(dev, NeutralTable())
Log("dropped=" !TableLoaded(dev, d.table))
Critical, Off                    ; Toggle() made this thread critical; a real hotkey has a thread of its own
Sleep, 1200
Log("watched=" TableLoaded(dev, d.table))
StepPeak(1)
Log("stepped=" TableLoaded(dev, d.table))
Toggle()
Log("off=" TableLoaded(dev, own))
WriteTable(dev, NeutralTable())
Toggle()
Log("on again=" TableLoaded(dev, d.table) " neutral=" TableLoaded(dev, NeutralTable()))
'''.replace("%DEV%", dev)
    lines = run_copy(folder, dev[4:], body, changes)
    after = read_ramp(dev)
    assert after == before, f"{dev}: table not restored after exit"
    if lines[0].startswith("SKIP"):
        return f"flow {dev}: skipped, {lines[0][5:]}"
    got = [x for x in lines if not x.startswith("OSD")]
    assert got == ["on=1 own=0", "dropped=1", "watched=1", "stepped=1", "off=1", "on again=1 neutral=0"], lines
    return f"flow {dev}: passed"


def test_mode(folder, ahk):
    """The real NVIDIA call, reading only, with 64-bit and 32-bit AutoHotkey."""
    if not pathlib.Path(ahk).exists():
        return None
    body = 'Loop 8\n    Log("DISPLAY" A_Index " " ColorMode("\\\\.\\DISPLAY" A_Index))\n'
    lines = run_copy(folder, pathlib.Path(ahk).stem, body, fake_nvidia=False, ahk=ahk)
    modes = dict(x.split() for x in lines)
    assert set(modes.values()) <= {"0", "2", "3", "4"}, modes
    return f"mode with {pathlib.Path(ahk).name}: " + (", ".join(f"{d} = {m}" for d, m in modes.items() if m != "0") or "no NVIDIA display")


def main():
    with tempfile.TemporaryDirectory(prefix="desktopitm-") as tmp, ThreadPoolExecutor() as pool:
        tmp = pathlib.Path(tmp)
        jobs = [pool.submit(test_curve, tmp), pool.submit(test_logic, tmp)]
        jobs += [pool.submit(test_mode, tmp, str(pathlib.Path(AHK).with_name(f"AutoHotkey{x}.exe"))) for x in ("U64", "U32")]
        jobs += [pool.submit(test_flow, tmp, rf"\\.\DISPLAY{n}") for n in range(1, 9)]
        failed = 0
        for job in jobs:
            try:
                if job.result():
                    print(job.result())
            except Exception as error:
                failed += 1
                print("FAILED:", error)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
