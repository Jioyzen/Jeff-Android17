"""Build empty target filesystems on Linux and unpack only allowlisted files."""

import os
import shutil
import subprocess as sp
import sys
import tarfile
from pathlib import Path

from engine import CFG, FS, ROOT, filehash, need, payloads, span


def unpack(release, out):
    expected = {}
    for line in (ROOT.parent / "SHA256SUMS").read_text().splitlines():
        h, n = line.split()
        expected[n] = h
    for n, h in expected.items():
        need(filehash(release / n) == h, "download " + n)
    out.mkdir(mode=0o700)
    with tarfile.open(release / "Jeff-Android17-R72.tar", "r:") as archive:
        seen = set()
        for f in archive:
            need(
                f.name in CFG["files"]
                and f.name not in seen
                and f.isfile()
                and f.size == CFG["files"][f.name][0],
                "archive entry",
            )
            with archive.extractfile(f) as src, (out / f.name).open("xb") as dst:
                shutil.copyfileobj(src, dst, 4 << 20)
            seen.add(f.name)
    payloads(out)
    print("PASS downloads, 8 firmware files, boot + recovery, DTB")


def empty(folder):
    hashes = {}
    for k in FS:
        img = folder / (k + ".ext4")
        with img.open("xb") as f:
            f.truncate(span(CFG["target"], k)[1])
        features = "^orphan_file,^metadata_csum_seed,^64bit"
        if k == "data":
            features += ",encrypt,quota,project"
        sp.run(
            [
                "mkfs.ext4",
                "-q",
                "-F",
                "-L",
                k,
                "-b",
                "4096",
                "-I",
                "256",
                "-m",
                "0",
                "-O",
                features,
                "-E",
                "lazy_itable_init=0,lazy_journal_init=0",
                img,
            ],
            check=True,
        )
        sp.run(["e2fsck", "-fn", img], check=True)
        hashes[k] = filehash(img)
        with (folder / (k + ".gz")).open("xb") as out:
            sp.run(["pigz", "-n", "-p", "4", "-1", "-c", img], stdout=out, check=True)
        img.unlink()
    return hashes


if __name__ == "__main__":
    os.umask(0o077)
    need(len(sys.argv) == 3, "prepare.py RELEASE_DIR NEW_PAYLOAD_DIR")
    unpack(*map(Path, sys.argv[1:]))
