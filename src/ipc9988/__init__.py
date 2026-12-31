"""ipc9988: network control for Swann/RaySharp NHD-865 IP cameras (no NVR).

    >>> from ipc9988 import Camera
    >>> Camera("192.168.30.150", "admin", "PASSWORD").light_on()
"""
from __future__ import annotations

from .camera import Camera, ip_to_bytes, ip_to_str
from .exceptions import LoginError, ProtocolError, Ipc9988Error, UnreachableError
from .protocol import Connection

__version__ = "0.1.0"
__all__ = [
    "Camera",
    "Connection",
    "Ipc9988Error",
    "LoginError",
    "ProtocolError",
    "UnreachableError",
    "ip_to_bytes",
    "ip_to_str",
]
