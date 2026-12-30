"""Tests for DesktopITM.ahk. Run: python tests/run_tests.py  (Windows, AutoHotkey v1.1, about 5 s)

Runs altered copies of the script from a temp folder, so a running DesktopITM is left alone.
- curve: compares the generated tables with an independent calculation; touches no display.
- flow:  on every HDR display with a neutral table, runs on / dropped by Windows / step / off /
         exit-while-on with a lift of about 0.5%, which is not visible. Other displays are skipped.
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
START = "SetTimer, Watch, 500\nreturn\n"

gdi = ctypes.WinDLL("gdi32")
gdi.CreateDCW.restype = ctypes.c_void_p
gdi.CreateDCW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_void_p]
gdi.GetDeviceGammaRamp.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
gdi.DeleteDC.argtypes = [ctypes.c_void_p]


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


def run_copy(folder, name, body, changes=()):
    """Run the script with its hotkeys removed and `body` in place of idling; return the lines it wrote."""
    text = swap(SRC, START, "SetTimer, Watch, 500\n" + body + "\nExitApp\n\nLog(text) {\n"
                '    FileAppend, % text "`n", % A_ScriptDir "\\out.txt"\n}\n')
    text = "\n".join(line for line in text.split("\n") if not line.startswith("^!"))
    text = swap(text, "    ToolTip, %text%\n    SetTimer, OsdOff, -1200\n", '    Log("OSD " text)\n')
    for old, new in changes:
        text = swap(text, old, new)
    folder = folder / name
    folder.mkdir()
    (folder / "test.ahk").write_text(text, encoding="utf-8", newline="\n")
    done = subprocess.run([AHK, "/ErrorStdOut", str(folder / "test.ahk")], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0 and not done.stdout.strip(), done.stdout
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
    BuildRamp(r, s[1], s[2], s[3])
    line := "RAMP " s[1] " " s[2] " " s[3] " " LiftsWhite(r, s[1])
    Loop 256
        line .= " " NumGet(r, (A_Index - 1) * 2, "ushort")
    Log(line)
}
NeutralRamp(r)
Log("NEUTRAL lifts=" LiftsWhite(r, 80) LiftsWhite(r, 200) LiftsWhite(r, 480))
OnWhite := 480, PeakIndex := 1
BuildCurrent()
Log("FLOOR " Peaks[PeakIndex])
'''
    lines = run_copy(folder, "curve", body)
    for line in (x.split() for x in lines if x.startswith("RAMP")):
        white, peak, shape = map(float, line[1:4])
        raw = [int(x) for x in line[5:]]
        lut = [x / 65535 for x in raw]
        name = f"white {white:.0f}, peak {peak:.0f}, shape {shape}"
        assert len(lut) == 256 and lut == sorted(lut), f"{name}: not monotonic"
        assert line[4] == "1", f"{name}: a leftover curve would not be recognised"
        assert max((x >> 8) - i for i, x in enumerate(raw)) <= 128, f"{name}: Windows would refuse this"
        lands = pq_dec(lookup(lut, pq_enc(white)))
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
    assert "NEUTRAL lifts=000" in lines, lines
    assert "FLOOR 630" in lines, lines
    return "curve: passed"


def test_flow(folder, dev):
    before = read_ramp(dev)
    if before is None:
        return None
    if before != [i * 257 for i in range(256)] * 3:
        return f"flow {dev}: skipped, a curve is already loaded"
    changes = [
        ("global Peaks := [160, 200, 250, 320, 400, 500, 630, 800, 1000, 1250, 1500, 1800, 2200, 2700, 3300, 4000, 5000, 6300, 8000, 10000]",
         "global Peaks := [80.2, 80.4, 80.6]"),
        ("global PeakIndex := 9 ", "global PeakIndex := 2 "),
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
NeutralRamp(n)
NeutralRamp(own)                 ; stands in for a calibration that was loaded before
Loop 255
    PutEntry(own, A_Index, A_Index * 257 - 20)
WriteRamp(dev, own)
Toggle()
Log("on=" RampLoaded(dev, CurRamp) " own=" RampLoaded(dev, own))
WriteRamp(dev, n)
Log("dropped=" !RampLoaded(dev, CurRamp))
Sleep, 1200
Log("watched=" RampLoaded(dev, CurRamp))
StepPeak(1)
Log("stepped=" RampLoaded(dev, CurRamp))
Toggle()
Log("off=" RampLoaded(dev, own))
WriteRamp(dev, n)
Toggle()
Log("on again=" RampLoaded(dev, CurRamp) " neutral=" RampLoaded(dev, n))
'''.replace("%DEV%", dev)
    lines = run_copy(folder, dev[4:], body, changes)
    after = read_ramp(dev)
    assert after == before, f"{dev}: table not restored after exit"
    if lines[0].startswith("SKIP"):
        return f"flow {dev}: skipped, {lines[0][5:]}"
    got = [x for x in lines if not x.startswith("OSD")]
    assert got == ["on=1 own=0", "dropped=1", "watched=1", "stepped=1", "off=1", "on again=1 neutral=0"], lines
    return f"flow {dev}: passed"


def main():
    with tempfile.TemporaryDirectory(prefix="desktopitm-") as tmp, ThreadPoolExecutor() as pool:
        jobs = [pool.submit(test_curve, pathlib.Path(tmp))]
        jobs += [pool.submit(test_flow, pathlib.Path(tmp), rf"\\.\DISPLAY{n}") for n in range(1, 9)]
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
