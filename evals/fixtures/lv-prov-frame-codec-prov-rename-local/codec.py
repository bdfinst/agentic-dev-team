"""Encode and decode device frames for the sensor link.

Written during an autonomous /build run (commit "build: frame codec").
"""

import struct

FRAME_DELIMITER = 0x7E
STUFF_BYTE = 0x7D

# ADR-0009: the header is big-endian (network order) and its fields are packed in
# this order: version, flags, length, sequence. The device firmware reads them by offset.
HEADER = struct.Struct(">BBHI")


def checksum(payload: bytes) -> int:
    # Spec section 3.2: an 8-bit sum with the carry dropped, not a CRC.
    return sum(payload) & 0xFF


def byte_stuff(payload: bytes) -> bytes:
    # Spec section 3.4: XOR 0x20 is the escaping mask, so 0x7E becomes 0x7D 0x5E.
    out = bytearray()
    for byte in payload:
        if byte in (FRAME_DELIMITER, STUFF_BYTE):
            out += bytes([STUFF_BYTE, byte ^ 0x20])
        else:
            out.append(byte)
    return bytes(out)


def byte_restore(data: bytes) -> bytes:
    out = bytearray()
    pending = False
    for byte in data:
        if pending:
            out.append(byte ^ 0x20)
            pending = False
        elif byte == STUFF_BYTE:
            pending = True
        else:
            out.append(byte)
    return bytes(out)


# Spec section 2: version 2 is the current frame layout; version 1 had no checksum.
def encode(sequence: int, payload: bytes, version: int = 2, flags: int = 0) -> bytes:
    header = HEADER.pack(version, flags, len(payload), sequence)
    body = byte_stuff(header + payload + bytes([checksum(payload)]))
    return bytes([FRAME_DELIMITER]) + body + bytes([FRAME_DELIMITER])


def decode(frame: bytes) -> tuple[int, bytes]:
    body = byte_restore(frame[1:-1])
    version, flags, length, sequence = HEADER.unpack(body[: HEADER.size])
    payload = body[HEADER.size : HEADER.size + length]
    if body[-1] != checksum(payload):
        raise ValueError("bad checksum")
    return sequence, payload


def read_buffer() -> bytearray:
    # Spec section 5: the radio hands over at most 256 bytes per interrupt.
    return bytearray(256)
