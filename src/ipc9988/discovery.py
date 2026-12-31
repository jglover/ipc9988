"""Find Raysharp cameras on the local network by scanning for the 9988 port."""
from __future__ import annotations

import ipaddress
import socket
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional

from .camera import Camera
from .const import PORT


def local_ipv4() -> Optional[str]:
    """Best-effort primary IPv4 of this host (the source IP toward the default route)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def _port_open(ip: str, port: int, timeout: float) -> bool:
    try:
        with socket.create_connection((ip, port), timeout):
            return True
    except OSError:
        return False


def scan(cidr: Optional[str] = None, port: int = PORT, timeout: float = 0.5,
         workers: int = 128, user: Optional[str] = None, password: Optional[str] = None,
         identify: bool = True) -> List[Dict[str, object]]:
    """Scan ``cidr`` (default: this host's /24) for open ``port``.

    When ``user`` is given, each hit is probed with a login and its status is attached.
    Returns a list of dicts: {ip, port, reachable?, status?/error?}.
    """
    if cidr is None:
        ip = local_ipv4()
        if ip is None:
            raise ValueError("could not auto-detect subnet; pass cidr=")
        cidr = str(ipaddress.ip_interface(ip + "/24").network)
    hosts = [str(h) for h in ipaddress.ip_network(cidr, strict=False).hosts()]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        open_hosts = [ip for ip, ok in zip(hosts, ex.map(lambda h: _port_open(h, port, timeout), hosts)) if ok]

    cameras: List[Dict[str, object]] = []
    for ip in open_hosts:
        info: Dict[str, object] = {"ip": ip, "port": port}
        if identify and user is not None:
            try:
                info["status"] = Camera(ip, user, password or "").status()
                info["reachable"] = True
            except Exception as exc:
                info["reachable"] = False
                info["error"] = str(exc)
        cameras.append(info)
    return cameras
