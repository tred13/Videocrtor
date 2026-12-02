#!/usr/bin/env python3
"""Fail when a reply to the human contains an English sentence.

The project rule is Arabic only. This is the guard that runs before a reply
is sent; it prints OK when every prose line is Arabic, or ENGLISH with the
offending line numbers.

Lines are exempt when they are clearly not prose written for the human:
fenced code blocks, table rows, and lines that are only paths, commands or
quoted output. Those keep their original language on purpose.
"""

from __future__ import annotations

import argparse
import re
import sys

ARABIC = re.compile(r"[\u0600-\u06FF]")
LATIN_WORD = re.compile(r"[A-Za-z]{2,}")
CODEISH = re.compile(
    r"^\s*(?:[-*]\s*)?(?:"
    r"[`{(\[].*[`)}\]]|"
    r"[\w./@-]+\.(?:py|js|mjs|json|md|html|ipynb|txt|glb|png)|"
    r"https?://|"
    r"[\w.-]+\([\w, .]*\)|"
    r"\$ |"
    r"[A-Za-z_][\w-]*\s*=|"
    r"[\w./-]+\.mjs"
    r")\s*$"
)


def is_prose(line: str) -> bool:
    text = line.strip()
    if not text:
        return False
    if not LATIN_WORD.search(text):
        return False
    if CODEISH.match(text):
        return False
    return True


def scan(text: str) -> list[tuple[int, str]]:
    bad: list[tuple[int, str]] = []
    in_fence = False
    for number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if stripped.startswith("|"):
            continue
        if ARABIC.search(line):
            continue
        if is_prose(line):
            bad.append((number, stripped))
    return bad


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", help="file holding the draft reply")
    parser.add_argument("--text", help="the draft reply itself")
    args = parser.parse_args()

    if args.file:
        with open(args.file, encoding="utf-8") as handle:
            draft = handle.read()
    elif args.text:
        draft = args.text
    else:
        draft = sys.stdin.read()

    bad = scan(draft)
    if not bad:
        print("OK")
        return 0

    print("ENGLISH")
    for number, line in bad:
        print(f"{number}: {line}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
