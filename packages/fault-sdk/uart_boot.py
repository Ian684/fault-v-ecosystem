"""Encode Fault-V v1 ASIC's hardware-derived UART boot framing."""

import struct
import zlib

SYNC = bytes.fromhex("46 56 01 00")


def encode_packet(payload, profile):
    protocol = profile["boot_protocol"]
    if protocol["kind"] != "uart_crc32":
        raise ValueError("UNSUPPORTED_TARGET: requires an ASIC UART boot profile")
    if bytes.fromhex(protocol["sync_hex"]) != SYNC or protocol["length_encoding"] != "u16_le":
        raise ValueError("ABI_MISMATCH: unknown UART boot format")
    if not isinstance(payload, bytes) or len(payload) % 4:
        raise ValueError("INVALID_INPUT: firmware must contain complete 32-bit words")
    if not protocol["min_words"] <= len(payload) // 4 <= protocol["max_words"]:
        raise ValueError("OUT_OF_MEMORY: firmware word count outside loader range")
    return SYNC + struct.pack("<H", len(payload)//4) + payload + struct.pack("<I", zlib.crc32(payload))
