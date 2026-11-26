#!/usr/bin/env python3
"""Fail if a relative link in README.md or docs/**/*.md points to a missing file or directory.

#anchor fragments are stripped and NOT verified. External (scheme://, mailto:) links and
links inside fenced code blocks or inline code are ignored.
Usage: python3 scripts/check_links.py [repo_root]
"""
import re
import sys
from pathlib import Path
from urllib.parse import unquote

INLINE = re.compile(r"(?<!!)\[[^\]]*\]\(\s*(<[^>]*>|[^)\s]+)(?:\s+\"[^\"]*\")?\s*\)|!\[[^\]]*\]\(\s*(<[^>]*>|[^)\s]+)")
REF_DEF = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*(<[^>]*>|\S+)")
FENCE = re.compile(r"^\s*(```|~~~)")
INLINE_CODE = re.compile(r"`[^`]*`")
SKIP = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*:|//|#)")


def targets(text):
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        line = INLINE_CODE.sub("", line)
        for m in INLINE.finditer(line):
            yield lineno, m.group(1) or m.group(2)
        m = REF_DEF.match(line)
        if m:
            yield lineno, m.group(1)


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    files = sorted(root.glob("docs/**/*.md"))
    if (root / "README.md").exists():
        files.insert(0, root / "README.md")
    errors = 0
    checked = 0
    for md in files:
        for lineno, raw in targets(md.read_text(encoding="utf-8")):
            link = raw.strip("<>")
            if not link or SKIP.match(link):
                continue
            path = unquote(link.split("#", 1)[0].split("?", 1)[0])
            if not path:
                continue
            dest = (root / path.lstrip("/")) if path.startswith("/") else (md.parent / path)
            checked += 1
            if not dest.exists():
                errors += 1
                print(f"BROKEN LINK {md.relative_to(root)}:{lineno}: ({raw}) -> {dest.resolve()} not found")
    print(f"checked {checked} relative links in {len(files)} files, {errors} broken")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
