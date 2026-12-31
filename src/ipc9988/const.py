"""Protocol constants and page/field offsets for the Raysharp NHD-865.

All offsets are struct-relative (the config struct begins at ``ENV`` within a response
body) and were confirmed live on firmware V6.22.4.5. See ``docs/PROTOCOL.md``.
"""
from __future__ import annotations

# --- transport ---
PORT: int = 9988
MT_LOGIN: int = 0x1F
MT_QUERY: int = 0xD3      # QueryParam (plugin path)
MT_SET: int = 0xD8        # SetParam
MT_DEFAULT: int = 0xD9    # DefaultParam (query factory-default values for a page)
MT_REBOOT: int = 0x12F    # 303 SubMsgRemoteReboot (reboot this device)
ENV: int = 24             # config struct begins at body[ENV:]

# --- config pages ---
PAGE_PREVIEW: int = 715   # live manual override (floodlight/siren, day or night)
PAGE_USER: int = 505      # user/password table
PAGE_NETWORK: int = 511   # network base (ip/mask/gw/mode)
PAGE_FLOOD: int = 838     # floodlight config + schedule
PAGE_SIREN: int = 861     # MsgSoundAlarmParam: siren config + schedule (same grid layout)
PAGE_MOTION: int = 516    # motion detection
PAGE_PIR: int = 723       # PIR detection

# --- page 715 (preview ctrl) ---
PREVIEW_FLOODMODE: int = 0x05   # 1 = light on, 0 = off
PREVIEW_BRIGHTNESS: int = 0x06  # 1..100
PREVIEW_SIREN: int = 0x07       # 1 = siren on
PREVIEW_VOLUME: int = 0x09      # 1..10

# --- page 505 (user table) ---
USER_REC0: int = 0x40
USER_STRIDE: int = 0x114
USER_PWD_OFF: int = 0x08    # within a record
USER_NAME_OFF: int = 0x28   # within a record
USER_FIELD: int = 0x20      # 32-byte NUL-terminated string fields

# --- page 511 (network) ---
NET_WEBPORT: int = 0x00
NET_DNS1: int = 0x08
NET_IP: int = 0x10
NET_MASK: int = 0x14
NET_GW: int = 0x18
NET_MODE: int = 0xFA
NET_MODE_DHCP: int = 1
NET_MODE_STATIC: int = 0

# --- page 838 floodlight schedule: base + day*slots + slot ---
FLOOD_SCHED_BASE: int = 0x08
FLOOD_SCHED_DAYS: int = 7
FLOOD_SCHED_SLOTS: int = 48   # 48 half-hour slots per day
FLOOD_SCHED_SLOT_MINUTES: int = 30

# pages whose config factory-reset is meaningful (read defaults via MT_DEFAULT, write via MT_SET)
RESET_PAGES_SETTINGS = (PAGE_FLOOD, PAGE_MOTION, PAGE_PIR, PAGE_PREVIEW)
RESET_PAGES_NETWORK = (PAGE_NETWORK,)
RESET_PAGES_USERS = (PAGE_USER,)
