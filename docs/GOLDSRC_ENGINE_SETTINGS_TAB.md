# Removing Multiplayer from the standard Options dialog

The normal in-game **Options** dialog belongs to GoldSRC-Engine's GameUI, not
to Lambda-fix's client-side `Advanced Options`. The game menu routes the two
buttons separately: `OpenOptionsDialog` opens the engine dialog, while
`engine gameui_cl_open_adv_options` opens Lambda-fix's `CAdvOptionsDialog`.

The relevant upstream file is `GameUI/OptionsDialog.cpp` in pinned
GoldSRC-Engine revision `6f0585d4d6c6d84bbfad30c3a52c527177e99d2b`. The script `tools/patch_goldsrc_gameui.py` removes the
`COptionsSubMultiplayer` include in favor of the narrower
`MultiplayerAdvancedDialog.h` declaration and both conditional Multiplayer-page
additions. The direct Advanced dialog include is required because the standard
Options dialog still constructs `CMultiplayerAdvancedPage`. The script is
whitespace-tolerant and fails if the expected upstream anchors differ. It leaves
Keyboard, Mouse, Audio, Video, Voice, and the separate Advanced-page logic
untouched. A regression test checks the transformation and these preservation
requirements.

`Build patched GoldSRC GameUI` is a manual GitHub Actions workflow. It compiles
a Win32 `GameUI.dll` from that exact upstream revision and uploads a 14-day
artifact containing it at `valve/cl_dlls/gameui.dll`. The patch also disconnects
the active session when opening the New Game dialog, so cancelling with Escape
cannot return to the previous multiplayer server. This is intentionally not
added to the normal `gearbox_addon` release archive: the engine source loads
GameUI from the shared `valve/cl_dlls` location, so installing the artifact
changes the standard Options dialog for other Half-Life mods too. Back up the
existing file before replacing it, and restore the backup to revert.

The DLL build and PE architecture can be checked in CI, but compatibility with
a particular installed engine and in-game behavior still require runtime
validation. Do not use the artifact with an unrelated engine build unless it is
confirmed compatible.
