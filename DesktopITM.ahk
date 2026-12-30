; DesktopITM - inverse tone mapping for a whole HDR display, on a hotkey (AutoHotkey v1.1)
; https://github.com/Shadetail/DesktopITM
;
; Loads a brightness curve into the GPU's output table (SetDeviceGammaRamp). With Windows HDR on,
; that table works in PQ, so the curve can lift SDR white from 80 nits to any peak.
; No capture, no overlay, nothing injected into games.
;
;   Ctrl+Alt+H              ITM on/off for the HDR display under the mouse
;   Ctrl+Alt+Wheel          peak brightness
;   Ctrl+Alt+Shift+Wheel    curve shape: higher keeps midtones as they are and lifts only highlights
;
; Turning it off, or exiting from the tray icon, loads the table that was there before.

;@Ahk2Exe-SetName DesktopITM
;@Ahk2Exe-SetDescription DesktopITM - inverse tone mapping on a hotkey
;@Ahk2Exe-SetVersion 1.1.0

#NoEnv
#SingleInstance Force
#Persistent
#MaxHotkeysPerInterval 300
SetBatchLines, -1
SetFormat, FloatFast, 0.15

global Peaks := [160, 200, 250, 320, 400, 500, 630, 800, 1000, 1250, 1500, 1800, 2200, 2700, 3300, 4000, 5000, 6300, 8000, 10000]
global PeakIndex := 9        ; 1000 nits
global Shape := 1.0          ; 1 = lift grows evenly with brightness, 2 to 3 = highlights only
global MinLift := 1.25       ; the peak stays at least this many times above SDR white
global OnDevice := ""        ; "\\.\DISPLAYn" while ITM is on
global OnWhite := 80         ; Windows' SDR white on that display, in nits
global CurRamp := ""         ; the table we loaded
global SavedRamp := ""       ; the table that was there before
global LastWindow := 0

Menu, Tray, Tip, DesktopITM: Ctrl+Alt+H toggles ITM
OnExit("Cleanup")
SetTimer, Watch, 500
return

^!h::Toggle()
^!WheelUp::StepPeak(1)
^!WheelDown::StepPeak(-1)
^!+WheelUp::StepShape(0.25)
^!+WheelDown::StepShape(-0.25)

Toggle() {
    if (OnDevice != "") {
        TurnOff()
        Osd("ITM off")
        return
    }
    dev := DeviceUnderMouse()
    if !ReadDisplay(dev, hdr, white) {
        Osd("Could not read the state of " dev)
        return
    }
    if !hdr {
        Osd(dev " is not in HDR mode")
        return
    }
    ; If DesktopITM was killed while on, its own curve is still loaded: don't mistake it for the original.
    if (!ReadRamp(dev, SavedRamp) || LiftsWhite(SavedRamp, white))
        NeutralRamp(SavedRamp)
    OnDevice := dev, OnWhite := white, LastWindow := WinExist("A")
    Refresh()
}

StepPeak(step) {
    PeakIndex := Max(1, Min(Peaks.Length(), PeakIndex + step))
    Refresh()
}

StepShape(step) {
    Shape := Max(0.5, Min(4, Shape + step))
    Refresh()
}

Refresh() {
    ok := true, peak := Peaks[PeakIndex]
    if (OnDevice != "") {
        BuildCurrent()
        ok := WriteRamp(OnDevice, CurRamp)
        ; Near 10,000 nits the table can fall short of the chosen peak: show what white really gets.
        peak := Peaks[PeakIndex], lands := WhiteLands(CurRamp, OnWhite)
        if (lands < peak * 0.99)
            peak := Round(lands, -2)
    }
    text := "ITM " peak " nits, shape " Round(Shape, 2) (OnDevice = "" ? " (off)" : "")
    Osd(ok ? text : "Windows did not accept the curve on " OnDevice)
}

BuildCurrent() {
    while (PeakIndex < Peaks.Length() && Peaks[PeakIndex] < OnWhite * MinLift)
        PeakIndex += 1
    BuildRamp(CurRamp, OnWhite, Peaks[PeakIndex], Shape)
}

TurnOff() {
    if (OnDevice = "")
        return
    dev := OnDevice, OnDevice := ""
    WriteRamp(dev, SavedRamp)
}

Cleanup() {
    TurnOff()
}

; Windows drops the table on mode changes, and newer builds also when a fullscreen app starts.
Watch() {
    if (OnDevice = "")
        return
    if !(ReadDisplay(OnDevice, hdr, white) && hdr) {
        TurnOff()
        Osd("ITM off: the display left HDR mode")
        return
    }
    if (white != OnWhite) {
        OnWhite := white
        BuildCurrent()
    }
    window := WinExist("A")
    if (window != LastWindow || !RampLoaded(OnDevice, CurRamp)) {
        LastWindow := window
        ; Flip one invisible unit in the last entry so that the write is never skipped as "unchanged".
        NumPut(NumGet(CurRamp, 1534, "ushort") ^ 1, CurRamp, 1534, "ushort")
        WriteRamp(OnDevice, CurRamp)
    }
}

; ---- curve ----

; nits out = nits in * (peak/white) ^ (level ^ shape): shadows stay, white lands on the peak.
BuildRamp(ByRef ramp, white, peak, shape) {
    VarSetCapacity(ramp, 1536, 0)
    pos := PqEnc(white) * 255, below := Floor(pos), top := PqEnc(peak), prev := 0.0
    Loop 256 {
        i := A_Index - 1
        if (i <= below) {
            level := PqDec(i / 255) / white
            out := PqEnc(white * level * (peak / white) ** (level ** shape))
        } else if (i = below + 1 && pos > below) {
            out := prev + (top - prev) / (pos - below)   ; white sits between two entries; aim so it hits the peak
        } else {
            out := Max(top, i / 255)
        }
        ; Windows refuses a table with any entry more than 128 steps (of 256) above neutral.
        out := Max(prev, Min(1.0, out, ((i + 128) * 256 + 255) / 65535)), prev := out
        PutEntry(ramp, i, Round(out * 65535))
    }
}

NeutralRamp(ByRef ramp) {
    VarSetCapacity(ramp, 1536, 0)
    Loop 256
        PutEntry(ramp, A_Index - 1, (A_Index - 1) * 257)
}

PutEntry(ByRef ramp, i, value) {
    NumPut(value, ramp, i * 2, "ushort")
    NumPut(value, ramp, (256 + i) * 2, "ushort")
    NumPut(value, ramp, (512 + i) * 2, "ushort")
}

; True if the table brightens SDR white (green channel) the way ours does; calibrations don't.
LiftsWhite(ByRef ramp, white) {
    return WhiteLands(ramp, white) > white * 1.2
}

; Nits that SDR white comes out at.
WhiteLands(ByRef ramp, white) {
    pos := PqEnc(white) * 255, below := Floor(pos)
    a := NumGet(ramp, (256 + below) * 2, "ushort"), b := NumGet(ramp, (257 + below) * 2, "ushort")
    return PqDec((a + (b - a) * (pos - below)) / 65535)
}

PqEnc(nits) {
    y := (nits / 10000) ** (2610 / 16384)
    return ((3424 / 4096 + 2413 / 128 * y) / (1 + 2392 / 128 * y)) ** (2523 / 32)
}

PqDec(code) {
    p := code ** (32 / 2523)
    n := p - 3424 / 4096
    return n <= 0 ? 0.0 : 10000 * (n / (2413 / 128 - 2392 / 128 * p)) ** (16384 / 2610)
}

; ---- display ----

WriteRamp(dev, ByRef ramp) {
    dc := DllCall("gdi32\CreateDCW", "ptr", 0, "wstr", dev, "ptr", 0, "ptr", 0, "ptr")
    if !dc
        return false
    DllCall("gdi32\SetDeviceGammaRamp", "ptr", dc, "ptr", &ramp)
    DllCall("gdi32\DeleteDC", "ptr", dc)
    return RampLoaded(dev, ramp)      ; Windows can refuse a curve and still report success
}

ReadRamp(dev, ByRef ramp) {
    dc := DllCall("gdi32\CreateDCW", "ptr", 0, "wstr", dev, "ptr", 0, "ptr", 0, "ptr")
    if !dc
        return false
    VarSetCapacity(ramp, 1536, 0)
    ok := DllCall("gdi32\GetDeviceGammaRamp", "ptr", dc, "ptr", &ramp)
    DllCall("gdi32\DeleteDC", "ptr", dc)
    return ok
}

RampLoaded(dev, ByRef ramp) {
    if !ReadRamp(dev, now)
        return false
    Loop 768
        if (Abs(NumGet(now, (A_Index - 1) * 2, "ushort") - NumGet(ramp, (A_Index - 1) * 2, "ushort")) > 8)
            return false
    return true
}

DeviceUnderMouse() {
    VarSetCapacity(pt, 8, 0), DllCall("user32\GetCursorPos", "ptr", &pt)
    mon := DllCall("user32\MonitorFromPoint", "int64", NumGet(pt, 0, "int64"), "uint", 2, "ptr")
    VarSetCapacity(mi, 104, 0), NumPut(104, mi, 0, "uint")
    DllCall("user32\GetMonitorInfoW", "ptr", mon, "ptr", &mi)
    return StrGet(&mi + 40, 32, "UTF-16")
}

; hdr = 1 when Windows drives the display in HDR; white = the SDR white level in nits
ReadDisplay(dev, ByRef hdr, ByRef white) {
    hdr := 0, white := 80, np := 0, nm := 0
    if DllCall("user32\GetDisplayConfigBufferSizes", "uint", 2, "uint*", np, "uint*", nm)
        return false
    VarSetCapacity(paths, np * 72, 0), VarSetCapacity(modes, nm * 64, 0)
    if DllCall("user32\QueryDisplayConfig", "uint", 2, "uint*", np, "ptr", &paths, "uint*", nm, "ptr", &modes, "ptr", 0)
        return false
    Loop % np {
        p := &paths + (A_Index - 1) * 72
        if DeviceInfo(info, 1, 84, NumGet(p + 0, 0, "int64"), NumGet(p + 0, 8, "uint"))
            continue
        if (StrGet(&info + 20, 32, "UTF-16") != dev)
            continue
        adapter := NumGet(p + 0, 20, "int64"), target := NumGet(p + 0, 28, "uint")
        if !DeviceInfo(info, 15, 36, adapter, target)            ; Windows 11 24H2 and later
            hdr := NumGet(info, 32, "uint") = 2
        else if !DeviceInfo(info, 9, 32, adapter, target)        ; older: "advanced color" enabled
            hdr := (NumGet(info, 20, "uint") >> 1) & 1
        if !DeviceInfo(info, 11, 24, adapter, target)
            white := NumGet(info, 20, "uint") * 80 / 1000
        return true
    }
    return false
}

DeviceInfo(ByRef info, type, size, adapter, id) {
    VarSetCapacity(info, size + 8, 0)
    NumPut(type, info, 0, "uint"), NumPut(size, info, 4, "uint"), NumPut(adapter, info, 8, "int64"), NumPut(id, info, 16, "uint")
    return DllCall("user32\DisplayConfigGetDeviceInfo", "ptr", &info)
}

Osd(text) {
    ToolTip, %text%
    SetTimer, OsdOff, -1200
}

OsdOff() {
    ToolTip
}
