"""Private per-job CE worker. The host sends source code and public images only."""

import fcntl
import json
import os
import re
import stat
import sys
from pathlib import Path

from engine import (
    CFG,
    DEV,
    ROOT,
    SIZE,
    M,
    apply,
    filehash,
    inspect,
    log,
    need,
    plan,
    validate_id,
)


def text(path):
    return Path(path).read_text().strip()


def identity():
    need(
        "CoreELEC" in text("/etc/os-release") and os.uname().release == "5.15.196",
        "CE kernel",
    )
    node = Path("/sys/block/mmcblk0").resolve(strict=True)
    need(
        text(node / "device/type") == "MMC" and text(node / "device/name") == "8GTF4R",
        "eMMC model",
    )
    need(
        text(node / "queue/logical_block_size") == "512"
        and int(text(node / "size")) * 512 == SIZE,
        "capacity",
    )
    need(
        stat.S_ISBLK(DEV.stat().st_mode)
        and DEV.stat().st_rdev == os.makedev(*map(int, text(node / "dev").split(":"))),
        "device node",
    )
    need(
        "sdio:c07v024CdB822"
        in [text(p) for p in Path("/sys/bus/sdio/devices").glob("*/modalias")],
        "RTL8822BS",
    )
    mounts = {}
    for r in text("/proc/self/mountinfo").splitlines():
        fields = r.split()
        p = (Path("/sys/dev/block") / fields[2]).resolve()
        need(
            not fields[2].startswith("179:") and p != node and node not in p.parents,
            "eMMC mounted",
        )
        if fields[4] in ("/flash", "/storage"):
            need(
                fields[4] not in mounts
                and any(re.fullmatch("usb[0-9]+", s) for s in p.parts),
                "external USB",
            )
            mounts[fields[4]] = p.parent
    need(len(mounts) == 2 and mounts["/flash"] == mounts["/storage"], "split USB")
    need(
        len(text("/proc/swaps").splitlines()) == 1
        and not any(any(p.iterdir()) for p in node.rglob("holders")),
        "busy eMMC",
    )
    update = Path("/storage/.update")
    need(not update.exists() or not any(update.iterdir()), "pending CE update")
    need(
        ROOT == Path.cwd()
        and ROOT.stat().st_dev == Path("/storage").stat().st_dev
        and re.fullmatch(r"/storage/[.]jeff72-[a-f0-9]{16}", str(ROOT)),
        "job path",
    )
    cmd = text("/proc/cmdline").split()

    def arg(k):
        vals = [v.split("=", 1)[1] for v in cmd if v.startswith(k + "=")]
        need(len(vals) == 1, "cmdline " + k)
        return vals[0]

    u = {
        "sn": arg("androidboot.serialno"),
        "cid": text(node / "device/cid"),
        "mac": text("/sys/class/net/eth0/address").lower(),
        "wifi": text("/sys/class/net/wlan0/address").lower(),
    }
    validate_id(u)
    need(u["mac"] == arg("androidboot.mac").lower(), "boot MAC")
    for i in "01":
        need(
            filehash(Path(str(DEV) + "boot" + i)) == CFG["boot_hw"], "hardware boot" + i
        )
    return u


def probe():
    unit = identity()
    for k, h in CFG["ce"].items():
        need(filehash(Path("/flash") / k) == h, "CE file " + k)
    with DEV.open("rb", buffering=0) as f:
        before = inspect(f, unit)
    for n, (o, z, _) in CFG["inputs"][before["profile"]]["layout"].items():
        path = Path("/sys/class/block") / n
        need(
            path.resolve().parent == Path("/sys/block/mmcblk0").resolve()
            and int(text(path / "start")) == o * 2048
            and int(text(path / "size")) == z * 2048,
            "partition " + n,
        )
    return {
        "unit": unit,
        "before": before,
        "boot_id": text("/proc/sys/kernel/random/boot_id"),
    }


def save(name, data):
    with open(name, "x") as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())


def main(action):
    if action == "probe":
        result = probe()
        save("origin.json", result)
        print(json.dumps(result))
        return
    origin = json.loads(text("origin.json"))

    def guard():
        need(
            identity() == origin["unit"]
            and text("/proc/sys/kernel/random/boot_id") == origin["boot_id"],
            "target changed",
        )

    if action == "cleanup":
        guard()
        task = json.loads(text("task.json"))
        need(
            json.loads(text("success.json"))["task"] == filehash(Path("task.json"))
            and "PASS FINAL R72" in text("run.log"),
            "receipt",
        )
        expected = set(CFG["files"]) | {"data.gz", "cache.gz", "metadata.gz"}
        need(set(task["files"]) == expected, "cleanup list")
        for name in expected:
            path = ROOT / name
            if path.exists():
                need(
                    path.is_file() and not path.is_symlink(), "unexpected staging file"
                )
                path.unlink()
        return
    if action == "receipt":
        guard()
        print(text("success.json"))
        return
    need(not Path("started").exists(), "job already started")
    need(probe() == origin, "source changed")
    if action in ("mmcblk0", "mmcblk0boot0", "mmcblk0boot1"):
        with open("/dev/" + action, "rb", buffering=0) as f:
            while True:
                buf = f.read(4 * M)
                if not buf:
                    break
                sys.stdout.buffer.write(buf)
        return
    need(action in ("check", "install"), "action")
    task = json.loads(text("task.json"))
    need(task["origin"] == origin, "wrong unit")
    need(all(filehash(Path(k)) == h for k, h in task["files"].items()), "stage files")
    with open("/run/jeff-r72.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        log("Checking staged files, layout, untouched ranges")
        with DEV.open("rb", buffering=0) as f:
            report, rows = plan(f, origin["unit"], ROOT, task["fs"])
        need(report == task["report"], "plan differs from offline backup")
        log("PASS staged plan", len(rows))
        if action == "check":
            save("checked.json", {"task": filehash(Path("task.json"))})
            return
        need(
            json.loads(text("checked.json"))["task"] == filehash(Path("task.json")),
            "not staged",
        )
        log("Checking full host backup against original eMMC")
        need(filehash(DEV) == task["backup"]["mmcblk0"], "backup mismatch")
        guard()
        save("started", {"task": filehash(Path("task.json"))})
        os.sync()
        log("BEGIN R72")
        apply(DEV, report, rows, guard)
        os.sync()
        save(
            "success.json",
            {
                "task": filehash(Path("task.json")),
                "writes": report["writes"],
                "unit": origin["unit"],
            },
        )
        os.sync()
        log("PASS FINAL R72")


if __name__ == "__main__":
    os.umask(0o077)
    main(sys.argv[1])
