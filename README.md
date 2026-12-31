# Lambda-fix

Lambda-fix is a standalone Half-Life mod built on BugfixedHL. It targets Opposing Force from start to finish and uses your own Half-Life and Opposing Force installation.

## Features

- Full Opposing Force campaign from start to finish.
- Opposing Force weapons, campaign maps and multiplayer maps.
- Multiplayer with Opposing Force scoreboard, chat and a transparent TAB menu.
- Advanced Options (VGUI2): General, HUD, Crosshair, Timer, Multiplayer and About.
- HUD colors, crosshair colors and Timer colors update live.
- General options include FOV, mouse input, Auto-jump, night vision, Object Boost, Show map triggers and Bhop cap.
- Settings are saved to `lambda-fix.cfg`.
- The custom crosshair and speedrun timer are off by default.

## Compatibility

Windows, Win32 x86 with MSVC, compatible with Windows 7 and newer.

## Install on Windows

1. Close the game and remove any older `gearbox_addon` folder.
2. Extract the package into your Half-Life folder so `gearbox_addon/`, `gearbox/` and `valve/` are together.
3. Start Opposing Force, enable **Allow custom addon content** in Video options, then quit.
4. Launch `hl.exe -game gearbox -console`.

The package includes `client.dll` and `opfor.dll` inside `gearbox_addon/`. It does not replace retail `gearbox/` files. See `INSTALL.md` inside the zip for more details.

## Build

```bash
make fetch
python3 -m merge.bhl_base
python3 tools/prepare_op4_msvc_server.py --out build/op4-msvc
```

Packages are built by `.github/workflows/windows-msvc.yml` and uploaded as GitHub Actions artifacts.

## Docs

[Contributing](CONTRIBUTING.md) · [Licenses](LICENSES.md) · [Engineering docs](docs/README.md)
