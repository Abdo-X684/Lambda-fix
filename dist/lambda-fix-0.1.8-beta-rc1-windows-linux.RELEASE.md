# Lambda-fix 0.1.8-beta-rc1 — combined Windows/Linux package

**Archive:** `lambda-fix-0.1.8-beta-rc1-windows-linux.zip`  
**SHA-256:** `ef2c83f8f06070e5d850040169f9b005194c8974294341163f9d54f15119d934`  
**Payload:** 82 files, plus `MANIFEST.json` inside the ZIP  
**Source revision:** `34cdf0d380defe5ced70b24e4bc4baca576d15df`  
**Build status:** both platform builds passed; package contents/hashes and PE/ELF formats verified. Not tested inside the game.

## DLLs in the archive

| Platform | Client | Server | Architecture |
|---|---|---|---|
| Windows | `cl_dlls/client.dll` | `dlls/opfor.dll` | Win32 PE32 / i386 |
| Linux | `cl_dlls/client.so` | `dlls/hl.so` | ELF32 / i386 |

The Windows DLLs were built by MSVC in [GitHub Actions run 46184738314](https://github.com/Abdo-X684/Lambda-fix/actions/runs/46184738314). Linux DLLs were rebuilt from the same source revision with Zig; maximum GLIBC requirements are 2.17 for the client and 2.16 for the server. Linux `client.so` needs the 32-bit `libSDL2-2.0.so.0` runtime.

## Package contents and license handling

The archive includes a unified `README.md`, `LICENSES.md`, the repository MIT license, full GPL-3.0 text, Valve Half-Life SDK and Source SDK license texts, `SOURCE_CODE.md`, source/runtime audit notes, and a SHA-256 manifest. The source URL points to the exact public source commit used for the binaries.

The package deliberately excludes Adrenaline Gamer's CTF sprites because their redistribution license remains unconfirmed. It also excludes Valve/Gearbox game assets and music; those must come from the user's legitimate installation. The default config keeps `sv_cheats` disabled.

Valve SDK-derived material is subject to the included Valve license terms, including free/non-commercial distribution restrictions. Review `LICENSES.md` before redistributing. This is not legal advice.

## Runtime status

Neither platform package has been launched in GoldSrc/Opposing Force in this environment. Startup, campaign/maps, menus, CTF/HUD, music, and weapons still need a real-game test. The archive is therefore a combined **release candidate**, not a runtime-verified final stable release.
