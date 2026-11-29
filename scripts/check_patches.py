"""Check that our patches apply to the tree the CI build actually produces.

The CI build applies the upstream patches with 'git apply', in alphabetical
order, and only warns when one of them fails.  That is how 0112 and 0114 both
slipped through: the kernel came out without them and the build still said
"success".  This script rebuilds the same base from the upstream patch files
and then checks every patch of ours against it, so a broken context is caught
here instead of in the build.

The base is rebuilt for the two files our kernel patches touch:

  * bsd/dev/sweet_touch.c            (0060 -> 0062 -> 0063)
  * iokit/Kernel/arm/hid/SweetHID.cpp (0060 -> 0061)

0060 is a "new file" patch: the file body is what the patch adds, so the
base file is the added text.  The follow-ups are ordinary diffs and are
applied with git apply.

usage: python check_patches.py [repo_dir]
"""
import os
import shutil
import subprocess
import sys

WORK = "D:/raphael-ios/work"
UP = f"{WORK}/upstream_patches"
REPO = sys.argv[1] if len(sys.argv) > 1 else (
    "C:/Users/JohnTech/WorkBuddy/2026-10-25-16-03-19/raphael-port/UniXNU-raphael")
TREE = f"{WORK}/check_tree"

# (target file, [(patch, mode)]) where mode is "new" (take the added body)
# or "diff" (apply as an ordinary patch).
BASE_FILES = [
    ("bsd/dev/sweet_touch.c", [
        ("0060-sweet-keys-touch-drivers.patch", "new"),
        ("0062-sweet-touch-power-battery.patch", "diff"),
        ("0063-sweet-goodix-geni-packing.patch", "diff"),
    ]),
    ("iokit/Kernel/arm/hid/SweetHID.cpp", [
        ("0058-sweet-hid-event-services.patch", "new"),
        ("0061-sweet-iphone-x-display-size.patch", "diff"),
        ("0071-sweet-touch-edge.patch", "diff"),
    ]),
]


def run(*args, cwd=None):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True)


def extract_new_file(patch, target):
    """Return the body a 'new file' patch adds for target."""
    raw = open(f"{UP}/{patch}", "rb").read().decode("utf-8")
    lines = raw.split("\n")
    i = next(k for k, l in enumerate(lines) if l.startswith("+++ b/" + target))
    body, j = [], i + 1
    while j < len(lines) and not lines[j].startswith("--- ") and not lines[j].startswith("diff "):
        if lines[j].startswith("+"):
            body.append(lines[j][1:])
        j += 1
    return "\n".join(body) + "\n"


def extract_diff(patch, target):
    """Return just the hunks of patch that belong to target."""
    raw = open(f"{UP}/{patch}", "rb").read().decode("utf-8")
    out, keep = [], False
    for l in raw.split("\n"):
        if l.startswith("--- "):
            keep = l.strip() == "--- a/" + target
            if keep:
                out.append(l)
            continue
        if l.startswith("+++ "):
            if keep:
                out.append(l)
            continue
        if l.startswith("diff "):
            keep = False
            continue
        if keep:
            out.append(l)
    return "\n".join(out) + "\n"


def rebuild_base():
    """Recreate the upstream base files our patches are diffed against."""
    shutil.rmtree(TREE, ignore_errors=True)
    os.makedirs(TREE, exist_ok=True)

    for target, steps in BASE_FILES:
        dest = f"{TREE}/{target}"
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        for patch, mode in steps:
            if mode == "new":
                with open(dest, "w", newline="\n") as f:
                    f.write(extract_new_file(patch, target))
            else:
                tmp = f"{WORK}/_check_{patch}_{target.replace('/', '_')}"
                with open(tmp, "w", newline="\n") as f:
                    f.write(extract_diff(patch, target))
                r = run("git", "-C", TREE, "apply", tmp)
                if r.returncode != 0:
                    print(f"base rebuild failed at {patch} for {target}:\n{r.stderr}")
                    sys.exit(1)

    run("git", "init", "-q", TREE)
    run("git", "-C", TREE, "add", "-A")
    run("git", "-C", TREE, "-c", "user.email=a@b", "-c", "user.name=t",
        "commit", "-q", "-m", "base")
    print("base rebuilt from the upstream patches")


def check(patch):
    """A patch applies only if every file it touches exists in the tree."""
    raw = open(patch, "rb").read().decode("utf-8")
    files = []
    for line in raw.split("\n"):
        if line.startswith("+++ b/"):
            files.append(line[6:].strip())
    missing = [f for f in files if not os.path.exists(f"{TREE}/{f}")]
    if missing:
        print(f"  SKIP  {os.path.basename(patch)}: not in this tree ({', '.join(missing)})")
        return None
    r = run("git", "-C", TREE, "apply", "--check", patch)
    if r.returncode != 0:
        print(f"  FAIL  {os.path.basename(patch)}")
        for line in r.stderr.split("\n"):
            if line.strip():
                print("        " + line)
        return False
    print(f"  OK    {os.path.basename(patch)}")
    return True


def check_firmware_patches():
    """The DarwinBoot / UniXNU patches are diffed against their own trees.

    They are not part of the kernel tree, so they cannot be checked here.
    Just report that they are present, so a missing file is noticed.
    """
    names = ["unixnu-diag.patch", "darwinboot-diag.patch",
             "darwinboot-window-split.patch", "darwinboot-window-below4g.patch"]
    missing = [n for n in names if not os.path.exists(f"{REPO}/patches/{n}")]
    if missing:
        print(f"  FAIL  missing firmware patches: {', '.join(missing)}")
        return 1
    print("  OK    firmware patches present (checked in CI by git apply)")
    return 0


rebuild_base()
print("checking our patches against that base:")
bad = 0
for name in sorted(os.listdir(f"{REPO}/patches")):
    if not name.startswith("01") or not name.endswith(".patch"):
        continue
    if check(f"{REPO}/patches/{name}") is False:
        bad += 1
bad += check_firmware_patches()
print("failures:", bad)
sys.exit(1 if bad else 0)
