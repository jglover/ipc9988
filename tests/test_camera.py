import struct

import pytest

import ipc9988.camera as camera_mod
from ipc9988 import Camera, const as C


class FakeConnection:
    """In-memory stand-in for protocol.Connection, backed by a shared page store."""
    store = {}

    def __init__(self, host, user="admin", password="testpass", timeout=5.0):
        self.user, self.password = user, password

    def __enter__(self):
        # emulate per-user plaintext password check against page 505
        st = FakeConnection.store.get(C.PAGE_USER)
        if st is not None:
            off = C.USER_REC0
            while off + C.USER_NAME_OFF + C.USER_FIELD <= len(st):
                name = st[off + C.USER_NAME_OFF:off + C.USER_NAME_OFF + C.USER_FIELD].split(b"\x00", 1)[0].decode()
                pw = st[off + C.USER_PWD_OFF:off + C.USER_NAME_OFF].split(b"\x00", 1)[0].decode()
                if name == self.user:
                    if pw != self.password:
                        from ipc9988.exceptions import LoginError
                        raise LoginError("bad pw")
                    break
                off += C.USER_STRIDE
        return self

    def __exit__(self, *a):
        pass

    def query_page(self, page, mask=1):
        return bytearray(bytes(C.ENV) + bytes(FakeConnection.store[page]))

    def set_page(self, page, body):
        st = FakeConnection.store[page]
        st[:] = body[C.ENV:C.ENV + len(st)]
        return {"size": 0}

    def query_default_page(self, page, mask=1):
        return bytearray(bytes(C.ENV) + bytes(FakeConnection.defaults[page]))

    def reboot(self):
        FakeConnection.rebooted = True


@pytest.fixture(autouse=True)
def fake_transport(monkeypatch):
    FakeConnection.store = {
        C.PAGE_PREVIEW: bytearray(0x38),
        C.PAGE_USER: bytearray(0x780),
        C.PAGE_NETWORK: bytearray(0x1B0),
        C.PAGE_FLOOD: bytearray(0x160),
        C.PAGE_SIREN: bytearray(0x160),
        C.PAGE_MOTION: bytearray(0x1d0),
        C.PAGE_PIR: bytearray(0x1e0),
    }
    p = FakeConnection.store
    p[C.PAGE_PREVIEW][C.PREVIEW_BRIGHTNESS] = 50
    p[C.PAGE_PREVIEW][C.PREVIEW_VOLUME] = 9
    p[C.PAGE_USER][0x48:0x4F] = b"testpass"
    p[C.PAGE_USER][0x68:0x6D] = b"admin"
    struct.pack_into("<I", p[C.PAGE_NETWORK], C.NET_WEBPORT, 80)
    p[C.PAGE_NETWORK][C.NET_DNS1:C.NET_DNS1 + 4] = bytes([8, 8, 8, 8])
    p[C.PAGE_NETWORK][C.NET_MODE] = C.NET_MODE_DHCP
    # factory-default stores (distinct from current)
    d_net = bytearray(0x1B0); d_net[C.NET_MODE] = C.NET_MODE_DHCP
    d_user = bytearray(0x780); d_user[0x48:0x4D] = b"admin"; d_user[0x68:0x6D] = b"admin"
    FakeConnection.defaults = {
        C.PAGE_FLOOD: bytearray(0x160), C.PAGE_MOTION: bytearray(0x1d0),
        C.PAGE_PIR: bytearray(0x1e0), C.PAGE_PREVIEW: bytearray(0x38),
        C.PAGE_NETWORK: d_net, C.PAGE_USER: d_user,
    }
    FakeConnection.rebooted = False
    monkeypatch.setattr(camera_mod, "Connection", FakeConnection)
    monkeypatch.setattr(camera_mod.time, "sleep", lambda *a: None)


def cam():
    return Camera("10.0.0.5", "admin", "testpass")


def test_light():
    c = cam()
    assert c.status()["light"] is False
    assert c.light_on(80) is True
    assert c.status() == {"light": True, "brightness": 80, "siren": False, "volume": 9}
    assert c.light_off() is True


def test_siren():
    c = cam()
    assert c.siren_on(10) is True
    assert c.status()["siren"] is True
    assert c.siren_off() is True


def test_set_password_verifies():
    c = cam()
    assert c.set_password("N3wPass") is True
    assert c.password == "N3wPass"
    assert c.set_password("testpass") is True  # revert


def test_network_static_and_dhcp():
    c = cam()
    assert c.net_info()["mode"] == "dhcp"
    assert c.set_static_ip("10.0.0.5", "255.255.255.0", "10.0.0.1") is True
    info = c.net_info()
    assert info["ip"] == "10.0.0.5" and info["mode"] == "static"
    assert c.set_dhcp() is True
    assert c.net_info()["mode"] == "dhcp"


def test_schedule():
    c = cam()
    c.set_schedule_all(True)
    assert sum(c.get_schedule()[0]) == C.FLOOD_SCHED_SLOTS


def test_schedule_window_set_arm_disarm():
    c = cam()
    c.set_schedule_all(False)
    # set day 1 to exactly 18:00-23:00 (slots 36..46)
    c.set_schedule_window([1], 36, 46, armed=True, replace=True)
    row = c.get_schedule()[1]
    assert sum(row) == 10
    assert all(row[sl] for sl in range(36, 46))
    assert row[35] == 0 and row[46] == 0
    # arm an extra window without clearing the rest
    c.set_schedule_window([1], 12, 14, armed=True)
    assert sum(c.get_schedule()[1]) == 12
    # disarm part of the original window
    c.set_schedule_window([1], 36, 38, armed=False)
    assert sum(c.get_schedule()[1]) == 10
    # untouched days stay off
    assert sum(c.get_schedule()[0]) == 0


def test_set_schedule_validates_shape():
    c = cam()
    with pytest.raises(ValueError):
        c.set_schedule([[0] * C.FLOOD_SCHED_SLOTS] * (C.FLOOD_SCHED_DAYS - 1))


def test_siren_schedule_is_a_separate_page():
    c = cam()
    # Sunday (day 0) 20:00-22:00 = slots 40..43 on the siren page only
    c.set_siren_schedule_window([0], 40, 44, armed=True, replace=True)
    srow = c.get_siren_schedule()[0]
    assert sum(srow) == 4 and all(srow[sl] for sl in range(40, 44))
    # the floodlight schedule (different page) is untouched
    assert sum(c.get_schedule()[0]) == 0


def test_reboot():
    cam().reboot()
    assert FakeConnection.rebooted is True


def test_defaults():
    d = cam().defaults()
    assert d["network"]["mode"] == "dhcp"
    assert d["admin_password"] == "admin"


def test_factory_reset_settings_keeps_network_and_password():
    c = cam()
    out = c.factory_reset(scope="settings")
    assert all(out["reset"].values())
    assert "defaults" not in out          # settings scope does not touch creds/net
    assert c.password == "testpass"        # unchanged
