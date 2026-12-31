"""Run the planned write against an independent regular file, never the source."""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from engine import CFG, FS, SIZE, M, apply, filehash, log, need, parse, plan, read


def main(job):
    need(
        (job / "task.json").is_file() and not (job / "launched.json").exists(),
        "stage first",
    )
    task_hash = filehash(job / "task.json")
    task = json.loads((job / "task.json").read_text())
    unit = task["origin"]["unit"]
    src = job / "mmcblk0.img"
    need(
        src.is_file() and not src.is_symlink() and src.stat().st_size == SIZE,
        "regular backup only",
    )
    need(filehash(src) == task["backup"]["mmcblk0"], "source digest")
    need(shutil.disk_usage(job).free > SIZE + M, "scratch space")
    with tempfile.TemporaryDirectory(dir=job) as t:
        dest = Path(t) / "rehearsal.img"
        shutil.copyfile(src, dest)
        need(
            not dest.samefile(src) and filehash(dest) == task["backup"]["mmcblk0"],
            "independent clone",
        )
        with dest.open("rb") as f:
            report, rows = plan(f, unit, job / "stage", task["fs"])
        need(report == task["report"], "different plan")
        apply(dest, report, rows, lambda: None, simulation=True)
        with dest.open("rb") as f:
            env = parse(read(f, 132 * M, 65536))
            need(
                env[b"serial"].decode() == unit["sn"]
                and env[b"ethaddr"].decode() == unit["mac"],
                "identity",
            )
            for k in FS:
                need(rows[k][2] == task["fs"][k], "filesystem")
            need(rows["mpt"][2] == CFG["files"]["mpt"][1], "MPT")
        need(filehash(job / "task.json") == task_hash, "task changed")
        (job / "rehearsal.sha256").write_text(task_hash + "\n")
        log(
            "PASS offline rehearsal",
            len(rows),
            "writes",
            len(report["keep"]),
            "untouched ranges",
        )


if __name__ == "__main__":
    os.umask(0o077)
    main(Path(sys.argv[1]))
