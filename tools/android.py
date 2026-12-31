"""Read-only ADB inventory, optional opt-in USB entry, Android postflight."""

import argparse
import json
import os
import re
import subprocess as sp
from pathlib import Path

from engine import CFG, environment, identify, need, sha, validate_id


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["inventory", "enable-usb", "verify"])
    p.add_argument("device", help="exact value from adb devices")
    p.add_argument("job", type=Path)
    p.add_argument("--tail", required=True)
    p.add_argument("--confirm")
    a = p.parse_args()
    need(re.fullmatch("[0-9]{4}", a.tail), "last 4 digits")
    adb = ["adb", "-s", a.device]

    def q(command):
        return sp.check_output(adb + ["shell", command], text=True, timeout=90).strip()

    def raw(command):
        return sp.check_output(adb + ["exec-out", command], timeout=90)

    def prop(k):
        return q("getprop " + k)

    unit = {
        "sn": prop("ro.serialno"),
        "cid": q("cat /sys/class/block/mmcblk0/device/cid"),
        "mac": q("cat /sys/class/net/eth0/address").lower(),
        "wifi": q("cat /sys/class/net/wlan0/address").lower(),
    }
    validate_id(unit)
    need(unit["sn"].endswith(a.tail), "SN tail")
    job = a.job.resolve()
    info = job / "android9.json"
    if a.action == "verify":
        ref = json.loads(info.read_text())
        need(
            (job / "receipt.json").exists()
            and json.loads((job / "receipt.json").read_text())["unit"] == ref,
            "CE receipt",
        )
        for k in ["sn", "cid", "mac"]:
            need(unit[k] == ref[k], k)
        need(
            prop("sys.boot_completed") == "1"
            and prop("ro.build.version.release") == "17"
            and prop("ro.lineage.version") == CFG["android_build"],
            "Android 17 boot",
        )
        need(
            prop("init.svc.jeff_first_setup") == "stopped"
            and q("settings get global device_provisioned") == "1"
            and q("settings get secure user_setup_complete") == "1",
            "setup",
        )
        need(
            q("cmd role get-role-holders --user 0 android.app.role.HOME")
            == "app.orchard.tv",
            "HOME",
        )
        for n, (o, z, _) in CFG["target"].items():
            need(
                q(
                    "cat /sys/class/block/"
                    + n
                    + "/start /sys/class/block/"
                    + n
                    + "/size"
                ).split()
                == [str(o * 2048), str(z * 2048)],
                "layout " + n,
            )
        for pkg, path in [
            ("app.orchard.tv", "/system_ext/app/Aerial/Aerial.apk"),
            ("com.android.vending", "/product/priv-app/Tubesky/Tubesky.apk"),
        ]:
            need(
                path in q("pm path " + pkg),
                "system app location or later update " + pkg,
            )
        print(
            "PASS Android 17, identity SN/CID/Ethernet, 17 partitions, setup, Aerial, Play"
        )
        if unit["wifi"] != ref["wifi"]:
            entries = q(
                "logcat -b all -d -s WifiClientModeImpl:I | grep -i 'Primary factory MAC address retrieved' |tail -4"
            )
            need(
                "primary factory mac address retrieved: " + ref["wifi"]
                in entries.lower(),
                "factory Wi-Fi needs manual check (randomized MAC possible)",
            )
        print("PASS factory Wi-Fi MAC")
        return
    need(
        prop("ro.product.device") == "SN6BEBGJ"
        and prop("ro.build.display.id") == "PI.4371 release-keys"
        and prop("ro.build.version.release") == "9",
        "optimized PI.4371",
    )
    need(q("id -u") == "0", "ADB root shell required")
    need(
        "sdio:c07v024CdB822" in q("cat /sys/bus/sdio/devices/*/modalias").split(),
        "RTL8822BS",
    )
    need(
        q(
            "cat /sys/class/block/mmcblk0/size /sys/class/block/env/start /sys/class/block/env/size"
        ).split()
        == ["15269888", "270336", "16384"],
        "geometry",
    )
    mpt = raw("dd if=/dev/block/reserved bs=4096 count=1 2>/dev/null")
    profile = identify(mpt)
    for k in ("boot", "vbmeta", "dtbo"):
        need(
            q("sha256sum /dev/block/" + k).split()[0]
            == (CFG["dtbo"] if k == "dtbo" else CFG["inputs"][profile][k]),
            k,
        )
    need(
        sha(raw("dd if=/dev/block/mmcblk0 bs=1048576 count=36 2>/dev/null"))
        in CFG["prefix"],
        "prefix",
    )
    get = "dd if=/dev/block/env bs=65536 count=1 2>/dev/null"
    old = raw(get)
    new = environment(old, unit, usb_only=True)
    if a.action == "inventory":
        job.mkdir(mode=0o700)
        info.write_text(json.dumps(unit))
        (job / "env.original").write_bytes(old)
        print(
            "PASS Android 9 Scheme C ***" + a.tail,
            "USB already configured"
            if b"run bootfromusb;" in old
            else "USB entry required",
        )
        return
    need(
        json.loads(info.read_text()) == unit
        and (job / "env.original").read_bytes() == old,
        "not inventoried",
    )
    need(
        a.confirm == "USB-" + a.tail and b"run bootfromusb;" not in old,
        "confirm USB entry only when missing",
    )
    need(
        q("sm list-volumes public") == "public:8,1 mounted 2911-2558",
        "single known CE volume",
    )
    for k, h in CFG["ce"].items():
        need(q("sha256sum /storage/2911-2558/" + k).split()[0] == h, "USB " + k)
    local = job / "usb.env"
    with local.open("xb") as f:
        f.write(new)
    tmp = q("mktemp /data/local/tmp/jeff72.XXXXXXXX")
    need(re.fullmatch("/data/local/tmp/jeff72[.][a-zA-Z0-9]{8}", tmp), "tmp")
    sp.run(adb + ["push", str(local), tmp], check=True)
    need(
        q("chmod 600 " + tmp + " && sha256sum " + tmp).split()[0] == sha(new),
        "staged env",
    )
    q("sync; sm unmount public:8,1; sync")
    need(q("sm list-volumes public") == "public:8,1 unmounted 2911-2558", "unmount")
    command = f"""set -e
test "$(getprop ro.serialno)" = {unit["sn"]}
test "$(cat /sys/class/block/mmcblk0/device/cid)" = {unit["cid"]}
test "$(cat /sys/class/block/env/start)" = 270336
test "$(stat -c%s {tmp})" = 65536
test "$(sha256sum {tmp}|cut -d' ' -f1)" = {sha(new)}
test "$({get}|sha256sum|cut -d' ' -f1)" = {sha(old)}
/vendor/xbin/busybox dd if={tmp} of=/dev/block/env bs=65536 count=1 conv=notrunc
sync
test "$({get}|sha256sum|cut -d' ' -f1)" = {sha(new)}
rm {tmp}"""
    q(command)
    need(raw(get) == new, "USB env readback")
    print("PASS 64 KiB USB env. No reboot requested.")


if __name__ == "__main__":
    os.umask(0o077)
    main()
