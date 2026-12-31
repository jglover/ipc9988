import os
from ipc9988 import cipher


def test_roundtrip_and_bijection():
    for n in (14, 56, 80, 200, 432):
        data = os.urandom(n)
        assert cipher.decode(cipher.encode(data)) == data
        # bijection: distinct inputs -> distinct outputs on a byte flip
        flipped = bytearray(data)
        flipped[0] ^= 0x01
        assert cipher.encode(bytes(flipped)) != cipher.encode(data)


def test_empty():
    assert cipher.encode(b"") == b""
    assert cipher.decode(b"") == b""
