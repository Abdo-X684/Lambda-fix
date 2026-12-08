# Corresponding source code

The BHL VGUI2 client (and the Linux server) uses the immutable project source commit `f26b962f9afac8c52dd13535213bfc74475f31b9`:

https://github.com/Abdo-X684/Lambda-fix/tree/f26b962f9afac8c52dd13535213bfc74475f31b9

The Windows full OP4 server `opfor.dll` is a separate MSVC build from source commit `b244da8957e72acb8c428c2dfd59884af87e9ee0` ([workflow run 46846864120](https://github.com/Abdo-X684/Lambda-fix/actions/runs/46846864120)). The build integrates the pinned upstreams listed in `upstreams.json`; the resulting source is in `bhl-op4/`, with deterministic merge rules in `merge/` and build scripts in `tools/`. To reproduce the merged tree, install Python 3, CMake, and the required build toolchains, then run:

```sh
make fetch
python3 -m merge.bhl_base --check --out bhl-op4
```

Linux build instructions are in `docs/BHL_BASE_BUILD.md`. Windows build instructions are defined by `.github/workflows/windows-msvc.yml` and the successful Windows build is GitHub Actions run 46851430981. This archive contains platform binaries; corresponding source is not duplicated inside it.
