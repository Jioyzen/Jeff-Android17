"""Run on Linux. Pin the CE host key before use. Never connect by IP alone."""

import argparse
import ipaddress
import json
import os
import re
import secrets
import shutil
import subprocess as sp
from pathlib import Path

from engine import (
    CFG,
    FS,
    ROOT,
    SIZE,
    M,
    filehash,
    inspect,
    log,
    need,
    plan,
    validate_id,
)
from prepare import empty

CODE = ("engine.py", "device.py", "manifest.json", "boot.json")
DISKS = {"mmcblk0boot0": 4 * M, "mmcblk0boot1": 4 * M, "mmcblk0": SIZE}


def load(path):
    return json.loads(path.read_text())


def save(path, data):
    with path.open("x") as f:
        json.dump(data, f, indent=2)
        f.flush()
        os.fsync(f.fileno())


def main():
    p = argparse.ArgumentParser()
    p.add_argument(
        "action", choices=["probe", "backup", "stage", "install", "status", "poweroff"]
    )
    p.add_argument("ip", type=ipaddress.IPv4Address)
    p.add_argument("job", type=Path)
    p.add_argument("--payload", type=Path)
    p.add_argument("--confirm")
    a = p.parse_args()
    job = a.job.resolve(strict=True)
    unit = load(job / "android9.json")
    validate_id(unit)
    need(job.stat().st_mode & 0o077 == 0, "private job directory")
    kh = job / "known_hosts"
    need(
        kh.is_file() and kh.stat().st_size and not re.search(r"[\s%]", str(job)),
        "pin SSH host key first / no spaces",
    )
    ssh = (["sshpass", "-e"] if os.environ.get("SSHPASS") else []) + [
        "ssh",
        "-T",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "UserKnownHostsFile=" + str(kh),
        "-o",
        "GlobalKnownHostsFile=/dev/null",
        "-o",
        "ServerAliveInterval=20",
        "-o",
        "ConnectTimeout=12",
        "root@" + str(a.ip),
    ]
    if a.action == "probe":
        save(job / "session.json", {"token": secrets.token_hex(8)})
    token = load(job / "session.json")["token"]
    need(re.fullmatch("[0-9a-f]{16}", token), "session")
    directory = "/storage/.jeff72-" + token
    start = f'set -e; umask 077; cd {directory}; test "$(pwd -P)" = {directory}; '

    def run(cmd, **kwargs):
        kwargs.setdefault("stdin", sp.DEVNULL)
        return sp.check_output(ssh + [start + cmd], **kwargs).decode().strip()

    def send(path):
        name = path.name
        need(
            re.fullmatch("[a-zA-Z0-9_.-]+", name)
            and path.is_file()
            and not path.is_symlink(),
            "upload",
        )
        h = filehash(path)
        log("Stage", name)
        with path.open("rb") as src:
            run(
                f'test ! -e launch; test ! -e {name}; cat > {name}.part; test "$(sha256sum {name}.part | cut -d" " -f1)" = {h}; mv {name}.part {name}',
                stdin=src,
            )

    worker = "python3 -B device.py "
    if a.action == "probe":
        # Validate the externally booted filesystem before creating even the staging directory.
        test = """import os,pathlib,sys
P=pathlib.Path
def check(b):
 if not b: sys.exit('Not the expected CE USB host')
check('CoreELEC' in P('/etc/os-release').read_text())
check(P('/sys/class/block/mmcblk0/device/cid').read_text().strip()=='{}')
check('androidboot.serialno={}' in P('/proc/cmdline').read_text().split())
s=os.stat('/storage').st_dev
check('/usb' in str(P('/sys/dev/block/%d:%d'%(os.major(s),os.minor(s))).resolve()))
check(os.statvfs('/storage').f_bavail*os.statvfs('/storage').f_frsize>2**31)
""".format(unit["cid"], unit["sn"])
        sp.run(
            ssh + ["umask 077; python3 - && mkdir " + directory],
            input=test.encode(),
            check=True,
        )
        for k in CODE:
            send(ROOT / k)
        origin = json.loads(run(worker + "probe"))
        need(origin["unit"] == unit, "Android/CE identity mismatch")
        save(job / "origin.json", origin)
        log("PASS Scheme C, external CE, identity ***" + unit["sn"][-4:], "job", token)
        return
    origin = load(job / "origin.json")
    need(
        origin["unit"] == unit and json.loads(run("cat origin.json")) == origin,
        "session mismatch",
    )

    def remote_tools():
        for k in CODE:
            need(run("sha256sum " + k).split()[0] == filehash(ROOT / k), "tool " + k)

    remote_tools()
    if a.action == "backup":
        need(
            not (job / "backup.json").exists()
            and shutil.disk_usage(job).free > 17 * 1024 * M,
            "need 17 GiB free and a fresh job",
        )
        hashes = {}
        for name, z in DISKS.items():
            path = job / (name + ".img")
            log("Backup", name, z // M, "MiB")
            with path.open("xb") as f:
                sp.run(
                    ssh + [start + worker + name],
                    stdout=f,
                    stdin=sp.DEVNULL,
                    check=True,
                )
                os.fsync(f.fileno())
            need(path.stat().st_size == z, "backup size")
            hashes[name] = filehash(path)
            if name != "mmcblk0":
                need(hashes[name] == CFG["boot_hw"], "hardware boot backup")
        with (job / "mmcblk0.img").open("rb") as f:
            need(inspect(f, unit) == origin["before"], "identity in backup")
        save(job / "backup.json", hashes)
        log("PASS local backup. Full source comparison runs before writing.")
        return

    def backup():
        b = load(job / "backup.json")
        need(set(b) == set(DISKS), "incomplete backup")
        for k, z in DISKS.items():
            path = job / (k + ".img")
            need(
                path.is_file()
                and not path.is_symlink()
                and path.stat().st_size == z
                and filehash(path) == b[k],
                "backup " + k,
            )
        return b

    if a.action == "stage":
        b = backup()
        folder = job / "stage"
        need(a.payload and not folder.exists(), "fresh stage + --payload")
        folder.mkdir(mode=0o700)
        for k in CFG["files"]:
            shutil.copyfile(a.payload / k, folder / k)
        fs = empty(folder)
        with (job / "mmcblk0.img").open("rb") as f:
            report, _ = plan(f, unit, folder, fs)
        need(report["before"] == origin["before"], "wrong backup")
        files = {
            k: filehash(folder / k) for k in [*CFG["files"], *(n + ".gz" for n in FS)]
        }
        save(
            job / "task.json",
            {"origin": origin, "backup": b, "fs": fs, "files": files, "report": report},
        )
        for k in files:
            send(folder / k)
        send(job / "task.json")
        log(run(worker + "check"))
        need(
            json.loads(run("cat checked.json"))["task"] == filehash(job / "task.json"),
            "check receipt",
        )
        log(
            "READY, still no eMMC write. SN ***" + unit["sn"][-4:],
            "CID ..." + unit["cid"][-6:],
        )
        for k, o, z, _ in report["writes"]:
            log(k, "offset", o, "bytes", z)
        return
    task = load(job / "task.json")
    h = filehash(job / "task.json")
    need(
        task["origin"] == origin and json.loads(run("cat checked.json")) == {"task": h},
        "check receipt",
    )
    if a.action == "install":
        need(
            a.confirm == "ERASE-" + unit["sn"][-4:] + "-" + unit["cid"][-6:],
            "explicit erasure confirmation",
        )
        need((job / "rehearsal.sha256").read_text().strip() == h, "rehearsal required")
        need(backup() == task["backup"], "recheck backup")
        need(not (job / "launched.json").exists(), "already launched")
        need(run("sha256sum task.json").split()[0] == h, "task digest")
        save(job / "launched.json", {"task": h})
        run(f"""test ! -e started; mkdir launch
systemd-run --unit=jeff72-{token} --working-directory={directory} /bin/sh -c 'umask 077; exec python3 -B device.py install >run.log 2>&1'""")
        log("Submitted. Monitor status. Do not reboot or repeat.")
        return
    need(load(job / "launched.json") == {"task": h}, "local launch record")
    state = run(
        f"systemctl show jeff72-{token} -p ActiveState -p Result 2>/dev/null || true; tail -n 24 run.log || true; if test -s success.json; then echo RECEIPT; fi"
    )
    log(state)
    if not state.endswith("RECEIPT"):
        need(a.action == "status", "no receipt")
        raise SystemExit(2)
    result = json.loads(run(worker + "receipt"))
    need(
        result == {"task": h, "writes": task["report"]["writes"], "unit": unit},
        "receipt mismatch",
    )
    if not (job / "receipt.json").exists():
        save(job / "receipt.json", result)
    need(load(job / "receipt.json") == result, "local receipt")
    log("PASS CE offline verification, receipt saved")
    if a.action == "poweroff":
        need("PASS FINAL R72" in state, "not finished")
        run(worker + "cleanup")
        run(
            f"sync; systemd-run --unit=off72-{token} --on-active=4s /usr/bin/systemctl poweroff"
        )
        log("Shutdown requested. Wait for physical power-off.")


if __name__ == "__main__":
    os.umask(0o077)
    main()
