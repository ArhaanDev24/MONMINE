#!/usr/bin/env python3
"""Update MONMINE's own files to the latest version on GitHub.

Works for every kind of install:
  * git clone            -> git pull from the repo's default branch
  * ZIP / one-line install (no git), or a pull that fails
                         -> download the latest version and copy it over this folder
Your settings (monmine.conf, monmine.local.conf), the compiled miner (build/),
and run/ and logs/ are never touched.

  python3 lib/update.py           update now
  python3 lib/update.py --check   only say whether an update is available
"""
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mm  # noqa: E402

KEEP = {"monmine.conf", "monmine.local.conf", "build", "run", "logs", ".git"}


def _git(*args, timeout=120):
    return subprocess.run(["git", "-c", "safe.directory=*", "-C", mm.HOME] + list(args),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
                          creationflags=0x08000000 if mm.IS_WINDOWS else 0)


def via_git(log):
    if not os.path.isdir(os.path.join(mm.HOME, ".git")) or not shutil.which("git"):
        return False
    try:
        # origin HEAD = the repo's default branch, even if it was renamed since cloning
        r = _git("pull", "--ff-only", "origin", "HEAD")
    except (OSError, subprocess.TimeoutExpired) as e:
        log("git pull didn't work (%s); downloading instead" % e)
        return False
    if r.returncode != 0:
        log("git pull didn't work (%s); downloading instead" % r.stdout.decode(errors="ignore").strip()[-200:])
        return False
    return True


def _safe_members(tar):
    for m in tar.getmembers():
        name = m.name.replace("\\", "/")
        if name.startswith("/") or ".." in name.split("/") or m.issym() or m.islnk() or m.isdev():
            continue
        yield m


def via_download(log):
    tmp = tempfile.mkdtemp(prefix="monmine-update-")
    try:
        log("downloading the latest MONMINE from GitHub")
        req = urllib.request.Request(mm.ARCHIVE_URL, headers={"User-Agent": "MONMINE/" + mm.VERSION})
        archive = os.path.join(tmp, "monmine.tar.gz")
        with urllib.request.urlopen(req, timeout=60) as r, open(archive, "wb") as f:
            shutil.copyfileobj(r, f)
        out = os.path.join(tmp, "x")
        with tarfile.open(archive) as tar:
            tar.extractall(out, members=list(_safe_members(tar)))
        tops = os.listdir(out)
        if len(tops) != 1 or not os.path.exists(os.path.join(out, tops[0], "lib", "mm.py")):
            raise RuntimeError("the download doesn't look like MONMINE")
        src = os.path.join(out, tops[0])
        for root, dirs, files in os.walk(src):
            rel = os.path.relpath(root, src)
            if rel == ".":
                dirs[:] = [d for d in dirs if d not in KEEP]
                files = [f for f in files if f not in KEEP]
            dest_dir = os.path.join(mm.HOME, rel) if rel != "." else mm.HOME
            os.makedirs(dest_dir, exist_ok=True)
            for name in files:
                dst = os.path.join(dest_dir, name)
                part = dst + ".new"
                shutil.copy2(os.path.join(root, name), part)
                os.replace(part, dst)  # atomic: a running MONMINE never sees half a file
        return True
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def give_back_to_owner():
    """Updated by the background service (root)? Hand the files back to the
    user who installed MONMINE, so they can still update or delete it."""
    if mm.IS_WINDOWS or os.geteuid() != 0:
        return
    st = os.stat(mm.HOME)
    if st.st_uid == 0:
        return
    for root, dirs, files in os.walk(mm.HOME):
        if root == mm.HOME:
            dirs[:] = [d for d in dirs if d not in ("build", "run", "logs")]
        for name in dirs + files:
            try:
                os.lchown(os.path.join(root, name), st.st_uid, st.st_gid)
            except OSError:
                pass


def run(log=print):
    """Returns (ok, message, xmrig_changed)."""
    before = mm.VERSION
    old_xmrig = mm.load()["XMRIG_VERSION"]
    try:
        if not via_git(log):
            via_download(log)
    except Exception as e:
        return False, "update failed: %s" % (getattr(e, "reason", None) or e), False
    give_back_to_owner()
    rel = mm._read_release(os.path.join(mm.HOME, "version.json"))
    now = str(rel.get("version") or before)
    # the XMRig version comes with MONMINE: keep the PC's settings in step
    new_xmrig = rel.get("xmrig") or old_xmrig
    if new_xmrig != old_xmrig and os.path.exists(mm.CONF):
        mm.save_values(mm.CONF, {"XMRIG_VERSION": new_xmrig})
    if mm.newer(now, before):
        return True, "updated MONMINE %s → %s" % (before, now), new_xmrig != old_xmrig
    return True, "MONMINE %s is the latest version" % now, new_xmrig != old_xmrig


def main():
    if "--check" in sys.argv:
        info = mm.check_update(max_age=0)
        if not info:
            print("Couldn't check for updates (no internet?)")
            return 1
        if info["newer"]:
            print("MONMINE %s is available (you have %s)" % (info["version"], mm.VERSION))
            for n in info["notes"]:
                print("  • " + n)
        else:
            print("MONMINE %s is the latest version" % mm.VERSION)
        return 0
    ok, msg, xmrig_changed = run(lambda m: print("  " + m))
    print(("  " if ok else "  ✗ ") + msg)
    if xmrig_changed:
        print("  XMRIG_CHANGED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
