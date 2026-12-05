#!/usr/bin/env python3
"""Static audit of GoldSrc user message sizes in the merged BHL x OP4 tree.

The engine validates a user message against the size it was registered with
(``REG_USER_MSG("Name", size)``) and the client parses the message with the
layout the stock engine expects. When the server writes fewer bytes than the
client reads, the engine reports

    User Msg 'Name': N bytes written, expected M

and the client reads past the end of the message. That is exactly what
happened with ScoreInfo: the merged server registers 9 bytes and the client
reads 9, but several Opposing Force derived writers still sent the 5-byte
OP4 layout.

For every message the server registers, this tool compares:

* the bytes each server writer sends, against the registered size, and
* the bytes each client parser reads, against what the server sends.

Rules:

* a server write larger than the registered size is a failure (the engine
  refuses the message),
* a client parser that reads more bytes than the server sends is a failure
  (the client reads past the end of the message),
* a server write smaller than the registered size is reported as a note: the
  engine pads such messages with zeros, but the client engine can still warn
  about the size.

Messages with a variable length (registered as -1, or written/read with a
string) are reported but not judged. This is a text audit, not a runtime
test: it does not evaluate conditions and cannot see writes performed by
other helpers.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TREE = ROOT / "bhl-op4"

SERVER = TREE / "src/game/server"
CLIENT = TREE / "src/game/client"

WRITE_SIZES = {
    "WRITE_BYTE": 1,
    "WRITE_CHAR": 1,
    "WRITE_SHORT": 2,
    "WRITE_LONG": 4,
    "WRITE_FLOAT": 4,
    "WRITE_COORD": 2,
    "WRITE_SHORTCOORD": 2,
    "pfnWriteByte": 1,
    "pfnWriteChar": 1,
    "pfnWriteShort": 2,
    "pfnWriteLong": 4,
    "pfnWriteFloat": 4,
}
VARIABLE_WRITES = ("WRITE_STRING", "pfnWriteString")
READ_SIZES = {
    "READ_BYTE": 1,
    "READ_CHAR": 1,
    "READ_SHORT": 2,
    "READ_LONG": 4,
    "READ_FLOAT": 4,
    "READ_COORD": 2,
    "READ_SHORTCOORD": 2,
}
VARIABLE_READS = ("READ_STRING", "SAFE_READ_STRING")

REG_RE = re.compile(
    r'gmsg(?P<var>\w+)\s*=\s*REG_USER_MSG\(\s*"(?P<name>[^"]+)"\s*,\s*(?P<size>-?\d+)\s*\)')
# An if/else pair that writes one value in each branch only sends one of them.
IF_ELSE_RE = re.compile(
    r'if\s*\([^)]*\)\s*(?P<then>WRITE_\w+|pfnWrite\w+)\s*\([^;]*\)\s*;'
    r'(?:\s*//[^\n]*)?\s*else\s*(?P<else>WRITE_\w+|pfnWrite\w+)\s*\([^;]*\)\s*;')

SERVER_SOURCES: set[Path] = set()
CLIENT_SOURCES: set[Path] = set()


def compiled_sources(root: Path) -> set[Path]:
    """Files listed in the CMake source lists of a directory tree."""
    sources: set[Path] = set()
    for cmake in sorted(root.rglob("CMakeLists.txt")):
        for match in re.finditer(r'([\w./+-]+\.cpp)', cmake.read_text(errors="replace")):
            candidate = (cmake.parent / match.group(1)).resolve()
            if candidate.is_file():
                sources.add(candidate)
    return sources


def registered_sizes() -> dict[str, tuple[int, str]]:
    """message name -> (size, file that registers it)."""
    found: dict[str, tuple[int, str]] = {}
    for path in sorted(SERVER.rglob("*.cpp")):
        if "reference" in path.parts or path not in SERVER_SOURCES:
            continue
        for match in REG_RE.finditer(path.read_text(errors="replace")):
            name = match.group("name")
            size = int(match.group("size"))
            rel = path.relative_to(ROOT).as_posix()
            if name in found and found[name][0] != size:
                raise SystemExit(
                    f"{rel}: message {name} registered twice with different sizes "
                    f"({found[name][0]} and {size})")
            found[name] = (size, rel)
    return found


def blocks(text: str) -> list[tuple[str, str]]:
    """Yield (variable, body) for every user message block in a file."""
    out: list[tuple[str, str]] = []
    for match in re.finditer(
            r'(MESSAGE_BEGIN\s*\([^;]*?\)|pfnMessageBegin\s*\([^;]*?\))\s*;', text):
        var_match = re.search(r'gmsg(\w+)', match.group(1))
        if not var_match:
            continue
        end = re.search(r'(?:MESSAGE_END\s*\(\s*\)|pfnMessageEnd\s*\(\s*\))\s*;', text[match.end():])
        if not end:
            continue
        out.append((var_match.group(1), text[match.end():match.end() + end.start()]))
    return out


def count_writes(body: str) -> tuple[int | None, list[str]]:
    """Bytes written by a message block, or None when it is not a fixed size."""
    body = IF_ELSE_RE.sub(lambda m: m.group("then") + "(0);", body)
    if re.search(r'\b(for|while)\s*\(', body):
        return None, ["loop"]
    total = 0
    names: list[str] = []
    for name, size in WRITE_SIZES.items():
        count = len(re.findall(r'\b' + name + r'\s*\(', body))
        if count:
            total += size * count
            names.append(f"{name}x{count}")
    for name in VARIABLE_WRITES:
        count = len(re.findall(r'\b' + name + r'\s*\(', body))
        if count:
            names.append(f"{name}x{count}")
            return None, names
    return total, names


def count_reads(body: str) -> tuple[int | None, list[str]]:
    total = 0
    names: list[str] = []
    for name, size in READ_SIZES.items():
        count = len(re.findall(r'\b' + name + r'\s*\(', body))
        if count:
            total += size * count
            names.append(f"{name}x{count}")
    for name in VARIABLE_READS:
        count = len(re.findall(r'\b' + name + r'\s*\(', body))
        if count:
            names.append(f"{name}x{count}")
            return None, names
    return total, names


def audit() -> tuple[list[str], list[str]]:
    """Return (problems, notes)."""
    registry = registered_sizes()
    var_to_name: dict[str, str] = {}
    for path in sorted(SERVER.rglob("*.cpp")):
        if "reference" in path.parts or path not in SERVER_SOURCES:
            continue
        for match in REG_RE.finditer(path.read_text(errors="replace")):
            var_to_name[match.group("var")] = match.group("name")

    problems: list[str] = []
    notes: list[str] = []

    # message name -> list of (file, bytes written)
    writes: dict[str, list[tuple[str, int | None]]] = {}
    for path in sorted(SERVER.rglob("*.cpp")):
        if "reference" in path.parts or path not in SERVER_SOURCES:
            continue
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(errors="replace")
        for var, body in blocks(text):
            name = var_to_name.get(var)
            if name is None:
                continue
            written, names = count_writes(body)
            writes.setdefault(name, []).append((rel, written))
            if written is None:
                notes.append(f"{rel}: {name} writes a variable length ({', '.join(names)})")
                continue
            size, _ = registry[name]
            if size < 0:
                continue
            if written > size:
                problems.append(
                    f"{rel}: server writes {written} bytes for {name} "
                    f"({', '.join(names)}), registered size is {size}")
            elif written < size:
                notes.append(
                    f"{rel}: server writes {written} bytes for {name} "
                    f"({', '.join(names)}), registered size is {size} (engine pads)")

    # Client parsers are named MsgFunc_<MessageName>.
    for path in sorted(CLIENT.rglob("*.cpp")):
        if path not in CLIENT_SOURCES:
            continue
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(errors="replace")
        for match in re.finditer(
                r'\bMsgFunc_(?P<name>\w+)\s*\(\s*const\s+char\s*\*\s*\w+\s*,\s*int\s+\w+\s*,\s*void\s*\*\s*\w+\s*\)',
                text):
            name = match.group("name")
            if name not in registry:
                continue
            size, _ = registry[name]
            if size < 0:
                continue
            start = match.end()
            end = text.find("\n}", start)
            body = text[start:end if end != -1 else len(text)]
            read, names = count_reads(body)
            if read is None:
                notes.append(f"{rel}: {name} reads a variable length ({', '.join(names)})")
                continue
            if read == 0:
                continue
            sent = writes.get(name)
            if not sent:
                notes.append(f"{rel}: {name} reads {read} bytes but the server never sends it")
                continue
            for site, written in sent:
                if written is None:
                    continue
                if read > written:
                    problems.append(
                        f"{rel}: client reads {read} bytes for {name} "
                        f"({', '.join(names)}) but {site} sends {written}")
    return problems, notes


def main() -> int:
    global SERVER_SOURCES, CLIENT_SOURCES
    SERVER_SOURCES = compiled_sources(SERVER)
    CLIENT_SOURCES = compiled_sources(CLIENT)
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true",
                        help="exit non-zero when a size mismatch is found")
    parser.add_argument("--notes", action="store_true",
                        help="also print messages with a variable length")
    args = parser.parse_args()

    problems, notes = audit()
    for note in notes:
        if args.notes:
            print(f"note: {note}")
    for problem in problems:
        print(f"FAIL: {problem}")
    registry = registered_sizes()
    print(f"  registered messages : {len(registry)}")
    print(f"  size mismatches     : {len(problems)}")
    if problems:
        return 1 if args.check else 0
    print("  == USER MESSAGE SIZES OK ==")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
