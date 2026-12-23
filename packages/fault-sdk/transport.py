"""Offline preparation and verified import for a pinned Fault-V transport."""
import json
import re

from firmware import MAX_PACKAGE, inspect, read_bounded
from uart_boot import encode_packet

MAX_RECEIPT = 2 << 20
MAX_LOG = 32 << 20


def capabilities(profile):
    kind = profile["boot_protocol"]["kind"]
    uart = kind == "uart_crc32"
    return {"target": profile["id"], "boot_protocol": kind, "supports_rtl_uart_bundle": uart,
            "supports_rtl_receipt_ingest": uart, "supports_live_board": False,
            "board_status": "BLOCKED_BOARD" if uart else "FIXED_ROM",
            "physical_execution": "requires a separately approved board target and matching deployment artifacts"}


def write_bundle(path, firmware, profile, lock, sha):
    if not capabilities(profile)["supports_rtl_uart_bundle"]:
        raise ValueError("FIXED_ROM: this profile cannot accept a generated UART image")
    raw = read_bounded(firmware, MAX_PACKAGE)
    _, rom = inspect(raw, profile, lock)
    packet = encode_packet(rom, profile)
    body = {"schema": "fault-v-rtl-uart-bundle/1", "target": profile["id"],
            "hardware_commit": profile["hardware_commit"], "contract_sha256": lock["contract_sha256"],
            "firmware_sha256": sha(rom), "package_sha256": sha(raw), "uart_sha256": sha(packet),
            "boot_protocol": profile["boot_protocol"], "execution_scope": "RTL_ONLY"}
    encoded = (json.dumps(body, indent=2, sort_keys=True) + "\n").encode("ascii")
    try:
        path.mkdir(parents=True)
    except FileExistsError:
        raise ValueError("bundle directory already exists") from None
    (path / "firmware.fvp").write_bytes(raw)
    (path / "uart.bin").write_bytes(packet)
    (path / "manifest.json").write_bytes(encoded)
    return {**body, "manifest_sha256": sha(encoded), "board_status": "BLOCKED_BOARD"}


def ingest_rtl(bundle, manifest_hash, receipt_path, receipt_hash, log_path, profile, lock, sha, read_json):
    if not capabilities(profile)["supports_rtl_receipt_ingest"]:
        raise ValueError("FIXED_ROM: no supported UART receipt")
    manifest_raw = read_bounded(bundle / "manifest.json", 16384)
    raw_receipt = read_bounded(receipt_path, MAX_RECEIPT)
    if sha(manifest_raw) != manifest_hash or sha(raw_receipt) != receipt_hash:
        raise ValueError("manifest or receipt digest mismatch")
    manifest, receipt = read_json(manifest_raw), read_json(raw_receipt)
    raw = read_bounded(bundle / "firmware.fvp", MAX_PACKAGE)
    _, rom = inspect(raw, profile, lock)
    packet = encode_packet(rom, profile)
    identity = {"target": profile["id"], "hardware_commit": profile["hardware_commit"],
                "contract_sha256": lock["contract_sha256"], "firmware_sha256": sha(rom),
                "package_sha256": sha(raw), "uart_sha256": sha(packet)}
    if (manifest["schema"] != "fault-v-rtl-uart-bundle/1" or manifest["execution_scope"] != "RTL_ONLY"
            or not all(manifest[k] == receipt[k] == v for k, v in identity.items())
            or manifest["boot_protocol"] != profile["boot_protocol"]
            or read_bounded(bundle / "uart.bin", len(packet)) != packet):
        raise ValueError("replay identity does not match the pinned profile and generated payload")
    raw_log = read_bounded(log_path, MAX_LOG)
    if (receipt["evidence_level"] != "SIM" or type(receipt["exit"]) is not int or receipt["exit"] != 0
            or receipt["files_sha256"].get("rtl/xsim.stdout") != sha(raw_log)):
        raise ValueError("expected a successful pinned RTL receipt and matching raw XSim log")
    count = receipt["compared_boots"]
    observations = receipt["rtl_observations"]
    if type(count) is not int or not 1 <= count <= 10 or count != len(observations):
        raise ValueError("incomplete recorded boot count")
    check_xsim(raw_log.decode("utf-8"), observations)
    return {**identity, "status": "RTL_RECEIPT_VERIFIED", "board_status": "BLOCKED_BOARD", "boots": count,
            "manifest_sha256": manifest_hash, "receipt_sha256": receipt_hash, "raw_log_sha256": sha(raw_log)}


def check_xsim(log, expected):
    records = [line.split() for line in log.splitlines() if line.startswith("FV_")]
    if (not records or records[0] != ["FV_BAD_CRC"] or records[-1] != ["FV_SOC_DONE"] or "Fatal:" in log):
        raise ValueError("missing CRC rejection or clean RTL terminal marker")
    observations = [{"uart": [], "dma": [], "accelerator": [], "stack_writes": []} for _ in expected]
    boot = 0
    for kind, index, *values in records[1:-1]:
        if boot >= len(expected) or index != str(boot) or any(not re.fullmatch("[0-9a-f]+", v) for v in values):
            raise ValueError("unexpected RTL boot index or field")
        entry = observations[boot]
        if kind == "FV_FINAL" and len(values) == 5:
            entry.update(zip(("debug_status", "halt_pc", "fault_addr", "gpio", "retirements"),
                             [*(int(v, 16) for v in values[:4]), int(values[4])], strict=True))
            boot += 1
        elif kind == "FV_UART" and len(values) == 1:
            entry["uart"].append(int(values[0], 16))
        elif kind == "FV_STACK" and len(values) == 2:
            entry["stack_writes"].append([int(v, 16) for v in values])
        elif kind in ("FV_DMA_READ", "FV_DMA_WRITE", "FV_ACC_READ", "FV_ACC_WRITE"):
            _, engine, operation = kind.split("_")
            if len(values) != (1 if operation == "READ" else 2):
                raise ValueError("malformed RTL transaction")
            entry["dma" if engine == "DMA" else "accelerator"].append(
                [operation.lower(), *(int(v, 16) for v in values)])
        else:
            raise ValueError("unexpected RTL observation")
    if boot != len(expected) or observations != expected:
        raise ValueError("incomplete or inconsistent RTL outcomes")
