"""R72 layout and writer shared by the offline rehearsal and the CE worker."""

import gzip
import hashlib
import io
import json
import mmap
import os
import re
import stat
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CFG = json.loads((ROOT / "manifest.json").read_text())
BOOT = json.loads((ROOT / "boot.json").read_text())
M = 1 << 20
SIZE = 7456 * M
STEP = 4 * M
FS = ("cache", "metadata", "data")
PRESERVE = ("misc", "dtbo", "cri_data", "param", "rsv", "vbmeta", "tee")
DEV = Path("/dev/mmcblk0")


def need(ok, reason):
    if not ok:
        raise RuntimeError("STOP: " + reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def filehash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(f, offset, length):
    f.seek(offset)
    b = f.read(length)
    need(len(b) == length, "short read")
    return b


def digest(f, o, z):
    h = hashlib.sha256()
    for i in range(0, z, STEP):
        h.update(read(f, o + i, min(STEP, z - i)))
    return h.hexdigest()


def direct(path, o, z):
    # Always verify the actual block device with aligned uncached reads.
    a = o // 4096 * 4096
    end = o + z
    h = hashlib.sha256()
    fd = os.open(path, os.O_RDONLY | os.O_DIRECT)
    try:
        with mmap.mmap(-1, STEP) as buf:
            for pos in range(a, end, STEP):
                n = min(STEP, (end - pos + 4095) // 4096 * 4096)
                count = os.preadv(fd, [memoryview(buf)[:n]], pos)
                need(count == n, "direct read")
                h.update(memoryview(buf)[max(0, o - pos) : min(n, end - pos)])
        return h.hexdigest()
    finally:
        os.close(fd)


def identify(mpt):
    for name, info in CFG["inputs"].items():
        if sha(mpt) == info["mpt"]:
            return name
    raise RuntimeError("STOP: unknown MPT or already upgraded")


def macok(mac):
    return (
        re.fullmatch("[a-f0-9]{2}(:[a-f0-9]{2}){5}", mac)
        and not int(mac[:2], 16) & 1
        and mac not in ("00:00:00:00:00:00", "00:15:18:01:81:31", "02:00:00:00:00:00")
    )


def validate_id(unit):
    need(
        re.fullmatch("GZ[0-9]{14}", unit["sn"])
        and re.fullmatch("[0-9a-f]{32}", unit["cid"])
        and int(unit["cid"], 16)
        and macok(unit["mac"])
        and macok(unit["wifi"])
        and unit["mac"] != unit["wifi"],
        "identity",
    )


def parse(raw):
    need(
        len(raw) == 65536 and zlib.crc32(raw[4:]) == int.from_bytes(raw[:4], "little"),
        "env CRC",
    )
    body, sep, _ = raw[4:].partition(b"\0\0")
    need(sep, "env terminator")
    items = body.split(b"\0")
    d = dict(x.split(b"=", 1) for x in items)
    need(len(d) == len(items) and b"" not in d, "env duplicate")
    return d


def environment(raw, unit, usb_only=False):
    validate_id(unit)
    d = parse(raw)
    for k, v in BOOT["required"].items():
        need(d.get(k.encode()) == v.encode(), "unknown boot logic " + k)
    sn = unit["sn"].encode()
    mac = unit["mac"].encode()
    for k in (b"serial", b"usid"):
        need(d.get(k, sn) == sn, "env serial")
    need(
        d.get(b"mac", mac).lower() == mac
        and d.get(b"ethaddr", b"").lower() in (mac, b"00:15:18:01:81:31"),
        "env MAC",
    )
    usb = BOOT["usb"]
    cmd = usb["bootcmd"]
    stock = "ddr_auto_fast_boot_check 6 0 0 50;run storeboot"
    old = cmd.replace(
        "run bootfromusb; run bootfromsd;", "run bootfromsd; run bootfromusb;"
    )
    need(d[b"bootcmd"].decode() in (stock, cmd, old), "unknown bootcmd")
    for k, v in usb.items():
        if k != "bootcmd":
            need(d.get(k.encode(), v.encode()) == v.encode(), "unknown USB flow " + k)
        d[k.encode()] = v.encode()
    if not usb_only:
        for k, v in BOOT["android"].items():
            d[k.encode()] = v.encode()
        d.update({b"usid": sn, b"serial": sn, b"ethaddr": mac, b"mac": mac.upper()})
    data = b"\0".join(k + b"=" + v for k, v in d.items()) + b"\0\0"
    need(len(data) <= 65532, "env overflow")
    data = data.ljust(65532, b"\0")
    out = struct.pack("<I", zlib.crc32(data)) + data
    need(parse(out) == d, "env verify")
    return out


def span(layout, name):
    o, z, _ = layout[name]
    return o * M, z * M


def inspect(f, unit):
    validate_id(unit)
    profile = identify(read(f, 36 * M, 4096))
    p = CFG["inputs"][profile]
    src = p["layout"]
    for k, want in [
        ("boot", p["boot"]),
        ("dtbo", CFG["dtbo"]),
        ("vbmeta", p["vbmeta"]),
    ]:
        need(digest(f, *span(src, k)) == want, "source " + k)
    prefix = digest(f, 0, 36 * M)
    need(prefix in CFG["prefix"], "boot area")
    need(not any(read(f, span(src, "misc")[0], 2048)), "BCB pending")
    need(
        profile == "schemeC"
        and src["env"][:2] == [132, 8]
        and src["data"][:2] == [1366, 6090],
        "optimized PI.4371 only",
    )
    keys = read(f, 36 * M + 16384, 262144)
    need(len(set(keys)) > 2, "empty key region")
    env = read(f, span(src, "env")[0], 65536)
    environment(env, unit)
    return {
        "profile": profile,
        "prefix": prefix,
        "keys": sha(keys),
        "env": sha(env),
        "reserved": digest(f, 36 * M, 64 * M),
    }


def payloads(folder):
    for k, (z, h) in CFG["files"].items():
        p = folder / k
        need(
            p.is_file()
            and not p.is_symlink()
            and p.stat().st_size == z
            and filehash(p) == h,
            "payload " + k,
        )
    slot = (folder / "slot").read_bytes()
    need(
        slot[:4] == bytes.fromhex("d00dfeed")
        and sum(struct.unpack("<65535I", slot[:-4])) & 0xFFFFFFFF
        == int.from_bytes(slot[-4:], "little"),
        "slot checksum",
    )
    with (folder / "boot").open("rb") as f:
        need(
            read(f, 0, 8) == b"ANDROID!" and read(f, 15781888, 4) == slot[:4],
            "boot DTB",
        )
    with (folder / "recovery").open("rb") as f:
        need(f.read(8) == b"ANDROID!", "recovery header")


def stream(source):
    if isinstance(source, bytes):
        return io.BytesIO(source)
    return gzip.open(source, "rb") if source.suffix == ".gz" else source.open("rb")


def measure(source, z):
    with stream(source) as s:
        h = hashlib.sha256()
        for i in range(0, z, STEP):
            n = min(z - i, STEP)
            b = s.read(n)
            need(len(b) == n, "payload length")
            h.update(b)
        need(not s.read(1), "extra payload")
        return h.hexdigest()


def gaps(rows):
    keep = []
    pos = 0
    for o, z in sorted((r[0], r[1]) for r in rows.values()):
        need(
            o >= pos and z > 0 and (o | z) % 512 == 0 and o + z <= SIZE,
            "overlap/geometry",
        )
        if pos < o:
            keep.append((pos, o - pos))
        pos = o + z
    need(pos == SIZE, "disk end")
    return keep


def plan(f, unit, folder, fs):
    """No relocation. The first 15 partitions must match the target exactly."""
    before = inspect(f, unit)
    src = CFG["inputs"][before["profile"]]["layout"]
    dst = CFG["target"]
    payloads(folder)
    rows = {}

    def add(k, o, z, source):
        rows[k] = (o, z, measure(source, z), source)

    for k in list(dst)[:15]:
        need(src[k] == dst[k], "unexpected relocation " + k)
    for k in ("super", "data", "cache", "metadata", "logo", "recovery", "boot"):
        o, z = span(dst, k)
        if k in FS:
            srcfile = folder / (k + ".gz")
            need(srcfile.is_file() and not srcfile.is_symlink(), "missing FS")
            with gzip.open(srcfile, "rb") as g:
                sb = g.read(2048)[1024:]
            need(
                sb[56:58] == b"\x53\xef"
                and sb[120:136].strip(b"\0") == k.encode()
                and int.from_bytes(sb[4:8], "little") * 4096 == z
                and int.from_bytes(sb[24:28], "little") == 2,
                "ext4 " + k,
            )
        else:
            srcfile = folder / ("super.raw" if k == "super" else k)
        add(k, o, z, srcfile)
        if k in FS:
            need(rows[k][2] == fs[k], "FS " + k)
    if before["prefix"] != CFG["prefix"][1]:
        prefix = bytearray(read(f, 0, 36 * M))
        for sector in (865, 964):
            k = "ir" + str(sector)
            o = sector * 512
            prefix[o : o + 512] = (folder / k).read_bytes()
            add(k, o, 512, folder / k)
        need(sha(prefix) == CFG["prefix"][1], "IR patch mismatch")
    env = environment(read(f, 132 * M, 65536), unit)
    add("env", 132 * M, 65536, env)
    add("slot2", 40 * M + 262144, 262144, folder / "slot")
    add("slot", 40 * M, 262144, folder / "slot")
    add("mpt", 36 * M, 4096, folder / "mpt")
    keep = [[o, z, digest(f, o, z)] for o, z in gaps(rows)]
    summary = {
        "before": before,
        "keep": keep,
        "writes": [[k, *r[:3]] for k, r in rows.items()],
        "same": {k: digest(f, span(src, k)[0], span(dst, k)[1]) for k in PRESERVE},
    }
    return summary, rows


def log(*args):
    print(*args, flush=True)


def apply(path, report, rows, guard, simulation=False):
    need(report["writes"] == [[k, *r[:3]] for k, r in rows.items()], "write list")
    if simulation:
        need(
            stat.S_ISREG(path.lstat().st_mode) and path.stat().st_size == SIZE,
            "simulate only regular files",
        )
    else:
        need(path == DEV and stat.S_ISBLK(path.stat().st_mode), "device")
    guard()
    with path.open("rb", buffering=0) as f:

        def check(o, z, h, k):
            value = digest(f, o, z) if simulation else direct(path, o, z)
            need(value == h, "readback " + k)

        def preserve():
            for o, z, h in report["keep"]:
                check(o, z, h, "gap " + str(o))
            check(36 * M + 16384, 262144, report["before"]["keys"], "UnifyKey")

        preserve()
        fd = os.open(path, os.O_WRONLY | os.O_EXCL)
        try:
            for k, (o, z, h, source) in rows.items():
                if k in ("env", "slot2", "mpt"):
                    guard()
                    preserve()
                with stream(source) as s:
                    for i in range(0, z, STEP):
                        n = min(z - i, STEP)
                        b = s.read(n)
                        need(len(b) == n and os.pwrite(fd, b, o + i) == n, "write " + k)
                        if (i + n) % (128 * M) == 0:
                            os.fsync(fd)
                        if (i + n) % (1024 * M) == 0:
                            log(k, (i + n) // M, "MiB")
                    need(not s.read(1), "payload size")
                os.fsync(fd)
                check(o, z, h, k)
                log("PASS readback", k)
        finally:
            os.close(fd)
        guard()
        preserve()
        check(0, 36 * M, CFG["prefix"][1], "prefix")
        for k, h in report["same"].items():
            check(*span(CFG["target"], k), h, k)
        for k, (o, z, h, _) in rows.items():
            check(o, z, h, k)
