"""Command-line interface: ``ipc9988 HOST USER PWD <command> [args]``."""
from __future__ import annotations

import sys
from typing import List, Optional

from . import const as C
from .camera import Camera

USAGE = """\
ipc9988 HOST USER PWD <command> [args]

  status
  light on [brightness] | light off
  siren on [volume]      | siren off
  passwd NEWPWD [user]
  net
  static IP MASK GW [modebyte]
  dhcp
  floodlight schedule (when the light is armed to respond to motion):
  schedule show
  schedule allon | alloff
  schedule set    DAYS HH:MM HH:MM   arm the light only in this window
  schedule arm    DAYS HH:MM HH:MM   add an armed window (keep the rest)
  schedule disarm DAYS HH:MM HH:MM   clear an armed window (keep the rest)
  schedule clear  DAYS               disarm the given days entirely
     DAYS: all | weekdays | weekends | mon | mon-fri | sat,sun | 0-6 (day 0 = Sunday)
     times are 24h on 30-min steps; end 24:00 = midnight
  siren-schedule show|allon|alloff|set|arm|disarm|clear ...
     same grid for the siren's arm schedule (page 861); 'siren-schedule show' first
  defaults                  show factory-default network + admin password
  reboot
  factory-reset settings    reset feature pages; keep network + password
  factory-reset full        also reset network + password (reverts to defaults)
  read PAGE
  set  PAGE OFF VAL

See also: ipc9988-discover (find/reset cameras on the local network).
"""


def _hexdump(data: bytes) -> str:
    rows = []
    for i in range(0, len(data), 16):
        chunk = data[i : i + 16]
        hexs = " ".join("%02x" % b for b in chunk)
        text = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        rows.append("  %04x  %-47s  %s" % (i, hexs, text))
    return "\n".join(rows)


_DAYS = {"sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6}


def _day_index(tok: str) -> int:
    tok = tok.strip()
    if tok in _DAYS:
        return _DAYS[tok]
    if tok.isdigit() and 0 <= int(tok) <= 6:
        return int(tok)
    raise ValueError("bad day: %r" % tok)


def _parse_days(spec: str) -> List[int]:
    spec = spec.strip().lower()
    if spec == "all":
        return list(range(C.FLOOD_SCHED_DAYS))
    if spec == "weekdays":
        return [1, 2, 3, 4, 5]
    if spec == "weekends":
        return [0, 6]
    out: List[int] = []
    for tok in spec.split(","):
        if "-" in tok:
            a, b = tok.split("-", 1)
            ai, bi = _day_index(a), _day_index(b)
            if bi < ai:
                raise ValueError("day range must be ascending (use a,b or 'weekends'): %r" % tok)
            out.extend(range(ai, bi + 1))
        else:
            out.append(_day_index(tok))
    return sorted(set(out))


def _parse_slot(hhmm: str) -> int:
    h, _, m = hhmm.strip().partition(":")
    mins = int(h) * 60 + (int(m) if m else 0)
    if mins % C.FLOOD_SCHED_SLOT_MINUTES or not 0 <= mins <= 1440:
        raise ValueError("time must be 00:00-24:00 on %d-min steps: %r"
                         % (C.FLOOD_SCHED_SLOT_MINUTES, hhmm))
    return mins // C.FLOOD_SCHED_SLOT_MINUTES


def _print_schedule(grid: List[List[int]]) -> None:
    ruler = [" "] * C.FLOOD_SCHED_SLOTS
    for hour in (0, 6, 12, 18):
        lbl = "%02d" % hour
        ruler[hour * 2:hour * 2 + len(lbl)] = list(lbl)
    print("     " + "".join(ruler))
    for d, row in enumerate(grid):
        print("day%d %s" % (d, "".join("#" if x else "." for x in row)))


def _do_schedule(cam: Camera, page: int, rest: List[str]) -> int:
    """Run a schedule subcommand against ``page`` (floodlight 838 or siren 861)."""
    sub = rest[0] if rest else "show"
    if sub == "show":
        _print_schedule(cam.get_schedule(page))
    elif sub == "allon":
        print("all-on:", cam.set_schedule_all(True, page))
    elif sub == "alloff":
        print("all-off:", cam.set_schedule_all(False, page))
    elif sub in ("set", "arm", "disarm"):
        days = _parse_days(rest[1])
        start, end = _parse_slot(rest[2]), _parse_slot(rest[3])
        cam.set_schedule_window(days, start, end,
                                armed=(sub != "disarm"), replace=(sub == "set"), page=page)
        print("schedule updated:")
        _print_schedule(cam.get_schedule(page))
    elif sub == "clear":
        days = _parse_days(rest[1])
        cam.set_schedule_window(days, 0, C.FLOOD_SCHED_SLOTS, armed=False, replace=True, page=page)
        print("schedule updated:")
        _print_schedule(cam.get_schedule(page))
    else:
        print(USAGE)
        return 1
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 4:
        print(USAGE)
        return 1
    host, user, pwd, cmd, *rest = args
    cam = Camera(host, user, pwd)

    if cmd == "status":
        print(cam.status())
    elif cmd == "light":
        if rest and rest[0] == "off":
            print("light off:", cam.light_off())
        else:
            b = int(rest[1]) if len(rest) > 1 else None
            print("light on:", cam.light_on(b))
    elif cmd == "siren":
        if rest and rest[0] == "off":
            print("siren off:", cam.siren_off())
        else:
            v = int(rest[1]) if len(rest) > 1 else None
            print("siren on:", cam.siren_on(v))
    elif cmd == "passwd":
        target = rest[1] if len(rest) > 1 else None
        print("password changed & verified:", cam.set_password(rest[0], target))
    elif cmd == "net":
        print(cam.net_info())
    elif cmd == "static":
        mode = int(rest[3], 0) if len(rest) > 3 else 0
        ok = cam.set_static_ip(rest[0], rest[1], rest[2], mode)
        print("static applied & reachable:", ok)
        if ok:
            print(cam.net_info())
        else:
            print("(unreachable; power-cycle or factory-reset)")
    elif cmd == "dhcp":
        print("dhcp restored & reachable:", cam.set_dhcp())
    elif cmd == "schedule":
        return _do_schedule(cam, C.PAGE_FLOOD, rest)
    elif cmd == "siren-schedule":
        return _do_schedule(cam, C.PAGE_SIREN, rest)
    elif cmd == "defaults":
        print(cam.defaults())
    elif cmd == "reboot":
        cam.reboot()
        print("reboot sent")
    elif cmd == "factory-reset":
        scope = rest[0] if rest else "settings"
        print(cam.factory_reset(scope=scope, reboot=(scope == "full")))
    elif cmd == "read":
        print(_hexdump(cam.read_page(int(rest[0], 0))))
    elif cmd == "set":
        page, off, val = int(rest[0], 0), int(rest[1], 0), int(rest[2], 0)
        s = cam._patch(page, {off: val})
        print("set page %d [0x%02x]=0x%02x -> readback 0x%02x" % (page, off, val, s[off]))
    else:
        print(USAGE)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
