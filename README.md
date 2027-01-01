# DesktopITM

SDR to HDR for your whole screen, on a hotkey.

With Windows in HDR, SDR videos and games stop at the SDR white level, often as low as 80 nits. DesktopITM stretches that range up to a peak you choose, from 160 to 10,000 nits: shadows stay as they are and the lift grows towards the highlights. This is inverse tone mapping (ITM), the same basic idea as RTX Video HDR, but you decide when it's on, and it works on anything the display shows: YouTube, local video, old games.

It adds no latency and no GPU load. There is no overlay, no screen capture and nothing injected into games. It loads one curve into the graphics card's output table, which is applied as the picture leaves for the display.

## Hotkeys

They act on the HDR display under the mouse. Each display is switched and adjusted on its own, so you can have ITM on for several at once, each with its own peak.

| Hotkey | What it does |
|---|---|
| **Ctrl+Alt+H** | ITM on or off |
| **Ctrl+Alt+Wheel** | Peak brightness, 160 to 10,000 nits (starts at 1000) |
| **Ctrl+Alt+Shift+Wheel** | Curve shape: higher keeps midtones as they are and lifts only the highlights |

The wheel also works while ITM is off, so you can pick a lower peak before switching on. White pages get very bright at 1000 nits. Going above what your display can reach only clips highlights or leaves them to the display's own tone mapping.

Exit from the tray icon. Switching off or exiting brings back whatever curve was loaded before. Every display starts at 1000 nits again after a restart.

## Install

**Easiest:** download `DesktopITM.exe` from the [latest release](https://github.com/Shadetail/DesktopITM/releases/latest) and run it. To start it with Windows, put a shortcut to it in the folder that opens when you run `shell:startup`.

The exe is the script below compiled with AutoHotkey's own compiler. It isn't code-signed, so Windows SmartScreen may warn about an unknown publisher the first time (*More info* → *Run anyway*), and the odd antivirus flags compiled AutoHotkey scripts on principle. If you'd rather not trust an exe, run the script instead:

**From source:** install [AutoHotkey](https://www.autohotkey.com/) v1.1 and run `DesktopITM.ahk`.

## Requirements

- Windows 10 or 11 with HDR switched on for the display
- Developed and tested on Windows 11 with an NVIDIA RTX 5090. Microsoft leaves the behavior of this table in HDR mode undefined, so AMD and Intel may differ. If you try one, please [open an issue](https://github.com/Shadetail/DesktopITM/issues) and say how it went.

## Limitations

- **It affects the whole display,** including white web pages and menus.
- **Switch it off for real HDR content.** Everything between SDR white and the chosen peak turns into peak white. For the same reason, don't combine it with RTX Video HDR, RTX HDR or Auto HDR.
- **Colors get more saturated,** because red, green and blue are lifted separately. Strongly lit skin and oranges show it most, and oranges lean towards red. A lower peak or a higher curve shape reduces it.
- **Smooth bright gradients can band.** At 1000 nits, neighboring 8-bit shades in bright areas end up about three times further apart than before.
- **Screenshots, recordings and scopes don't show it,** since they read the picture before the table is applied.
- **NVIDIA's "Override to reference mode"** (NVIDIA Control Panel, *Adjust desktop color settings*) makes the driver ignore the table. DesktopITM lifts it for that display while ITM is on and puts it back afterwards, which takes one to two seconds each way. With the override off, switching is instant.
- **Other tools that load gamma curves** (f.lux, calibration loaders, SDR gamma fixes) use the same table. DesktopITM replaces their curve while it's on and puts it back afterwards. A tool that keeps reloading its own curve will fight with it.
- If the game or app in front runs as administrator, the wheel hotkeys only work when DesktopITM runs as administrator too.

## How it works

In HDR mode Windows sends the display a PQ signal, where each code stands for an absolute brightness, and the graphics card passes that signal through a 256-entry table per channel on its way out. DesktopITM reads the SDR white level Windows uses for the display and fills the table with:

```
level    = nits / SDR white
nits out = nits × (peak / SDR white) ^ (level ^ shape)
```

With SDR white at 80 nits and the default shape of 1:

| Before | Peak 500 | Peak 1000 | Peak 1800 |
|---:|---:|---:|---:|
| 1.2 | 1.2 | 1.2 | 1.2 |
| 4.1 | 4.5 | 4.7 | 4.8 |
| 17 | 26 | 30 | 34 |
| 42 | 111 | 160 | 218 |
| 60 | 234 | 392 | 607 |
| 80 | 500 | 1000 | 1800 |

10,000 nits is the most an HDR10 signal can carry. The top setting itself lands a little lower, at roughly 8,400 to 9,900 nits depending on SDR white and curve shape, because the table runs out of room there and Windows refuses tables that stray too far from neutral. While ITM is on, the tooltip shows the peak you actually get.

Windows can drop the table when the display mode changes or a fullscreen app starts, so DesktopITM checks twice a second and loads it again.

Reading the table back can't show whether the driver uses it. On NVIDIA, DesktopITM therefore asks the driver for the display's color accuracy mode, using an undocumented driver call. If a driver doesn't have that call, this step is skipped.

## Credits

[MonitorMage](https://github.com/CeeJayDK/MonitorMage) by CeeJay.dk, a full color grading tool, uses the same table in HDR and is where the approach comes from. Dylan Raga's [win11hdr-srgb-to-gamma2.2-icm](https://github.com/dylanraga/win11hdr-srgb-to-gamma2.2-icm) documents a lot of how it behaves.

## License

[MIT](LICENSE)
