# `gearbox_addon/` — Lambda-fix 0.1.8-beta-rc1 (Windows)

A standalone Half-Life mod using the Opposing Force campaign and your own legally installed `gearbox/` assets. This archive is **only for Windows**.

> **Release status:** release candidate; built and statically checked, but **not tested inside GoldSrc/Opposing Force**. It is not claimed to be runtime-verified or stable. See `RUNTIME_TESTS.md`.

## Requirements

Windows GoldSrc / Half-Life with a legitimate Opposing Force installation.

## Install on Windows

1. Extract the ZIP contents into your Half-Life installation so `gearbox_addon/` sits beside `valve/` and the original `gearbox/`. The `docs/` and optional `tools/` folders stay outside the mod folder.
2. If you want the Opposing Force soundtrack, run `tools/setup_op4_media.bat`. It copies media from your own `gearbox/media/`; no music is included.
3. Start the Windows game with `hl.exe -game gearbox_addon -console`.

This archive contains only Windows DLLs. It does not include Linux `.so` files.


## Binaries in this archive

| Platform | Client | Server | Build verification |
|---|---|---|---|
| Windows Win32 | `cl_dlls/client.dll` | `dlls/opfor.dll` | MSVC Release build; PE32/i386 |

`liblist.gam` in this package selects only the server DLL for Windows. `../MANIFEST.json` lists each packaged file's size and SHA-256. Both binaries were built from source commit `f26b962`. The BHL VGUI2 client was built with MSVC in [workflow run 46851430981](https://github.com/Abdo-X684/Lambda-fix/actions/runs/46851430981); the full patched OP4 server `opfor.dll` came from [workflow run 46846864120](https://github.com/Abdo-X684/Lambda-fix/actions/runs/46846864120).

## Contents, omissions, and licensing

All license notices, complete license texts, source audit, runtime checklist, README, and installation instructions are kept under `docs/`, outside the clean in-game `gearbox_addon/` folder. Review `docs/LICENSES.md` before redistribution. Valve SDK-derived material is subject to its included license terms, including free/non-commercial distribution restrictions; this is not legal advice.

No Half-Life/Opposing Force retail assets, maps, models, sounds, music, `vgui.so`, or other commercial game files are included. Adrenaline Gamer CTF sprites are also omitted because their redistribution license is unconfirmed. Supply game assets from your own legitimate installation. From the Half-Life root, the Windows-only `tools/setup_op4_media.bat` helper can copy music from your own `gearbox/media/`.

The included `autoexec.cfg` keeps `sv_cheats` off by default. The optional `cfg/op4weapons.cfg` is not executed automatically.
