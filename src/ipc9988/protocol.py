"""Low-level Raysharp 9988 connection (framing, MODE-2 cipher, login, query/set)."""
from __future__ import annotations

import socket
import struct
from typing import Dict, Optional

from . import cipher
from .const import ENV, MT_DEFAULT, MT_LOGIN, MT_QUERY, MT_REBOOT, MT_SET, PORT
from .exceptions import LoginError, ProtocolError, UnreachableError


def _login_body(user: str, password: str, total: int = 0x48, pwd_off: int = 0x24) -> bytes:
    b = bytearray(total)
    u = user.encode()[: pwd_off - 1]
    b[0 : len(u)] = u
    p = password.encode()[: total - pwd_off - 1]
    b[pwd_off : pwd_off + len(p)] = p
    return bytes(b)


def _chmask_tlv(mask: int = 1) -> bytes:
    return struct.pack("<III", 0x0C, 0x08, mask)


def _build_frame(mt: int, sub: int, body: bytes, seq: int, mode: int = 2) -> bytes:
    header = struct.pack("<B3xHHII", 0x02, mt, sub, len(body), seq)
    if mode == 2:
        return header[0:2] + cipher.encode(header[2:16]) + cipher.encode(body)
    return header + body


class Connection:
    """A single authenticated 9988 session. Auth is per-connection; stay on the socket.

    Usable as a context manager::

        with Connection(host, user, pwd) as c:
            data = c.query_page(715)
    """

    def __init__(self, host: str, user: str = "admin", password: str = "",
                 timeout: float = 5.0) -> None:
        self.host = host
        self.user = user
        self.password = password
        self.timeout = timeout
        self._sock: Optional[socket.socket] = None
        self._seq = 0

    # -- context manager --
    def __enter__(self) -> "Connection":
        self.connect()
        self.login()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- lifecycle --
    def connect(self) -> None:
        try:
            self._sock = socket.create_connection((self.host, PORT), self.timeout)
        except OSError as err:
            raise UnreachableError(
                "cannot reach %s:%d (%s)" % (self.host, PORT, err)
            ) from err
        self._sock.settimeout(self.timeout)
        self._seq = 0

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            finally:
                self._sock = None

    # -- framing --
    def _recv_exactly(self, n: int) -> bytes:
        assert self._sock is not None
        buf = b""
        while len(buf) < n:
            chunk = self._sock.recv(n - len(buf))
            if not chunk:
                raise ProtocolError("connection closed by peer")
            buf += chunk
        return buf

    def _send(self, mt: int, sub: int, body: bytes) -> None:
        assert self._sock is not None, "not connected"
        self._seq += 1
        self._sock.sendall(_build_frame(mt, sub, body, self._seq))

    def _read(self, timeout: Optional[float] = None) -> Dict[str, object]:
        assert self._sock is not None
        self._sock.settimeout(timeout or self.timeout)
        header = self._recv_exactly(16)
        mode = header[0] & 3
        ext = (header[0] >> 2) & 0x3F
        extra = self._recv_exactly(ext * 4) if ext else b""
        plain = cipher.decode(header[2:16] + extra) if mode == 2 else header[2:16] + extra
        mt, st, size, seq = struct.unpack_from("<HHII", plain, 2)
        body = self._recv_exactly(size) if 0 < size < 0x200000 else b""
        if mode == 2 and body:
            body = cipher.decode(body)
        return {"mt": mt, "st": st, "size": size, "mode": mode, "body": body}

    # -- operations --
    def login(self) -> Dict[str, object]:
        self._send(MT_LOGIN, 0, _login_body(self.user, self.password))
        resp = self._read()
        if int(resp["size"]) < 0x100:
            raise LoginError("login failed for %s@%s" % (self.user, self.host))
        return resp

    def query_page(self, page: int, mask: int = 1) -> bytearray:
        """Return the full response body (including the ``ENV`` header) for a page."""
        self._send(MT_QUERY, page, _chmask_tlv(mask))
        resp = self._read()
        if int(resp["size"]) < ENV:
            raise ProtocolError("page %d read empty (size=%s)" % (page, resp["size"]))
        return bytearray(resp["body"])  # type: ignore[arg-type]

    def set_page(self, page: int, body: bytes) -> Dict[str, object]:
        """Write a full page body back (SetParam). ``body`` includes the ``ENV`` header."""
        self._send(MT_SET, page, bytes(body))
        return self._read()

    def query_default_page(self, page: int, mask: int = 1) -> bytearray:
        """Return a page's factory-default body (DefaultParam). Does not apply anything."""
        self._send(MT_DEFAULT, page, _chmask_tlv(mask))
        resp = self._read()
        if int(resp["size"]) < ENV:
            raise ProtocolError("page %d default read empty (size=%s)" % (page, resp["size"]))
        return bytearray(resp["body"])  # type: ignore[arg-type]

    def reboot(self) -> None:
        """Reboot the device. Fire-and-forget: the socket drops as it goes down."""
        self._send(MT_REBOOT, 0, b"")
        try:
            self._read(timeout=2)
        except Exception:
            pass
