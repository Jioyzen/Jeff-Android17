import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import engine as e

UNIT = {
    "sn": "GZ" + "0" * 14,
    "cid": "12" * 16,
    "mac": "02:11:22:33:44:55",
    "wifi": "02:11:22:33:44:56",
}


def sample(**extra):
    d = {
        **e.BOOT["required"],
        "bootcmd": "ddr_auto_fast_boot_check 6 0 0 50;run storeboot",
        "ethaddr": "00:15:18:01:81:31",
        "unrelated": "keep",
        **extra,
    }
    b = b"\0".join((k + "=" + v).encode() for k, v in d.items()).ljust(65532, b"\0")
    return zlib.crc32(b).to_bytes(4, "little") + b


class Guard(unittest.TestCase):
    def test_layout(self):
        self.assertEqual(set(e.CFG["inputs"]), {"schemeC"})
        a = e.CFG["inputs"]["schemeC"]["layout"]
        b = e.CFG["target"]
        self.assertEqual((len(a), len(b)), (21, 17))
        self.assertEqual(a["data"][:2], [1366, 6090])
        self.assertEqual(b["data"][:2], [1312, 6144])
        self.assertEqual(b["super"][:2], [382, 922])
        for k in list(b)[:15]:
            self.assertEqual(a[k], b[k])

    def test_bad_mpt(self):
        with self.assertRaises(RuntimeError):
            e.identify(bytes(4096))

    def test_bad_crc(self):
        with self.assertRaises(RuntimeError):
            e.environment(sample()[:-1] + b"1", UNIT)

    def test_foreign_boot_script(self):
        with self.assertRaises(RuntimeError):
            e.environment(sample(bootcmd="different"), UNIT)

    def test_wrong_identity(self):
        for k, v in [
            ("serial", "foreign"),
            ("usid", "wrong"),
            ("ethaddr", UNIT["wifi"]),
            ("mac", UNIT["wifi"]),
        ]:
            with self.assertRaises(RuntimeError):
                e.environment(sample(**{k: v}), UNIT)

    def test_env_roundtrip(self):
        before = sample()
        usb = e.environment(before, UNIT, True)
        self.assertEqual(e.parse(usb)[b"storeboot"], e.parse(before)[b"storeboot"])
        self.assertNotIn(b"serial", e.parse(usb))
        dst = e.parse(e.environment(usb, UNIT))
        self.assertEqual(dst[b"unrelated"], b"keep")
        self.assertEqual(dst[b"ethaddr"], UNIT["mac"].encode())
        self.assertEqual(dst[b"bootcmd"].count(b"run bootfromusb;"), 1)
        self.assertEqual(dst[b"serial"], UNIT["sn"].encode())
        self.assertIn(b"boot-recovery", dst[b"jroute"])
        self.assertIn(b"52000 c000", dst[b"recovery_from_flash"])
        self.assertIn(b"86000 8000", dst[b"jload"])

    def test_overlap(self):
        with self.assertRaises(RuntimeError):
            e.gaps({"a": [0, e.SIZE], "b": [512, 1024]})

    def test_simulation_rejects_non_regular(self):
        with self.assertRaises(RuntimeError):
            e.apply(
                Path("/dev/null"), {"writes": []}, {}, lambda: None, simulation=True
            )

    def test_invalid_image(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "boot").write_bytes(b"short")
            with self.assertRaises(RuntimeError):
                e.payloads(Path(d))

    def test_no_identity_or_user_partition(self):
        self.assertEqual(
            set(e.CFG["files"]),
            {
                "boot",
                "recovery",
                "logo",
                "mpt",
                "slot",
                "super.raw",
                "ir865",
                "ir964",
            },
        )


if __name__ == "__main__":
    unittest.main()
