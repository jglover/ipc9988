"""Raysharp 9988 MODE-2 transport cipher.

A Josephus bit-permutation (firmware ``FUN_00540584``) applied independently to header
bytes ``[2:16]`` and to the body. Verified bijective and round-trip-clean against the
live NHD-865. The camera rejects un-encoded (plain) frames, so MODE 2 is mandatory.
"""
from __future__ import annotations

from typing import List

_MASK: List[int] = [0x80, 0x40, 0x20, 0x10, 0x08, 0x04, 0x02, 0x01]


def _perm(nbits: int, k1: int = 2, k2: int = 2) -> List[int]:
    """Return the Josephus permutation of ``nbits`` positions (keys k1=offset, k2=step)."""
    n = nbits
    nxt = [(k + 1) % n for k in range(n)]
    cur = n - 1
    for _ in range(k1 % n):
        cur = nxt[cur]
    out: List[int] = []
    rem = n
    for _ in range(n):
        for _ in range(k2 % rem):
            cur = nxt[cur]
        v = nxt[cur]
        out.append(v)
        nxt[cur] = nxt[v]
        rem -= 1
    return out


def _to_bits(b: bytes) -> List[int]:
    out: List[int] = []
    for byte in b:
        for m in _MASK:
            out.append(1 if m & byte else 0)
    return out


def _from_bits(bits: List[int]) -> bytes:
    out = bytearray(len(bits) // 8)
    for i, bit in enumerate(bits):
        if bit:
            out[i >> 3] |= _MASK[i & 7]
    return bytes(out)


def decode(data: bytes) -> bytes:
    """Decode bytes coming *from* the camera (inverse permutation)."""
    if not data:
        return data
    n = len(data) * 8
    perm = _perm(n)
    src = _to_bits(data)
    out = [0] * n
    for i in range(n):
        out[perm[i]] = src[i]
    return _from_bits(out)


def encode(data: bytes) -> bytes:
    """Encode bytes to send *to* the camera (forward permutation)."""
    if not data:
        return data
    n = len(data) * 8
    perm = _perm(n)
    src = _to_bits(data)
    out = [0] * n
    for i in range(n):
        out[i] = src[perm[i]]
    return _from_bits(out)
