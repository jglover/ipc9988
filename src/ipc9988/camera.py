"""High-level control of a Swann/Raysharp NHD-865 camera.

    from ipc9988 import Camera
    cam = Camera("192.168.30.150", "admin", "PASSWORD")
    cam.light_on(brightness=80)
    cam.set_static_ip("192.168.30.150", "255.255.255.0", "192.168.30.1")
"""
from __future__ import annotations

import struct
import time
from typing import Dict, Iterable, List, Optional, Tuple

from . import const as C
from .exceptions import Ipc9988Error
from .protocol import Connection


def ip_to_bytes(addr: str) -> bytes:
    parts = addr.split(".")
    if len(parts) != 4 or any(not p.isdigit() or not 0 <= int(p) <= 255 for p in parts):
        raise ValueError("invalid IPv4 address: %r" % addr)
    return bytes(int(p) for p in parts)


def ip_to_str(raw: bytes) -> str:
    return ".".join(str(b) for b in raw[:4])


class Camera:
    """Network control for one camera over the 9988 protocol."""

    def __init__(self, host: str, user: str = "admin", password: str = "",
                 timeout: float = 5.0, default_brightness: int = 80) -> None:
        self.host = host
        self.user = user
        self.password = password
        self.timeout = timeout
        self.default_brightness = default_brightness

    # ------------------------------------------------------------------ core
    def _conn(self) -> Connection:
        return Connection(self.host, self.user, self.password, self.timeout)

    def read_page(self, page: int, mask: int = 1) -> bytearray:
        """Return the config struct (``body[ENV:]``) of a page."""
        with self._conn() as c:
            return c.query_page(page, mask)[C.ENV:]

    def write_page(self, page: int, struct_bytes: bytes, mask: int = 1) -> None:
        """Replace a page's struct region with ``struct_bytes`` and write it back."""
        with self._conn() as c:
            body = c.query_page(page, mask)
            body[C.ENV : C.ENV + len(struct_bytes)] = struct_bytes
            c.set_page(page, body)

    def _patch(self, page: int, edits: Dict[int, object], mask: int = 1) -> bytearray:
        """Read-modify-write a page. ``edits`` maps struct offset -> int (byte) or bytes."""
        with self._conn() as c:
            body = c.query_page(page, mask)
            for off, val in edits.items():
                if isinstance(val, int):
                    body[C.ENV + off] = val & 0xFF
                else:
                    body[C.ENV + off : C.ENV + off + len(val)] = val  # type: ignore[arg-type]
            c.set_page(page, body)
            return c.query_page(page, mask)[C.ENV:]

    # ------------------------------------------------------- floodlight/siren
    def light_on(self, brightness: Optional[int] = None) -> bool:
        edits: Dict[int, object] = {C.PREVIEW_FLOODMODE: 1}
        if brightness is not None:
            edits[C.PREVIEW_BRIGHTNESS] = int(brightness)
        return self._patch(C.PAGE_PREVIEW, edits)[C.PREVIEW_FLOODMODE] == 1

    def light_off(self) -> bool:
        return self._patch(C.PAGE_PREVIEW, {C.PREVIEW_FLOODMODE: 0})[C.PREVIEW_FLOODMODE] == 0

    def siren_on(self, volume: Optional[int] = None) -> bool:
        edits: Dict[int, object] = {C.PREVIEW_SIREN: 1}
        if volume is not None:
            edits[C.PREVIEW_VOLUME] = int(volume)
        return self._patch(C.PAGE_PREVIEW, edits)[C.PREVIEW_SIREN] == 1

    def siren_off(self) -> bool:
        return self._patch(C.PAGE_PREVIEW, {C.PREVIEW_SIREN: 0})[C.PREVIEW_SIREN] == 0

    def status(self) -> Dict[str, object]:
        s = self.read_page(C.PAGE_PREVIEW)
        return {
            "light": bool(s[C.PREVIEW_FLOODMODE]),
            "brightness": s[C.PREVIEW_BRIGHTNESS],
            "siren": bool(s[C.PREVIEW_SIREN]),
            "volume": s[C.PREVIEW_VOLUME],
        }

    # -------------------------------------------------------- users/passwords
    @staticmethod
    def _find_user(struct_bytes: bytes, username: str) -> Tuple[Optional[int], Optional[int]]:
        target = username.encode()
        off = C.USER_REC0
        while off + C.USER_NAME_OFF + C.USER_FIELD <= len(struct_bytes):
            name = struct_bytes[off + C.USER_NAME_OFF : off + C.USER_NAME_OFF + C.USER_FIELD].split(b"\x00", 1)[0]
            if name == target:
                return off + C.USER_NAME_OFF, off + C.USER_PWD_OFF
            off += C.USER_STRIDE
        return None, None

    def set_password(self, new_password: str, target_user: Optional[str] = None,
                     verify: bool = True) -> bool:
        """Change a user's password (default: the login user). Returns True if verified."""
        target = target_user or self.user
        nb = new_password.encode()
        if len(nb) > C.USER_FIELD - 1:
            raise ValueError("password too long (max %d bytes)" % (C.USER_FIELD - 1))
        with self._conn() as c:
            body = c.query_page(C.PAGE_USER)
            name_off, pwd_off = self._find_user(body[C.ENV:], target)
            if name_off is None or pwd_off is None:
                raise Ipc9988Error("user %r not found" % target)
            base = C.ENV + pwd_off
            for i in range(C.USER_FIELD):
                body[base + i] = 0
            body[base : base + len(nb)] = nb
            c.set_page(C.PAGE_USER, body)
        if not verify:
            return True
        vpwd = new_password if target == self.user else self.password
        try:
            with Connection(self.host, self.user, vpwd, self.timeout):
                pass
            if target == self.user:
                self.password = new_password
            return True
        except Ipc9988Error:
            return False

    # ---------------------------------------------------------------- network
    def net_info(self) -> Dict[str, object]:
        s = self.read_page(C.PAGE_NETWORK)
        mode = s[C.NET_MODE]
        return {
            "ip": ip_to_str(s[C.NET_IP:]),
            "mask": ip_to_str(s[C.NET_MASK:]),
            "gateway": ip_to_str(s[C.NET_GW:]),
            "dns1": ip_to_str(s[C.NET_DNS1:]),
            "webport": struct.unpack_from("<I", s, C.NET_WEBPORT)[0],
            "mode": "dhcp" if mode == C.NET_MODE_DHCP else "static" if mode == C.NET_MODE_STATIC else mode,
        }

    def set_dhcp(self, verify: bool = True) -> bool:
        self._patch(C.PAGE_NETWORK, {C.NET_MODE: C.NET_MODE_DHCP})
        return self._reconnect() if verify else True

    def set_static_ip(self, ip: str, mask: str, gateway: str,
                      mode_static: int = C.NET_MODE_STATIC, verify: bool = True) -> bool:
        """Switch to static. Writing the camera's *current* IP keeps it reachable on success."""
        with self._conn() as c:
            body = c.query_page(C.PAGE_NETWORK)
            body[C.ENV + C.NET_IP : C.ENV + C.NET_IP + 4] = ip_to_bytes(ip)
            body[C.ENV + C.NET_MASK : C.ENV + C.NET_MASK + 4] = ip_to_bytes(mask)
            body[C.ENV + C.NET_GW : C.ENV + C.NET_GW + 4] = ip_to_bytes(gateway)
            body[C.ENV + C.NET_MODE] = mode_static & 0xFF
            try:
                c.set_page(C.PAGE_NETWORK, body)
            except Ipc9988Error:
                pass  # the interface re-apply may drop the socket; expected
        return self._reconnect(host=ip) if verify else True

    def _reconnect(self, host: Optional[str] = None, tries: int = 6, delay: float = 3.0) -> bool:
        h = host or self.host
        for _ in range(tries):
            time.sleep(delay)
            try:
                with Connection(h, self.user, self.password, self.timeout):
                    self.host = h
                    return True
            except Exception:
                pass
        return False

    # ---------------------------------------------------------- maintenance
    def reboot(self) -> None:
        """Reboot the camera. Returns at once; the camera is back in ~30-60s."""
        with self._conn() as c:
            c.reboot()

    def read_default_page(self, page: int, mask: int = 1) -> bytearray:
        """Return a page's factory-default struct (DefaultParam; reads only)."""
        with self._conn() as c:
            return c.query_default_page(page, mask)[C.ENV:]

    def defaults(self) -> Dict[str, object]:
        """Factory-default network config and admin password (what a full reset reverts to)."""
        net = self.read_default_page(C.PAGE_NETWORK)
        mode = net[C.NET_MODE]
        out: Dict[str, object] = {
            "network": {
                "mode": "dhcp" if mode == C.NET_MODE_DHCP else "static" if mode == C.NET_MODE_STATIC else mode,
                "ip": ip_to_str(net[C.NET_IP:]),
                "mask": ip_to_str(net[C.NET_MASK:]),
                "gateway": ip_to_str(net[C.NET_GW:]),
            },
            "admin_password": None,
        }
        try:
            usr = self.read_default_page(C.PAGE_USER)
            _, pwd_off = self._find_user(usr, self.user)
            if pwd_off is not None:
                out["admin_password"] = usr[pwd_off:pwd_off + C.USER_FIELD].split(b"\x00", 1)[0].decode(errors="replace")
        except Ipc9988Error:
            pass
        return out

    def restore_defaults(self, pages) -> Dict[int, bool]:
        """Reset each page to its factory default (read DefaultParam, write SetParam).

        Runs over one authenticated connection so a password/network change mid-batch does
        not break the remaining writes. Order the caller gives is honoured.
        """
        result: Dict[int, bool] = {}
        with self._conn() as c:
            for page in pages:
                try:
                    c.set_page(page, c.query_default_page(page))
                    result[page] = True
                except Exception:
                    result[page] = False
        return result

    def factory_reset(self, scope: str = "settings", reboot: bool = False) -> Dict[str, object]:
        """Reset configuration to factory defaults.

        scope="settings": feature pages only; network and password are left alone, so the
                          camera stays reachable at the same IP with the same login.
        scope="full":     also reset the user table and network -> the camera reverts to its
                          default password and default network (see ``defaults()``). It may
                          change IP and will stop accepting the old password.
        """
        out: Dict[str, object] = {}
        pages = list(C.RESET_PAGES_SETTINGS)
        if scope == "full":
            out["defaults"] = self.defaults()
            pages += list(C.RESET_PAGES_USERS) + list(C.RESET_PAGES_NETWORK)  # creds/net last
        out["reset"] = self.restore_defaults(pages)
        if scope == "full":
            newpw = (out["defaults"] or {}).get("admin_password")  # type: ignore[union-attr]
            if newpw:
                self.password = newpw
        if reboot:
            try:
                self.reboot()
                out["rebooted"] = True
            except Exception:
                out["rebooted"] = False
        return out

    # ------------------------------------- floodlight / siren weekly schedule
    # The floodlight (page 838) and siren (page 861) share the same grid layout:
    # FLOOD_SCHED_DAYS day rows of FLOOD_SCHED_SLOTS half-hour slots at offset
    # FLOOD_SCHED_BASE, one 0/1 byte each. day 0 = Sunday. The ``page`` argument
    # selects which device; it defaults to the floodlight.
    def get_schedule(self, page: int = C.PAGE_FLOOD) -> List[List[int]]:
        """Return a weekly arming schedule as ``FLOOD_SCHED_DAYS`` day rows of
        ``FLOOD_SCHED_SLOTS`` half-hour flags. A set slot means the device is
        armed during that half hour (the floodlight responds to motion; the
        siren is armed to sound) rather than forced on. ``page`` picks the
        device: ``PAGE_FLOOD`` (default) or ``PAGE_SIREN``."""
        s = self.read_page(page)
        return [
            [s[C.FLOOD_SCHED_BASE + d * C.FLOOD_SCHED_SLOTS + sl] for sl in range(C.FLOOD_SCHED_SLOTS)]
            for d in range(C.FLOOD_SCHED_DAYS)
        ]

    def set_schedule_all(self, armed: bool = True, page: int = C.PAGE_FLOOD) -> bool:
        v = 1 if armed else 0
        edits: Dict[int, object] = {}
        for d in range(C.FLOOD_SCHED_DAYS):
            for sl in range(C.FLOOD_SCHED_SLOTS):
                edits[C.FLOOD_SCHED_BASE + d * C.FLOOD_SCHED_SLOTS + sl] = v
        self._patch(page, edits)
        return True

    def set_schedule(self, grid: List[List[int]], page: int = C.PAGE_FLOOD) -> bool:
        """Write a whole weekly arming schedule: ``FLOOD_SCHED_DAYS`` day rows of
        ``FLOOD_SCHED_SLOTS`` half-hour slots, each 0 (not armed) or 1 (armed).
        ``page`` selects the floodlight (default) or ``PAGE_SIREN``."""
        if len(grid) != C.FLOOD_SCHED_DAYS:
            raise ValueError("schedule needs %d day rows" % C.FLOOD_SCHED_DAYS)
        edits: Dict[int, object] = {}
        for d, row in enumerate(grid):
            if len(row) != C.FLOOD_SCHED_SLOTS:
                raise ValueError("day %d needs %d slots" % (d, C.FLOOD_SCHED_SLOTS))
            for sl, val in enumerate(row):
                edits[C.FLOOD_SCHED_BASE + d * C.FLOOD_SCHED_SLOTS + sl] = 1 if val else 0
        self._patch(page, edits)
        return True

    def set_schedule_window(self, days: Iterable[int], start_slot: int, end_slot: int,
                            armed: bool = True, replace: bool = False,
                            page: int = C.PAGE_FLOOD) -> bool:
        """Arm (``armed=True``) or disarm the device for the half-hour slots
        ``[start_slot, end_slot)`` on each day index in ``days``. An armed slot
        means the floodlight responds to motion (or the siren is armed to sound)
        then. ``replace`` clears a day before applying the window. ``page``
        selects the floodlight (default) or ``PAGE_SIREN``."""
        if not 0 <= start_slot < end_slot <= C.FLOOD_SCHED_SLOTS:
            raise ValueError("slot range out of bounds")
        grid = self.get_schedule(page)
        v = 1 if armed else 0
        for d in days:
            if not 0 <= d < C.FLOOD_SCHED_DAYS:
                raise ValueError("day index %d out of range" % d)
            if replace:
                grid[d] = [0] * C.FLOOD_SCHED_SLOTS
            for sl in range(start_slot, end_slot):
                grid[d][sl] = v
        return self.set_schedule(grid, page)

    # Siren schedule (page 861): thin wrappers over the shared grid methods.
    def get_siren_schedule(self) -> List[List[int]]:
        """Return the siren's weekly arming schedule (page 861)."""
        return self.get_schedule(C.PAGE_SIREN)

    def set_siren_schedule(self, grid: List[List[int]]) -> bool:
        return self.set_schedule(grid, C.PAGE_SIREN)

    def set_siren_schedule_window(self, days: Iterable[int], start_slot: int, end_slot: int,
                                  armed: bool = True, replace: bool = False) -> bool:
        return self.set_schedule_window(days, start_slot, end_slot,
                                        armed=armed, replace=replace, page=C.PAGE_SIREN)
