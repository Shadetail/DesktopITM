# DesktopITM: project notes

One AutoHotkey v1.1 script, `DesktopITM.ahk`. The README explains what it does and its limits.

## Testing

- `python tests/run_tests.py` checks the curve math and the on/off/reload/exit flow in about 2 s. It runs altered copies from a temp folder and lifts HDR displays by only 0.5%, so it is safe while someone is using the PC. It skips displays that already have a curve loaded.
- Don't launch the script itself to test: `#SingleInstance Force` replaces the running copy.
- Nothing on the PC can see the result. Screenshots, capture APIs and HDRScopes all read the picture before the output table. How it looks needs a person or a light meter.
- `SetDeviceGammaRamp` can report success without applying anything, so always read the table back. Windows refuses a table if any entry's high byte is more than 128 above its index (measured on build 26300 without `GdiIcmGammaRange` set; the limit below neutral wasn't measured). `BuildRamp` caps entries there, which only matters near 10,000 nits with SDR white below about 100.

## Findings behind the design (2026-12-30)

- The gamma ramp in HDR mode acts on the PQ signal in BT.2020, after composition. 256 entries are precise enough: at most about four 12-bit steps of error up to a 5000-nit peak, and under one at shape 1. Near 10,000 nits white falls short instead (about 8,400 to 9,900 nits), because the entry above it can't be overshot any further.
- SDR white usually falls between two entries. The entry above it is overshot so that white lands exactly on the peak.
- `tools/itm_sim.py` compares the per-channel curve with a hue-preserving one. At a 1000-nit peak, chroma averages about 1.5x (about 2x on lit skin) and oranges shift towards red.

## Ways to go further, in order of effort

1. **MHC2 ICC profile** (Windows' newer color pipeline): adds a 3x3 matrix before a curve of up to 4096 entries. In the simulation, a fixed desaturation matrix removes about two thirds of the color error at 1000 nits. Costs: switching goes through installing and selecting profiles, which is slower and can flash, and one matrix can't suit dark and bright tones equally. References: dantmnf/MHC2 and Microsoft's "Windows hardware display color calibration pipeline".
2. **Overlay shader** (capture, process, draw on top): hue-preserving, debanding, limited to a video rectangle. Costs latency and GPU time, and protected video turns black.
3. **Patching DWM** (ledoge/dwm_eotf, DesktopLUT's hook): could treat SDR content only, but is fragile across Windows updates.

## Release

Bump `;@Ahk2Exe-SetVersion`, run the tests, commit and push, then compile and publish:

```
"C:\Program Files\AutoHotkey\Compiler\Ahk2Exe.exe" /in DesktopITM.ahk /out DesktopITM.exe /bin "C:\Program Files\AutoHotkey\Compiler\Unicode 64-bit.bin"
gh release create vX.Y.Z DesktopITM.exe
```

The exe is gitignored. Put its SHA-256 in the release notes.
