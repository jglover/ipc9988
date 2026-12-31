"""``ipc9988-discover``: find cameras on the local network and optionally reboot or reset them."""
from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from .camera import Camera
from .const import PORT
from .discovery import scan


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="ipc9988-discover",
                                 description="Discover Raysharp cameras (9988) on the local network.")
    ap.add_argument("--cidr", help="subnet to scan, e.g. 192.168.30.0/24 (default: this host's /24)")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--user", default="admin")
    ap.add_argument("--pass", dest="password", default="")
    ap.add_argument("--timeout", type=float, default=0.5, help="per-host TCP timeout (s)")
    ap.add_argument("--reboot", action="store_true", help="reboot every camera found")
    ap.add_argument("--factory-reset", action="store_true",
                    help="full factory reset of every camera found (password + network to defaults)")
    ap.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    args = ap.parse_args(argv)

    cams = scan(args.cidr, port=args.port, timeout=args.timeout, user=args.user, password=args.password)
    if not cams:
        print("no cameras found", file=sys.stderr)
        return 1
    for c in cams:
        state = "ok" if c.get("reachable") else ("login-failed" if "error" in c else "port-open")
        print("%-15s :%d  %s  %s" % (c["ip"], c["port"], state, c.get("status", c.get("error", ""))))

    if not (args.reboot or args.factory_reset):
        return 0

    targets = [c["ip"] for c in cams if c.get("reachable")]
    action = "FACTORY RESET" if args.factory_reset else "reboot"
    if not targets:
        print("no reachable (authenticated) cameras to %s" % action, file=sys.stderr)
        return 1
    if not args.yes:
        print("\nabout to %s %d camera(s): %s" % (action, len(targets), ", ".join(targets)))
        if input("type 'yes' to proceed: ").strip() != "yes":
            print("aborted")
            return 1

    for ip in targets:
        cam = Camera(ip, args.user, args.password)
        try:
            if args.factory_reset:
                out = cam.factory_reset(scope="full", reboot=True)
                dflt = out.get("defaults", {}) or {}
                print("%s: factory reset -> defaults: %s" % (ip, dflt))
            else:
                cam.reboot()
                print("%s: reboot sent" % ip)
        except Exception as exc:
            print("%s: %s FAILED: %s" % (ip, action, exc), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
