"""Command-line interface: ``ipc9988 HOST USER PWD <command> [args]``."""
from __future__ import annotations

import sys
from typing import List, Optional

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
  schedule show | allon | alloff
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
        sub = rest[0] if rest else "show"
        if sub == "show":
            for d, row in enumerate(cam.get_schedule()):
                print("day%d: %s" % (d, "".join("#" if x else "." for x in row)))
        elif sub == "allon":
            print("schedule all-on:", cam.set_schedule_all(True))
        elif sub == "alloff":
            print("schedule all-off:", cam.set_schedule_all(False))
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
