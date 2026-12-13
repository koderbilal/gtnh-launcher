"""Version ordering compatible with the MultiMC/Prism rules (so "replace a library if the new one is newer"
picks the same winner they do). Sections are numeric, textual or pre-release ("-beta"); a missing section sorts
below any real one, except that a release beats a pre-release."""

from __future__ import annotations

from functools import cmp_to_key
from typing import Sequence

Section = tuple[str, str]  # (kind, value); kind: null | text | num | pre


def parse_version(text: str) -> list[Section]:
    sections: list[Section] = []
    i, n = 0, len(text)
    while i < n:
        kind, value = "text", ""
        c = text[i]
        if c == "+":
            break  # build metadata is ignored
        if c in "- ":
            value += c
            i += 1
            if i < n and not text[i].isdigit():
                kind = "pre"
        elif c.isdigit():
            kind = "num"
        while i < n:
            r = text[i]
            if (
                r.isdigit() != (kind == "num")
                or (r == " " and kind == "num")
                or (r == "-" and kind != "pre")
                or r == "+"
            ):
                break
            value += r
            i += 1
        if value:
            if kind == "num":
                value = value.lstrip("0")
            sections.append((kind, value))
    return sections


def _cmp_section(a: Section, b: Section) -> int:
    ka, va = a
    kb, vb = b
    if ka == "num" and kb == "num":
        if len(va) != len(vb):
            return -1 if len(va) < len(vb) else 1
        return (va > vb) - (va < vb)
    if ka == "null":
        return 1 if kb == "pre" else -1
    if kb == "null":
        return -1 if ka == "pre" else 1
    for x, y in zip(va, vb):
        if x != y:
            return -1 if ord(x) < ord(y) else 1
    return (len(va) > len(vb)) - (len(va) < len(vb))


def compare_versions(a: str, b: str) -> int:
    sa: Sequence[Section] = parse_version(a)
    sb: Sequence[Section] = parse_version(b)
    null: Section = ("null", "")
    for i in range(max(len(sa), len(sb))):
        c = _cmp_section(sa[i] if i < len(sa) else null, sb[i] if i < len(sb) else null)
        if c:
            return c
    return 0


version_key = cmp_to_key(compare_versions)
