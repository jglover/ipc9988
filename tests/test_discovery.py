import ipc9988.discovery as disc
from ipc9988.discovery import scan


def test_scan_filters_open_hosts(monkeypatch):
    open_set = {"192.168.30.150", "192.168.30.151"}
    monkeypatch.setattr(disc, "_port_open", lambda ip, port, to: ip in open_set)
    # identify disabled -> no network login attempts
    found = scan("192.168.30.0/24", identify=False)
    ips = {c["ip"] for c in found}
    assert ips == open_set
    assert all(c["port"] == disc.PORT for c in found)
