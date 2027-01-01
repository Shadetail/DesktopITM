; DesktopITM - inverse tone mapping for whole HDR displays, on a hotkey (AutoHotkey v1.1)
; https://github.com/Shadetail/DesktopITM
;
; Loads a brightness curve into the GPU's output table (SetDeviceGammaRamp). With Windows HDR on,
; that table works in PQ, so the curve can lift SDR white from 80 nits to any peak.
; No capture, no overlay, nothing injected into games.
;
; The hotkeys act on the HDR display under the mouse. Each display is switched and adjusted on its own.
;
;   Ctrl+Alt+H              ITM on/off
;   Ctrl+Alt+Wheel          peak brightness
;   Ctrl+Alt+Shift+Wheel    curve shape: higher keeps midtones as they are and lifts only highlights
;
; Turning it off, or exiting from the tray icon, loads the table that was there before.
; NVIDIA's "Override to reference mode" ignores the table, so it is lifted while ITM is on.

;@Ahk2Exe-SetName DesktopITM
;@Ahk2Exe-SetDescription DesktopITM - inverse tone mapping on a hotkey
;@Ahk2Exe-SetVersion 1.2.0

#NoEnv
#SingleInstance Force
#Persistent
#MaxHotkeysPerInterval 300
SetBatchLines, -1
SetFormat, FloatFast, 0.15

global Peaks := [160, 200, 250, 320, 400, 500, 630, 800, 1000, 1250, 1500, 1800, 2200, 2700, 3300, 4000, 5000, 6300, 8000, 10000]
global MinLift := 1.25       ; the peak stays at least this many times above SDR white
global LastWindow := 0
global Rewrites := 0         ; checks left during which the tables are written again regardless

; One entry per display used so far, by device name ("\\.\DISPLAYn"):
;   on          ITM is on
;   white       Windows' SDR white, in nits
;   peak        index into Peaks
;   shape       1 = lift grows evenly with brightness, 2 to 3 = highlights only
;   table       the table we loaded: 256 values each for red, green and blue
;   saved       the table that was there before
;   reference   NVIDIA's reference mode was on before, and comes back when ITM goes off
global Displays := {}

Menu, Tray, Tip, DesktopITM: Ctrl+Alt+H toggles ITM
OnExit("Cleanup")
OnMessage(0x7E, "OnDisplayChange")
SetTimer, Watch, 500
return

^!h::Toggle()
^!WheelUp::StepPeak(1)
^!WheelDown::StepPeak(-1)
^!+WheelUp::StepShape(0.25)
^!+WheelDown::StepShape(-0.25)

Toggle() {
    Critical                          ; Watch must not see a half-finished switch
    if !(d := HdrDisplayUnderMouse())
        return
    if d.on {
        TurnOff(d)
        Osd("ITM off")
        return
    }
    ; If DesktopITM was killed while on, its own curve is still loaded: don't mistake it for the original.
    d.saved := ReadTable(d.dev)
    if (!d.saved || WhiteLands(d.saved, d.white) > d.white * 1.2)
        d.saved := NeutralTable()
    d.reference := ColorMode(d.dev) = 2
    if d.reference {
        Osd("Lifting NVIDIA's reference mode...")
        Sleep, 50                     ; let the message show, the switch takes one to two seconds
        if !SetColorMode(d.dev, 1) {
            Osd("NVIDIA's reference mode blocks ITM. Untick ""Override to reference mode""`nin the NVIDIA Control Panel under Adjust desktop color settings.", 6000)
            return
        }
        Rewrites := 24
    }
    d.on := true
    Refresh(d)
}

StepPeak(step) {
    Critical
    if !(d := HdrDisplayUnderMouse())
        return
    d.peak := Max(1, Min(Peaks.Length(), d.peak + step))
    Refresh(d)
}

StepShape(step) {
    Critical
    if !(d := HdrDisplayUnderMouse())
        return
    d.shape := Max(0.5, Min(4, d.shape + step))
    Refresh(d)
}

; The entry of the display under the mouse. If it can't be tone mapped, says why and returns nothing.
HdrDisplayUnderMouse() {
    dev := DeviceUnderMouse()
    if !ReadDisplay(dev, hdr, white) {
        Osd("Could not read the state of " dev)
        return
    }
    if !hdr {
        Osd(dev " is not in HDR mode")
        return
    }
    if !Displays.HasKey(dev)
        Displays[dev] := {dev: dev, on: false, peak: 9, shape: 1.0}     ; 1000 nits
    Displays[dev].white := white
    return Displays[dev]
}

Refresh(d) {
    ok := true, peak := Peaks[d.peak]
    if d.on {
        Build(d)
        ok := WriteTable(d.dev, d.table)
        ; Near 10,000 nits the table can fall short of the chosen peak: show what white really gets.
        peak := Peaks[d.peak], lands := WhiteLands(d.table, d.white)
        if (lands < peak * 0.99)
            peak := Round(lands, -2)
    }
    text := "ITM " peak " nits, shape " Round(d.shape, 2) (d.on ? "" : " (off)")
    Osd(ok ? text : "Windows did not accept the curve on " d.dev)
}

Build(d) {
    while (d.peak < Peaks.Length() && Peaks[d.peak] < d.white * MinLift)
        d.peak += 1
    d.table := CurveTable(d.white, Peaks[d.peak], d.shape)
}

TurnOff(d) {
    d.on := false
    WriteTable(d.dev, d.saved)
    if (d.reference && ColorMode(d.dev) != 2) {
        SetColorMode(d.dev, 2)
        Rewrites := 24                ; this is a display change for the other displays too
    }
}

Cleanup(reason) {
    Critical
    for dev, d in Displays {
        if !d.on
            continue
        if (reason = "Shutdown" || reason = "Logoff")
            d.reference := false      ; slow, and the mode doesn't outlive the session anyway
        TurnOff(d)
    }
}

; After a display change NVIDIA's service loads its own neutral table a few seconds later, which may replace
; ours. Reading ours back can't show that, so write it again every 2 seconds for a while.
OnDisplayChange() {
    Rewrites := 24
}

; Windows drops the table on mode changes, and newer builds also when a fullscreen app starts.
Watch() {
    window := WinExist("A"), again := window != LastWindow, LastWindow := window
    if (Rewrites > 0) {
        Rewrites -= 1
        if (Mod(Rewrites, 4) = 0)
            again := true
    }
    for dev, d in Displays.Clone()
        if d.on
            Check(d, again)
}

Check(d, again) {
    hdrOn := ReadDisplay(d.dev, hdr, white) && hdr
    reference := ColorMode(d.dev) = 2
    loaded := TableLoaded(d.dev, d.table)
    Critical
    if !d.on                          ; a hotkey switched it off while we were reading
        return
    if !hdrOn {
        TurnOff(d)
        Osd("ITM off: the display left HDR mode")
        return
    }
    if reference {                    ; switched on by hand meanwhile: it would hide the curve
        TurnOff(d)
        Osd("ITM off: NVIDIA's reference mode was switched on")
        return
    }
    if (white != d.white) {
        d.white := white, loaded := false
        Build(d)
    }
    if (again || !loaded) {
        ; Flip one invisible unit in the last entry so that the write is never skipped as "unchanged".
        d.table[768] := d.table[768] ^ 1
        WriteTable(d.dev, d.table)
    }
}

; ---- curve ----

; nits out = nits in * (peak/white) ^ (level ^ shape): shadows stay, white lands on the peak.
CurveTable(white, peak, shape) {
    c := [], pos := PqEnc(white) * 255, below := Floor(pos), top := PqEnc(peak), prev := 0.0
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
        c.Push(Round(out * 65535))
    }
    return ThreeChannels(c)
}

NeutralTable() {
    c := []
    Loop 256
        c.Push((A_Index - 1) * 257)
    return ThreeChannels(c)
}

ThreeChannels(c) {
    t := []
    Loop 3
        for i, value in c
            t.Push(value)
    return t
}

; Nits that SDR white comes out at (green channel).
WhiteLands(t, white) {
    pos := PqEnc(white) * 255, below := Floor(pos)
    a := t[257 + below], b := t[258 + below]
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

; Returns whether the table really got loaded: Windows can refuse one and still report success.
WriteTable(dev, t) {
    VarSetCapacity(ramp, 1536, 0)
    for i, value in t
        NumPut(value, ramp, (i - 1) * 2, "ushort")
    dc := DllCall("gdi32\CreateDCW", "ptr", 0, "wstr", dev, "ptr", 0, "ptr", 0, "ptr")
    if !dc
        return false
    DllCall("gdi32\SetDeviceGammaRamp", "ptr", dc, "ptr", &ramp)
    DllCall("gdi32\DeleteDC", "ptr", dc)
    return TableLoaded(dev, t)
}

ReadTable(dev) {
    dc := DllCall("gdi32\CreateDCW", "ptr", 0, "wstr", dev, "ptr", 0, "ptr", 0, "ptr")
    if !dc
        return
    VarSetCapacity(ramp, 1536, 0)
    ok := DllCall("gdi32\GetDeviceGammaRamp", "ptr", dc, "ptr", &ramp)
    DllCall("gdi32\DeleteDC", "ptr", dc)
    if !ok
        return
    t := []
    Loop 768
        t.Push(NumGet(ramp, (A_Index - 1) * 2, "ushort"))
    return t
}

TableLoaded(dev, t) {
    if !(now := ReadTable(dev))
        return false
    for i, value in t
        if (Abs(now[i] - value) > 8)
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

; ---- NVIDIA ----

; How the driver treats color tables on a display: 2 = reference mode, where every table from Windows or
; apps is ignored; 3 and 4 = tables are used; 0 = not an NVIDIA display, or unknown.
ColorMode(dev) {
    return NvColorMode(dev, 1, 0)
}

; 2 = force reference mode, 1 = lift it. Takes one to two seconds, as Windows re-reads the display's modes.
SetColorMode(dev, mode) {
    return NvColorMode(dev, 2, mode) != 0
}

; Private NVAPI call, the one NVIDIA's own service uses. Returns the mode, or 0 if anything is missing.
NvColorMode(dev, command, mode) {
    static query := "", getId := 0, call := 0
    if (query = "") {
        lib := DllCall("LoadLibrary", "str", A_PtrSize = 8 ? "nvapi64.dll" : "nvapi.dll", "ptr")
        query := lib ? DllCall("GetProcAddress", "ptr", lib, "astr", "nvapi_QueryInterface", "ptr") : 0
        if query {
            init := DllCall(query, "uint", 0x0150E828, "cdecl ptr")
            if (init && !DllCall(init, "cdecl int")) {
                getId := DllCall(query, "uint", 0xAE457190, "cdecl ptr")        ; NvAPI_DISP_GetDisplayIdByDisplayName
                call := DllCall(query, "uint", 0xB5E8E855, "cdecl ptr")         ; NvAPI_DISP_ColorAccuracyMode
            }
        }
    }
    id := 0
    if (!getId || !call || DllCall(getId, "astr", dev, "uint*", id, "cdecl int"))
        return 0
    VarSetCapacity(data, 12, 0)
    NumPut(0x1000C, data, 0, "uint"), NumPut(command, data, 4, "uint"), NumPut(mode, data, 8, "uint")
    return DllCall(call, "uint", id, "ptr", &data, "cdecl int") ? 0 : NumGet(data, 8, "uint")
}

Osd(text, ms := 1200) {
    ToolTip, %text%
    SetTimer, OsdOff, % -ms
}

OsdOff() {
    ToolTip
}
