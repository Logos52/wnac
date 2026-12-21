#!/usr/bin/env python3
"""Byte-compile every Python file and reject comments other than shebangs and URLs."""
import pathlib
import py_compile
import sys
import tokenize

ROOT = pathlib.Path(__file__).resolve().parents[1]
SKIP = {".git", "__pycache__", "node_modules"}


def py_files(root):
    found = []
    for path in pathlib.Path(root).rglob("*.py"):
        if SKIP.intersection(path.parts):
            continue
        found.append(path)
    return sorted(found)


def allowed(text):
    if text.startswith("#!"):
        return True
    return "https://" in text or "http://" in text


def bad_comments(path):
    found = []
    with path.open("rb") as handle:
        for tok in tokenize.tokenize(handle.readline):
            if tok.type != tokenize.COMMENT or allowed(tok.string):
                continue
            found.append(tok.start[0])
    return found


def scan(root):
    root = pathlib.Path(root)
    found = []
    for path in py_files(root):
        try:
            py_compile.compile(str(path), doraise=True)
        except py_compile.PyCompileError as exc:
            found.append(f"{path.name}: {exc}")
            continue
        for line in bad_comments(path):
            found.append(f"{path.relative_to(root)}:{line}: comment is not a shebang or a URL")
    return found


def main(root=None):
    found = scan(ROOT if root is None else root)
    for item in found:
        sys.stderr.write(item + "\n")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
