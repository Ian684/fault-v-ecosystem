import copy
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from run_sdk_smoke import ROOT, module_at
import fv
from fv import load_profile, sha

ELF = ROOT/"evidence/k1-soc-20261203T101653Z-44a77565/firmware.elf"


class WslNameTests(unittest.TestCase):
    """On Windows the builds use the distribution that FAULT_V_WSL names, and say so when it does not answer."""

    def test_sdk_builds(self):
        for name, arguments in (("build_soc", [load_profile("fv1-asic-core")[0]]), ("build_smoke", [])):
            module, calls = module_at(f"wsl_{name}", ROOT/f"packages/fault-sdk/{name}.py"), []

            def execute(argv, *_):
                calls.append(argv)
                if len(calls) == 2:
                    raise InterruptedError
                return "/work\n"
            with self.subTest(name), tempfile.TemporaryDirectory() as temp, self.assertRaises(InterruptedError), \
                    patch.dict(os.environ, FAULT_V_WSL="Other"), patch.object(module.sys, "platform", "win32"):
                module.build(ROOT, Path(temp), execute, "rv", *arguments)
            self.assertEqual([call[:3] for call in calls], [["wsl", "-d", "Other"]] * 2)
            self.assertEqual(calls[1][3:], ["--cd", "/work", "--", "rv-gcc", "--version"])

    def test_command_line(self):
        def probe(argv, _):
            return {"exit": int(argv[2] == "Absent"), "stdout": "/x\n", "stderr": ""}
        with patch.object(fv.sys, "platform", "win32"), patch.object(fv, "probe", probe):
            with patch.object(fv, "WSL", "Other"):
                self.assertEqual(fv.linux_tools(ROOT, ROOT), (["wsl", "-d", "Other", "--cd", "/x", "--"], ["/x"]))
            with patch.object(fv, "WSL", "Absent"), self.assertRaisesRegex(ValueError, "Absent.*FAULT_V_WSL"):
                fv.linux_tools(ROOT)
        with patch.object(fv.sys, "platform", "linux"):
            self.assertEqual(fv.linux_tools(ROOT, ROOT), ([], [str(ROOT)]))


class FirmwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pkg = module_at("firmware_format", ROOT/"packages/fault-sdk/firmware.py")
        cls.asic, cls.lock = load_profile("fv1-asic-core")
        cls.raw = ELF.read_bytes()
        cls.payload = cls.pkg.pack(cls.raw, cls.asic, cls.lock)

    def test_real_package_byte_identity(self):
        self.assertEqual(self.payload, self.pkg.pack(self.raw, self.asic, self.lock))
        info, rom = self.pkg.inspect(self.payload, self.asic, self.lock)
        self.assertEqual(sha(rom), "c129e7cd4371addf4c1113e1bb2e4c0e6b0b4c0e485bf11f1a8ca1532ef2fc48")
        self.assertEqual({item["name"]: item["size"] for item in info["segments"]},
                         {".data": 16, ".bss": 4, ".text": 564})

    def test_contract_mismatch(self):
        fpga, lock = load_profile("fv1-fpga-demo")
        with self.assertRaisesRegex(ValueError, "UNSUPPORTED_TARGET"):
            self.pkg.inspect(self.payload, fpga, lock)

    def test_initialized_constant_section_in_dmem(self):
        raw = bytearray(self.raw)
        offset = struct.unpack_from("<I", raw, 32)[0]
        count, names_index = struct.unpack_from("<HH", raw, 48)
        header = struct.Struct("<10I")
        names = header.unpack_from(raw, offset + names_index * header.size)
        data_start = raw[names[4]:names[4] + names[5]].index(b".data\0")
        for index in range(count):
            start = offset + index * header.size
            if header.unpack_from(raw, start)[0] == data_start:
                struct.pack_into("<I", raw, start + 8, 2)
                payload = self.pkg.pack(bytes(raw), self.asic, self.lock)
                self.assertEqual(json.loads(payload)["segments"], json.loads(self.payload)["segments"])
                return
        self.fail("the test ELF has no .data section")

    def test_word_clearable_bss_accepts_stronger_object_alignment(self):
        raw = bytearray(self.raw)
        shoff = struct.unpack_from("<I", raw, 32)[0]
        count, names_index = struct.unpack_from("<HH", raw, 48)
        header = struct.Struct("<10I")
        names = header.unpack_from(raw, shoff + names_index * header.size)
        wanted = raw[names[4]:names[4] + names[5]].index(b".bss\0")
        bss = next(shoff + i * header.size for i in range(count)
                   if header.unpack_from(raw, shoff + i * header.size)[0] == wanted)
        struct.pack_into("<I", raw, bss + 32, 16)
        self.assertEqual(json.loads(self.pkg.pack(bytes(raw), self.asic, self.lock))["segments"],
                         json.loads(self.payload)["segments"])
        struct.pack_into("<I", raw, bss + 32, 3)
        with self.assertRaisesRegex(ValueError, "unsupported allocated ELF section"):
            self.pkg.pack(bytes(raw), self.asic, self.lock)

    def test_corrupt_elf_table_fields_reject(self):
        text_load = 52 + 32
        alterations = [
            ("magic", 0, 4, 0), ("elf64", 4, 1, 2), ("big-endian", 5, 1, 2),
            ("relocatable", 16, 2, 1), ("other-machine", 18, 2, 3),
            ("entry", 24, 4, 4), ("program-offset", 28, 4, 0xfffffffc),
            ("section-offset", 32, 4, 0xfffffffc), ("compressed", 36, 4, 1),
            ("hard-float", 36, 4, 4), ("header-size", 40, 2, 0),
            ("program-width", 42, 2, 31), ("program-count", 44, 2, 257),
            ("section-width", 46, 2, 41), ("section-count", 48, 2, 0),
            ("bad-shstr", 50, 2, 100), ("dynamic", text_load, 4, 2),
            ("segment-offset", text_load+4, 4, 0xfffff000),
            ("segment-vaddr", text_load+8, 4, 0x10000000),
            ("segment-mem-short", text_load+20, 4, 4),
            ("writable-code", text_load+24, 4, 7), ("segment-align", text_load+28, 4, 3),
            ("segment-over-budget", text_load+20, 4, 32768),
        ]
        for name, offset, width, value in alterations:
            with self.subTest(name=name):
                corrupted = bytearray(self.raw)
                corrupted[offset:offset+width] = value.to_bytes(width, "little")
                with self.assertRaises(ValueError):
                    self.pkg.pack(bytes(corrupted), self.asic, self.lock)

    def test_malformed_package_reject(self):
        original = json.loads(self.payload)
        edits = {"format": "fault-v-fvp/9", "target": "unknown", "entry": False,
                 "abi_version": "2.0.0", "contract_sha256": "0"*64, "hardware_commit": "0"*40,
                 "startup": "preload", "output": "board-counters", "elf_sha256": True}
        for name, value in edits.items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.pkg.inspect(json.dumps({**original, name: value}).encode(), self.asic, self.lock)
        items = original["segments"]
        samples = [[], items + items[1:], [{"name": ".text"}], [None],
                   [{**item, "address": 0x10003c00} if item["name"] == ".data" else item for item in items],
                   [{**item, "sha256": "0"*64} if item["name"] == ".text" else item for item in items],
                   [{**item, "data_hex": "Z!"} if item["name"] == ".text" else item for item in items],
                   [{**item, "size": 1} if item["name"] == ".bss" else item for item in items]]
        for index, value in enumerate(samples):
            with self.subTest(index=index), self.assertRaises(ValueError):
                self.pkg.inspect(json.dumps({**original, "segments": value}).encode(), self.asic, self.lock)
        inconsistent = copy.deepcopy(original)
        code = next(seg for seg in inconsistent["segments"] if seg["name"] == ".text")
        rom = bytes.fromhex(code["data_hex"])
        bad = struct.pack("<I", 0x022080b3) + rom[4:]  # Standard MUL is absent from Fault-V v1.
        code.update(data_hex=bad.hex(), sha256=sha(bad))
        with self.assertRaisesRegex(ValueError, "unsupported instruction"):
            self.pkg.inspect(json.dumps(inconsistent).encode(), self.asic, self.lock)
        duplicate_key = self.payload.replace(b'"entry":0', b'"entry":0,"entry":0', 1)
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            self.pkg.inspect(duplicate_key, self.asic, self.lock)

    def test_trace_replay_rejects_tampering_and_truncation(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp)/"soc.fvp"
            trace = Path(tmp)/"soc.jsonl"
            package.write_bytes(self.payload)
            args = [sys.executable, "-B", str(ROOT/"fv.py"), "sim"]
            tail = [str(package), "--target", "fv1-asic-core", "--trace", str(trace)]
            normal = subprocess.run([*args, "run", *tail], check=True, capture_output=True, text=True)
            self.assertEqual(json.loads(normal.stdout)["output"]["uart_data"], 68)
            replay = subprocess.run([*args, "replay", *tail], check=True, capture_output=True, text=True)
            self.assertTrue(json.loads(replay.stdout)["replay_verified"])
            rows = trace.read_text().splitlines()
            changed = json.loads(rows[3])
            changed["value"] ^= 1
            trace.write_text("\n".join([*rows[:3], json.dumps(changed), *rows[4:]])+"\n")
            invalid = subprocess.run([*args, "replay", *tail], capture_output=True, text=True)
            self.assertNotEqual(invalid.returncode, 0)
            self.assertIn("first trace difference at record 3", invalid.stderr)
            trace.write_text("\n".join(rows[:-1])+"\n")
            invalid = subprocess.run([*args, "replay", *tail], capture_output=True, text=True)
            self.assertNotEqual(invalid.returncode, 0)
