"""Exception hierarchy for :mod:`ipc9988`."""
from __future__ import annotations


class Ipc9988Error(Exception):
    """Base class for all ipc9988 errors."""


class LoginError(Ipc9988Error):
    """Authentication failed (wrong credentials or unreachable login)."""


class ProtocolError(Ipc9988Error):
    """A malformed or unexpected protocol response."""


class UnreachableError(Ipc9988Error):
    """The camera could not be reached (e.g. after a network change)."""
