# Lambda-fix / Opposing Force — Linux build

This is a **Linux ELF32/i386 build** of the merged BHL + OP4 client and server.
It is not a Windows package. It does not include copyrighted Opposing Force
maps, models, sounds, sprites, or event files; use a legitimate installation
with its `gearbox/` folder.

## Install

1. Extract the `lambda-fix/` directory beside Half-Life's `gearbox/` and `valve/`
   directories (do not place it inside `gearbox/`).
2. Launch the Linux Half-Life executable with `-game lambda-fix -console`. The
   mod starts at `of0a0` and resolves OP4 assets through `fallback_dir gearbox`.
3. The client requires the 32-bit SDL2 runtime available to the GoldSrc/Steam
   runtime (`libSDL2-2.0.so.0`).

## Build/runtime status

Fresh 32-bit client.so and hl.so were compiled from the current `bhl-op4/` source.
Both are ELF32/i386; the client uses a GLIBC 2.17 baseline and the build reports
zero unresolved symbols from this project. This proves compilation/linking, not
that the mod has been launched in GoldSrc. No game runtime or licensed OP4 assets
were available here, so the runtime test status is **not tested**. See the archive-root `BUILD_EVIDENCE/` folder for compiler and source evidence.
