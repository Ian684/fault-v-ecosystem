import copy
import json
from pathlib import Path
import tempfile
import unittest

from fv import CONTRACTS, TARGETS, load_profile, validate_profile


class ContractTest(unittest.TestCase):
    def test_real_profiles(self):
        for target in TARGETS:
            with self.subTest(target=target):
                profile, _ = load_profile(target)
                self.assertEqual(sum(r["size"] for r in profile["memory_map"]
                                     if r["access"] != "mmio"), 36 * 1024)

    def test_tampered_hash(self):
        target = "fv1-asic-core"
        with tempfile.TemporaryDirectory() as working:
            directory = Path(working)
            for name in ("target.lock.json", f"{target}.json"):
                (directory / name).write_bytes((CONTRACTS / name).read_bytes())
            profile_file = directory / f"{target}.json"
            profile_file.write_bytes(profile_file.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "ABI_MISMATCH"):
                load_profile(target, directory)

    def test_unknown_target(self):
        with self.assertRaisesRegex(ValueError, "UNSUPPORTED_TARGET"):
            load_profile("fv2-unpublished")

    def test_bad_semantics(self):
        profile, _ = load_profile("fv1-asic-core")
        for kind in ("overlap", "overflow", "capability", "duplicate", "boot", "mmio"):
            candidate = copy.deepcopy(profile)
            if kind == "overlap":
                candidate["memory_map"][1]["base"] = 0
            elif kind == "overflow":
                candidate["memory_map"][1]["base"] = 0xfffffff0
            elif kind == "capability":
                candidate["capabilities"]["invented"] = False
            elif kind == "duplicate":
                candidate["isa"]["custom"][1] = candidate["isa"]["custom"][0]
            elif kind == "boot":
                candidate["boot_protocol"]["max_words"] = 8192
            else:
                candidate["mmio"]["dma_base"] = 0x20000400
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                validate_profile(candidate)
