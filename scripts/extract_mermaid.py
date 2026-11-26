#!/usr/bin/env python3
"""Extract every ```mermaid block from docs/**/*.md (and README.md) into .mmd files.

Output file names encode the source: <md path with / replaced by __>__block<N>.mmd
and a manifest.tsv (mmd file, markdown file, block number, start line) is written
next to them so render failures can name the markdown file and block.
Usage: python3 scripts/extract_mermaid.py OUT_DIR [repo_root]
"""
import re
import sys
from pathlib import Path

OPEN = re.compile(r"^(\s*)(`{3,}|~{3,})\s*mermaid\b")


def blocks(text):
    lines = text.splitlines()
    i = 0
    n = 0
    while i < len(lines):
        m = OPEN.match(lines[i])
        if not m:
            i += 1
            continue
        fence = m.group(2)
        start = i + 1
        body = []
        i += 1
        while i < len(lines) and not lines[i].strip().startswith(fence):
            body.append(lines[i])
            i += 1
        n += 1
        yield n, start, "\n".join(body) + "\n"
        i += 1


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    out = Path(sys.argv[1])
    root = Path(sys.argv[2] if len(sys.argv) > 2 else ".").resolve()
    out.mkdir(parents=True, exist_ok=True)
    files = sorted(root.glob("docs/**/*.md"))
    if (root / "README.md").exists():
        files.insert(0, root / "README.md")
    manifest = []
    for md in files:
        rel = md.relative_to(root).as_posix()
        for n, start, body in blocks(md.read_text(encoding="utf-8")):
            name = rel.replace("/", "__") + f"__block{n}.mmd"
            (out / name).write_text(body, encoding="utf-8")
            manifest.append(f"{name}\t{rel}\t{n}\t{start}")
    (out / "manifest.tsv").write_text("\n".join(manifest) + ("\n" if manifest else ""), encoding="utf-8")
    print(f"extracted {len(manifest)} mermaid blocks to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
