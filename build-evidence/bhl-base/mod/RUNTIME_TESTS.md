# Required GoldSrc test table

> **There is no GoldSrc engine in this environment.** No in-game test was run here.
> The last column records prior maintainer reports only; it is not an independently verified test result.
> Per-aspect behavior (reload, fire, animation, and so on) remains not tested unless explicitly documented.

| Item | Server logic | Client prediction | HUD/ammo | Reload | Fire | Animation | Sound | Effects | Model | Historical report (unverified) |
|---|---|---|---|---|---|---|---|---|---|---|
| Desert Eagle | OP4 source present | OP4 source present | source wiring only | not tested | not tested | not tested | not tested | not tested | from installed `gearbox` | previously reported working; not independently verified |
| Pipe Wrench | OP4 source present | OP4 source present | source wiring only | not tested | not tested | not tested | not tested | not tested | from installed `gearbox` | previously reported working; not independently verified |
| M249 | OP4 source present | OP4 source present | source wiring only | not tested | not tested | not tested | not tested | not tested | from installed `gearbox` | previously reported working; not independently verified |
| Displacer | OP4 source present | OP4 source present | source wiring only | not tested | not tested | not tested | not tested | not tested | from installed `gearbox` | previously reported working; not independently verified |
| Shock Rifle / weapon_shockroach alias | OP4 source present | OP4 source present | source wiring only | not tested | not tested | not tested | not tested | not tested | from installed `gearbox` | previously reported working; not independently verified |
| Spore Launcher | OP4 source present | OP4 source present | source wiring only | not tested | not tested | not tested | not tested | not tested | from installed `gearbox` | previously reported working; not independently verified |
| Sniper Rifle | OP4 source present | OP4 source present | source wiring only | not tested | not tested | not tested | not tested | not tested | from installed `gearbox` | previously reported working; not independently verified |
| Knife | OP4 source present | OP4 source present | source wiring only | not tested | not tested | not tested | not tested | not tested | from installed `gearbox` | previously reported working; not independently verified |
| Penguin | OP4 source present | OP4 source present | source wiring only | not tested | not tested | not tested | not tested | not tested | from installed `gearbox` | previously reported working; not independently verified |
| Grapple | OP4 source present | OP4 source present | source wiring only | not tested | not tested | not tested | not tested | not tested | from installed `gearbox` | previously reported working; not independently verified |
| Original intro music | — | — | — | — | — | — | copied from `gearbox/media` only | — | — | OP4 music previously reported; not independently verified |
| Map music `trigger_cdaudio` | external OP4 maps | — | — | — | — | — | copied from `gearbox/media` only | — | — | OP4 music previously reported; not independently verified |
| `of0a0` / `ofboot0` campaign | OP4 server | — | — | — | — | — | — | — | external maps | previously reported working; not independently verified |
| BHL VGUI2 menus | — | BHL client | — | — | — | — | — | — | — | previously reported working; not independently verified |
| `impulse 101` for the ten weapons | OP4 server source | — | — | — | — | — | — | — | — | source-level reference match; runtime unverified |
| `env_spritetrain` | OP4 SpriteTrain source ported | — | — | — | — | — | not tested | not tested | external sprite/model | not tested |
| `trigger_geneworm_hit` | OP4 trigger source ported | — | — | — | — | — | not tested | not tested | — | not tested |
| `trigger_playerfreeze` | OP4 trigger source ported | — | — | — | — | — | — | — | — | not tested |
| `trigger_ctfgeneric` | OP4 CTF trigger source ported | — | — | — | — | — | — | — | — | not tested |
| `info_player_coop` | registered as BHL CPointEntity | — | — | — | — | — | — | — | — | not tested |
| `item_vest` | alias to OP4/HL `item_suit` source | — | — | — | — | — | — | external suit model | not tested |
| `trigger_kill_nogib` | OP4 trigger ported; active SOLID_TRIGGER | — | — | — | — | — | not tested | not tested | — | not tested |

## Test protocol for the user

1. Unzip into `Half-Life/lambda-fix/` next to `valve/` and `gearbox/`, then run `setup_op4_media.bat` once.
2. Run `hl.exe -game lambda-fix -console`; record the start of `of0a0`, the intro music, and the music of the first `trigger_cdaudio`.
3. `sv_cheats 1; impulse 101`; for each weapon: select it, HUD icon/ammo, fire, empty magazine, reload, switch away/to, sound, view/world model, effects.
4. Special tests: Grapple on a valid surface; Penguin and watch `monster_penguin`; Displacer primary/secondary/self-teleport; Shock Rifle primary/secondary and recharge.
5. Record video/console for each row. Per-aspect details I have not checked stay **not tested**.
