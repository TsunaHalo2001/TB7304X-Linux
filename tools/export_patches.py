#!/usr/bin/env python3
"""Turn the changes in work/linux back into kernel/patches/, one patch per area in kernel/areas.txt.

Work on the kernel in work/linux, then run this. Files in no area stop the export, so nothing is
left out by accident. Build output is excluded through the kernel's .gitignore.
"""
import subprocess
import sys
from collections import OrderedDict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LINUX = REPO / "work/linux"
PATCHES = REPO / "kernel/patches"
STAMP = ".git/tb7304x-patches"


def git(*args, **kw):
    return subprocess.run(["git", "-C", LINUX, *args], check=True, capture_output=True, **kw).stdout


def main():
    rules = []
    order = OrderedDict()
    for line in (REPO / "kernel/areas.txt").read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            area, path = line.split()
            rules.append((path, area))
            order[area] = []

    # Make new files show up in the diff without staging their contents
    git("add", "--intent-to-add", "--all")
    changed = git("diff", "--name-only", "HEAD", text=True).split("\n")
    stray = []
    for path in filter(None, changed):
        matches = [r for r in rules if path.startswith(r[0])]
        if not matches:
            stray.append(path)
        else:
            order[max(matches, key=lambda r: len(r[0]))[1]].append(path)
    if stray:
        sys.exit("no area in kernel/areas.txt for:\n  " + "\n  ".join(stray))

    for old in PATCHES.glob("*.patch"):
        old.unlink()
    names = []
    for i, (area, paths) in enumerate((a, p) for a, p in order.items() if p):
        name = f"{i + 1:02}-{area}.patch"
        (PATCHES / name).write_bytes(git("diff", "--binary", "HEAD", "--", *paths))
        names.append(name)
    (PATCHES / "series").write_text("".join(n + "\n" for n in names))

    # work/linux now matches the patches
    sys.path.insert(0, str(REPO))
    from tb7304x.kernel import patches_id
    (LINUX / STAMP).write_text(patches_id() + "\n")
    print("exported:", *names, sep="\n  ")


if __name__ == "__main__":
    main()
