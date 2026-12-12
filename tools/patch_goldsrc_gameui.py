#!/usr/bin/env python3
"""Remove only the stock Multiplayer page from GoldSRC-Engine OptionsDialog."""
from __future__ import annotations

import argparse
import re
from pathlib import Path


INCLUDE = '#include "OptionsSubMultiplayer.h"\n'
ADVANCED_PAGE_INCLUDE = '#include "MultiplayerAdvancedDialog.h"\n'

# Keep patterns whitespace-tolerant: the upstream second condition has a
# trailing space before its newline, so a line-ending-sensitive diff is brittle.
MULTIPLAYER_BLOCKS = (
    re.compile(
        r'\tif\(\s*ModInfo\(\)\.IsMultiplayerOnly\(\)\s*&&\s*'
        r'!ModInfo\(\)\.IsSinglePlayerOnly\(\)\s*\)\s*\{\s*'
        r'AddPage\(\s*new COptionsSubMultiplayer\(\s*this\s*\)\s*,\s*'
        r'"#GameUI_Multiplayer"\s*\);\s*\}\s*',
        re.MULTILINE,
    ),
    re.compile(
        r'\tif\(\s*!ModInfo\(\)\.IsMultiplayerOnly\(\)\s*&&\s*'
        r'\(\s*!ModInfo\(\)\.IsSinglePlayerOnly\(\)\s*\|\|\s*'
        r'!stricmp\(\s*ModInfo\(\)\.GetGameDescription\(\)\s*,\s*'
        r'"Half-Life"\s*\)\s*\)\s*\)\s*\{\s*'
        r'AddPage\(\s*new COptionsSubMultiplayer\(\s*this\s*\)\s*,\s*'
        r'"#GameUI_Multiplayer"\s*\);\s*\}\s*',
        re.MULTILINE,
    ),
)


def patch_text(source: str) -> str:
    if source.count(INCLUDE) != 1:
        raise ValueError("expected exactly one OptionsSubMultiplayer include")
    source = source.replace(INCLUDE, ADVANCED_PAGE_INCLUDE, 1)

    for index, pattern in enumerate(MULTIPLAYER_BLOCKS, start=1):
        source, count = pattern.subn("\n", source)
        if count != 1:
            raise ValueError(f"expected exactly one Multiplayer AddPage block #{index}; found {count}")

    if "COptionsSubMultiplayer" in source or '"#GameUI_Multiplayer"' in source:
        raise ValueError("Multiplayer Options page references remain after patch")
    if 'new CMultiplayerAdvancedPage' not in source:
        raise ValueError("separate Advanced page changed unexpectedly")
    for page in ("COptionsSubKeyboard", "COptionsSubMouse", "COptionsSubAudio", "COptionsSubVideo"):
        if f"new {page}" not in source:
            raise ValueError(f"expected standard Options page {page} to remain")
    return source


def patch_taskbar_text(source: str) -> str:
    """Disconnect when entering New Game so cancel/Escape cannot resume a server."""
    signature = "void CTaskbar::OnOpenNewGameDialog()\n{\n"
    if source.count(signature) != 1:
        raise ValueError("expected exactly one CTaskbar::OnOpenNewGameDialog definition")
    body = source.split(signature, 1)[1]
    if 'engine->pfnClientCmd("disconnect\\n");' in body.split("}\n", 1)[0]:
        return source
    return source.replace(
        signature,
        signature + '\t// Leave the active multiplayer session before presenting New Game.\n'
        '\t// Otherwise Escape closes this dialog and resumes the old server.\n'
        '\tengine->pfnClientCmd("disconnect\\n");\n',
        1,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("options_dialog", type=Path)
    parser.add_argument("taskbar_cpp", type=Path, nargs="?", help="also disconnect when opening New Game")
    args = parser.parse_args()

    path = args.options_dialog
    patched = patch_text(path.read_text(encoding="utf-8"))
    path.write_text(patched, encoding="utf-8", newline="")
    print(f"Removed the standard Multiplayer Options page from {path}")

    if args.taskbar_cpp:
        taskbar = args.taskbar_cpp
        patched_taskbar = patch_taskbar_text(taskbar.read_text(encoding="utf-8"))
        taskbar.write_text(patched_taskbar, encoding="utf-8", newline="")
        print(f"Disconnects the active session when opening New Game in {taskbar}")


if __name__ == "__main__":
    main()
