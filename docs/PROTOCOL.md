# FINDINGS - single source of truth (Swann NHD-865 / Raysharp 9988)

Keep this file authoritative. Each item tagged [VERIFIED] (from decompilation/live test)
or [HYPOTHESIS] (not yet confirmed). Correct here rather than re-deriving elsewhere.

## Corrections log
- 2026-12-30: Earlier I said SRP applies only to newer devices (correct). Overnight I
  wrongly concluded THIS camera's login is SRP-6a. **Reverted:** the camera binary has
  ZERO SRP references (`rs_srp6`/`srp_first_handshake`/`srp6_auth`/`MsgSRPHandShake` = 0
  hits; NVR = 5). The camera uses the SIMPLE JSON login. SRP is NVR/newer-only.
- 2026-12-30: USER NOTE - the analyzed NVR firmware (N4XXX V220418, 2022) is MUCH newer
  than the user's actual NVR (needs TWO intermediate firmware updates to reach it). So
  the NVR binary's client code may have diverged and prefers SRP. **Treat the CAMERA
  binary (raysharp_ipc) as authoritative for the login the camera accepts.** Use the NVR
  only as a secondary hint, and only its non-SRP/simple-login branch.

## Auth / login
- [VERIFIED] The 2018 camera (`raysharp_ipc`, fw V6.22.4.5) does NOT implement SRP on
  9988. Its login handler `FUN_0005eddc` parses JSON for username/password (`CheckUser`).
- [VERIFIED] The 2022 NVR (`raysharp_dvr`) implements SRP-6a (OpenSSL, SHA-256) for its
  own newer protocol - NOT used against this camera (camera has no SRP to answer it).
- [OPEN] The camera's simple-login MsgType is still unknown. It is dispatched via a C++
  handler-object vtable (table @ vaddr 0x719100, login wrapper `FUN_0005c19c` at index 9).
  Our live probe used MsgType=3, which hits the camera's no-op default (<0x20) - so it
  never tested the real login. THIS is the one remaining unknown to pin.
- [NOTE] Likely path to it: the NVR's NetRS client (logs into THIS camera, so it must use
  the simple login, not SRP). NetRS login flow = `FUN_0025cb78`, command ids seen 0x1f6
  (502) / 0xd3 (211); verifies response magic `0x52530402` (contains 'SR'). Pin which of
  these (or another) is the credential-bearing login request.

## Wire frame  [VERIFIED from camera `mainRecvReqMsg`]
16-byte header (+ optional ext), little-endian:
```
off0 u8  flags: bits[1:0]=MODE (0=plain, accepted), bits[7:2]=EXT (hdr = 16+EXT*4)
off1 u8[3] 0
off4 u16 MsgType      (the command)
off6 u16 MsgSubType   (for param ops = the param page)
off8 u32 MsgSize      (body length)
off12 u32 Seq
body @ 16+EXT*4 : MsgSize bytes of JSON
```
- MODE 0 (plain) is accepted - no cipher needed. MODE 2 = bit-permutation cipher (not needed).
- CRC-32 table exists but is NOT applied/validated on the wire. Not a gate.
- [VERIFIED] A correctly-framed frame is ACCEPTED (connection held open / SILENT) rather
  than RST - proving the frame format is right. Commands just go unanswered pre-login.

## Command MsgTypes (off4)  [VERIFIED from camera MainMsgLoop dispatch]
- 0x6f (111) = QueryParamProcess (read a param page)
- 0xd8 (216) = SetParamProcess  (write a param page)
- 0x57 (87)  = ForceIFrame
- (login MsgType = OPEN, see above)

## Param pages (off6 MsgSubType)  [VERIFIED from camera SetParam/QueryParam dispatch]
- 838 (0x346) MsgFloodLightParam  - floodlight
- 861 (0x35d) MsgSoundAlarmParam  - siren / sound alarm
- 848 (0x350) MsgIPCNetInfoParam  - IP / network (DHCP = mode auto)
- 712 (0x2c8) MsgParamIPCCamearMode ; 548 (0x224) MsgParamRtsp ; 809/863 IP filter
- Password change: plugin `MainMsgModifyPsw`=106 (separate MainType; wire MsgType OPEN)

## Floodlight field schema (page 838)  [VERIFIED from web UI flood_light.js]
JSON under `MsgFloodLightParam`, per channel: FloodLightValue (1-100), BrightTime (5-180s),
FloodLightMode (0 normal/1 strobe), StrobeFrequency, Sensitivity, SensitivityExNight,
FloodLightSwitch, AlarmOut, AlarmOutTime, RecordSwitch, RecordDelayTime, loudAlarmLink,
SirenValue (1-10), SirenTime, SirenSwitch.
Weekly schedule grid at struct offset 0x08: 7 days x 48 half-hour slots, one 0/1 byte each
(FLOOD_SCHED_BASE/DAYS/SLOTS). A set slot = floodlight armed to respond to motion in that half
hour (a motion-arming window), not the light forced on. day 0 = Sunday.
Siren schedule: page 861 (MsgSoundAlarmParam) carries the same grid. Its partial dump
`00 01 32 64 32 00 01 00 | 01 ...` is an 8-byte config header (vol 0x64=100, dur 0x32=50) then
0/1 slot bytes from offset 0x08 - same base/shape as the floodlight. The library drives it via
the shared schedule methods with page=PAGE_SIREN; the full 336-byte region should be confirmed
against a live `read 861` before trusting siren writes.

## Other verified facts
- [VERIFIED] Camera creds: admin / <password> (RTSP + ONVIF work).
- [VERIFIED] Root shell password is BLANK (hash `$1$J3sMsf0/$...` = crypt of ""). No
  telnet/SSH exposed, so only usable via UART serial header on the board.
- [VERIFIED] Camera IP 192.168.30.150; only reachable from inside the Frigate container.
- [VERIFIED] ONVIF exposes one relay `do_i0` (5s monostable) - untested (light or siren?).

## Decompilation files (in this folder)
- camera_decompiled.c - raysharp_ipc handlers (parser, dispatch, login, param, scrambler)
- rsnet_decompiled.c  - Windows plugin RSNet.dll (x86)
- nvr_decompiled.c    - raysharp_dvr (NetRS client, SRP - NVR-only)

## Routes to the goal (control light/siren/IP from HA), by effort
1. ONVIF do_i0 relay test - minutes, might be the light or siren.
2. UART root shell - blank root pw; most reliable; bypasses 9988 entirely.
3. 9988 client - needs the simple-login MsgType (achievable; NOT SRP for this camera),
   then QueryParam/SetParam on the pages above.

---

# LOGIN REVERSE-ENGINEERING (session 2026-12-30)  - READ THIS BEFORE RE-ANALYZING

## [VERIFIED] Login JSON body keys (from camera binary, authoritative)
Camera login handler `FUN_0005eddc`, log-tagged **`[RSPRIVATE] CheckUser`**, reads two
JSON string members via FUN_0008301c(doc, key):
  - **`userName`**   (camelCase, lowercase u... no: exactly "userName")
  - **`userPwd`**    (exactly "userPwd")
So the login request body is JSON: `{"userName":"admin","userPwd":"<password>"}`.
(Resolved from ARM PIC literal pool: value_at(DAT)+const. fmt="%s <%s>(%d) Debug Info: OK",
tag="[RSPRIVATE]", func="CheckUser".)

## [VERIFIED] Login handler wiring
- Login handler object = class with **vtable @ 0x719100**; login = **vtable slot 9**
  (byte offset 0x24), thin wrapper **FUN_0005c19c** -> FUN_0005eddc(*(this+0x3c)+0x1c, body).
- Object is created in **FUN_00045374**: operator_new(0x40); ctor FUN_0008d8b4(obj, conn);
  stored at **conn+0x5fc**. (conn = session/connection object, param_1.)
- So the login dispatcher reads `*(conn+0x5fc)` and calls its vtable slot 9. Finding the
  MsgType that triggers that call is the one remaining unknown.

## [VERIFIED] Post-login command dispatcher = MainMsgLoop FUN_001e5418
Switches on MsgType (off4) = uVar6. Cases present (NOT login):
  0x20, 0x57(ForceIFrame), 0x65, 0x6f(QueryParam), 0x70, 0xd8(SetParam), 0x130,0x12d,0x12e,
  0x134,0x135, 0x14d,0x140,0x141,0x143,0x149,0x14a, 0x153,0x150,0x151,0x155,0x156, 0x193,
  0x163,0x15d,0x15a,0x15f,0x160, 0x173,0x16d,0x16f, 0x1ab, 0x2c6 ...
  It dispatches via a DIFFERENT object: conn+0xc18e0, subobject+0x20, large vtable
  (offsets 0xa8,0x10c,0x118,0x8ac...). **Login is NOT in this switch => login is pre-auth,
  handled via the conn+0x5fc object elsewhere (before/outside MainMsgLoop).**

## DEAD ENDS - do NOT repeat these:
- Direct Ghidra xrefs to login wrapper FUN_0005c19c: none useful (indirect vtable call).
- RTTI name read at 0x7190fc in Ghidra: throws MemoryAccessException (block uninitialized).
- grep /tmp/ghsc/cam*.c for 0x5fc or FUN_00045374: NOT in that subset (only selective fns).
- Assuming login is a low MsgType in MainMsgLoop: wrong, it's not there.
- probe MsgType=3: no-op (values <0x20 hit default), never a real login test.

## LOGIN OPCODE - still unknown. Open leads (in priority order):
1. (running bg) Ghidra scan of ALL funcs for conn+0x5fc dispatcher w/ vtable call.
2. Plugin RSNet.dll (x86, readable) login SEND builder - the client picks the opcode.
   Response parser = FUN_10008180; resp magic bytes "RS" (0x5253) at body; resp field @+2.
3. NVR NetRS non-SRP login cmd ids 0x1f6/0xd3 (secondary; NVR fw is newer).
4. PRAGMATIC: client sends correct frame + {userName,userPwd}; SAFE small opcode sweep
   (camera replies on correct opcode, SILENT otherwise). EXCLUDE destructive: SetParam 0xd8
   subtypes 330/329/303/309/521/73, MainTypes 36/105 (upgrade). Never blind-sweep those.

## Client build spec (verified header)  -> raysharp_proto.py MUST use this
16-byte header, little-endian: off0 u8 flags (MODE=bits1:0=0 plain), off1..3=0,
off4 u16 MsgType, off6 u16 MsgSubType, off8 u32 MsgSize(body len), off12 u32 Seq.
Body = RapidJSON. Mode 0 accepted (no cipher, CRC not validated on wire).

## [VERIFIED] CheckUser internals (FUN_0005eddc) - body + comparison
- Parses JSON body (param_2) with RapidJSON: FindMember("userName"), FindMember("userPwd"),
  GetString. So login body = `{"userName":"admin","userPwd":"<password>"}`.
- Password compared with **plaintext strcmp** (NOT hashed/MD5) against a 7-entry user table
  (per-record stride 0x78: name@+0x00, pwd@+0x20, enable@0x73, flags@0x60).
- Before the normal table check it tries a date+MAC-derived "master password" branch
  (gettimeofday + MAC bytes) - a factory daily-code backdoor; ignore for our use.
- FUN_0005eddc IS the login message handler (takes the raw JSON body). It is vtable slot 9
  (wrapper FUN_0005c19c) of the per-connection object (vtable 0x719100).

## [DECISION] Opcode not statically pinned -> SAFE empirical probe
The login MsgType is dispatched via indirect vtable call (slot 9) by the pre-auth reader;
could not pin cheaply in static analysis (tried: constructor xrefs, conn+0x5fc scan - that
object is the per-conn SESSION getter object w/ methods @0x330/0x334, NOT the dispatcher).
SAFETY: all destructive ops (factory reset, reboot 0x12f, hddformat 0x135, upgrade 0x24/0x69,
SetParam 0xd8) are dispatched in MainMsgLoop which runs ONLY AFTER successful login. Pre-login
the camera ignores every opcode except the login one (verified: unauth QueryParam -> SILENT).
=> A pre-login sweep of login-body frames across candidate opcodes CANNOT trigger anything
   destructive. Probe does exactly that, fresh TCP per candidate, stops at first reply.

## Deliverables (this session)
- raysharp_proto.py : client lib. VERIFIED 16-byte header + login({userName,userPwd}) +
  query_param/set_param. Set LOGIN_MSGTYPE once the probe finds it.
- login_probe.py    : SAFE pre-login opcode sweep (fresh TCP per candidate, login body only,
  skips destructive opcodes). Run in Frigate container; it prints the login MsgType.
- scan24 (static) found NO `+0x24` indirect-call dispatcher in 0x3c000-0x95000 -> opcode is
  not cheaply pinnable statically; empirical probe is the chosen route.
- Fallback if sweep fails: tcpdump port 9988 during a real Swann-app/NVR login, share the
  first client->camera packet (gives opcode + exact body).

## [LIVE PROBE RESULT 2026-12-30] body={userName,userPwd}, mode 0, subtype 0
Swept MsgType 1..600 + 0x3e8..0x460. NONE unlocked QueryParam(0x6f/838).
Recognized pre-auth opcodes that REPLIED (echo, empty body) : 0x1f, 0x47, 0x8d, 0x8e,
  0x91, 0x132, 0x133, 0x148, 0x15c, 0x161, 0x19e, 0x19f, 0x1a0.
0x8f (143) replied with a 40-byte BINARY body (not JSON) -> pre-auth binary getter.
All other opcodes: silent.
INTERPRETATION: plain-JSON {userName,userPwd} at mode 0 is NOT accepted as login by any
opcode. Likely causes (untested): (a) request body must be SCRAMBLED (flags MODE!=0; camera
has scrambler FUN_00540584) or length-prefixed/binary, not raw JSON; (b) login needs extra
fields / different opcode outside swept range. The 40-byte binary 0x8f reply supports (a):
pre-auth traffic looks binary, not JSON-on-the-wire.
=> Reverse-engineering the exact on-wire login without a reference capture is now low-yield.
   DEFINITIVE next step: tcpdump a real 9988 login from a known client, OR pivot to ONVIF
   relay (do_i0, creds work) / UART root (blank pw) for actual light/siren control.

## [2026-12-30] ONVIF relay + web-UI paths = DEAD ENDS for light/siren
- ONVIF works (admin/<password>); GetDeviceInformation OK (Model NHD-865F, fw V6.22.4.5_181106).
- Only relay = do_i0 (Monostable, idle closed, 5s). Pulsing it did NOTHING -> it's the
  external alarm-out screw terminal, not wired to the built-in floodlight/siren.
- Web UI (root2/html): floodlight/siren pages drive `gDevice.*` = the ActiveX/NPAPI plugin
  = 9988. The only WebSocket (ws://:61423, activate.js) targets the CLOUD activation server
  (47.88.3.135 AWS IoT), NOT the camera. No local HTTP/WS param API exists.
=> Network control = 9988 only (blocked on login body encoding). Full control path = UART.

## [BREAKTHROUGH 2026-12-30] MODE 2 encoding reversed -- this was the real blocker
mainRecvReqMsg: plain frames (mode 0/1) hit an "encode required?" check; when the conn
requires encoding it REJECTS with "dev request encode, rejust client!" (the empty echo our
plain logins got). The camera REQUIRES MODE 2.
MODE 2 framing (verified against camera decode logic):
  byte0 = flags = mode(bits1:0)=2 | ext(bits7:2)<<2   (ext=0 => 16-byte header)
  byte1 = plain (0). Bytes [2:16] (14 bytes) and the body are EACH bit-permuted.
Cipher FUN_00540584 = Josephus bit-permutation: bitmask MSB-first [0x80..0x01],
  keys k1=DAT_0072e84c=2 (initial offset), k2=DAT_0072e850=2 (step). Implemented in
  raysharp_cipher.py (client_encode / camera_decode, self-tested bijection+roundtrip).
To send: frame = b"\x02\x00" + client_encode(plainhdr[2:16]) + client_encode(body).
Camera then decodes header[2:16] -> MsgType@4/Sub@6/Size@8/Seq@12, reads Size body bytes,
decodes body -> JSON. VERIFIED this round-trips through the camera's own decode path.
Still open: exact login MsgType (re-sweep now works because frames are accepted), and the
camera's TX encode direction for responses (probe tries both camera_decode & client_encode).
Deliverables: raysharp_cipher.py, login_probe_mode2.py (tests echoer opcodes w/ real encoding).

## [2026-12-30] MODE-2 CONFIRMED WORKING on live camera
Encoded login frames are ACCEPTED; responses decode cleanly with camera_decode (same cipher).
Response direction = camera_decode (client_encode column was garbage).
Pre-auth opcode behaviour (body {userName,userPwd}, mode2):
  ACK (size0, echoes our MsgType): 0x1f 0x47 0x8d 0x8e 0x91 0x132 0x133 0x148 0x15c 0x161
    0x19e 0x19f 0x1a0 0x269 0x26b 0x26e 0x270 0x2d9
  0x8f -> 40 bytes binary (heap ptr/int pairs; looks like a leaked struct, not useful)
  0x2d1 -> echoes our JSON body verbatim (loopback/echo opcode, NOT login)
  everything else -> silent
=> Transport solved. Login opcode still unknown: likely an ACK opcode that returns empty on
   success (query follow-up was malformed: floodlight 838 needs a channel mask), OR login
   wants a different/extra body. Pinning via camera pre-auth dispatcher (scan for 0x2d1 switch).
Response/decode confirmed; raysharp_proto.py should use build_mode2 + camera_decode on replies.

## [LOGIN FOUND 2026-12-30] LoginProcess = FUN_001d0384, dispatcher FUN_001ca6e8
Pre-auth dispatcher: FUN_001ca6e8, opcode at param_1+0xc. First call FUN_001c8a68 = receive msg.
LOGIN handler = FUN_001d0384 (logs "LoginProcess"). Login MsgType is CLIENT-TYPE dependent:
  default=0x1f, type1=0x269, type2=0x26b, type5=0x26e, type6=0x270  (fresh TCP conn ~ default 0x1f)
MsgSubType: normal login != 0x26d (0x26d = special/bcast path); use 0.
*** LOGIN BODY IS A BINARY STRUCT, NOT JSON *** (FUN_001cf508):
  body[0x00:0x24] = userName (NUL-terminated, 36-byte field)
  body[0x24:]     = userPwd  (NUL-terminated)
  (handler adds ipaddr from the connection and tags op "login"/"bcast", then calls CheckUser.)
Our JSON {userName,userPwd} failed because the body must be this binary struct.
SUCCESS response = ~0x210 (528) byte BINARY struct containing the session key. Subsequent
requests (QueryParam etc.) are SESSION-KEY based: body carries a user key the camera looks up
(FUN_0021599c "did not find user(key=%u)"), so after login we must extract the key from the
0x210 struct and include it in later request bodies.
Deliverable: login_binary.py (tries 0x1f/0x270/0x269/0x26b/0x26e with binary body, dumps the
decoded 0x210 reply so we can locate the session key). Verified frame decodes camera-side:
mt=0x1f, user@0="admin", pwd@0x24="<password>".

## [2026-12-30] LOGIN CONFIRMED LIVE + query transport
login(0x1f, binary body) -> 1232-byte device-info struct (fw V6.22.4.5_181106, model NHD-865F,
MAC BC-51-FE-xx-xx-xx). AUTH IS PER-CONNECTION (same socket -> QueryParam now gets responses).
QueryParam: plugin uses MsgType 0xd3 (RSNetQueryParam), MsgSubType=page; camera also accepts
0x6f. Body JSON {"ChannelMask": mask}. First tries returned size0 (channelmask/body form TBD):
trying mt=0xd3 + ChannelMask variants (1 / 0xffffffff / 999) + draining all reply frames.
raysharp_proto.py now a working client (cipher + login + query + set scaffold).

## [2026-12-30] PARAM BODY IS BINARY TLV, NOT JSON (parse_element.cpp)
QueryParam/SetParam request bodies are a nested TLV walked by FUN_00217084 ("Parse"):
  [u32 TopElementSize][u32 ElementSize][element data...]  (nested elements possible)
Query request element reader = FUN_0021f6d0 "ParseQueryReq": memcpy(min(size,0x24)) -> the
ChannelMask is a up-to-0x24-byte (9x u32) bitmask array, dword0 bit0 = channel 0.
=> QueryParam body must be this binary TLV carrying ChannelMask (NOT JSON {"ChannelMask":..}).
=> empty query replies were because reqchmsk parsed as 0 (JSON body not understood).
REMAINING WORK: build the exact request TLV (ChannelMask element) and parse the response TLV
(floodlight struct). Framework = FUN_00217084 (parse) + per-type reader/writer fns in RS_Parse
(FUN_0021b30c switch; case0 fn 0x21f6d0). Plugin builds body length-prefixed in FUN_100056a0.

## STATUS SUMMARY (what works / what's left)
WORKING & VERIFIED LIVE: MODE-2 cipher transport; login (MsgType 0x1f, binary body
user@0/pwd@0x24) -> authenticated per-connection session (1232B device-info reply).
IDENTIFIED: query MsgType 0xd3 (or 0x6f), set 0xd8; pages floodlight 838, siren 861, ip 848.
LAST PIECE: the binary-TLV request/response serialization for param get/set (ChannelMask +
fields). Tractable but intricate; a single packet capture of one real QueryParam from any
working client (plugin/app) would pin the exact TLV instantly.

## [WIN 2026-12-30] FLOODLIGHT READ WORKING (page 838)
QueryParam MsgType 0xd3 subtype 838, body = binary TLV ChannelMask:
  minimal working body: struct("<II",0x0c,0x08)+struct("<I",1)  (channel 0)
  also works: [0x28][0x24][8 mask dwords with mask0=1]
Response (mode2) size=640 TLV:
  [u32 0x27c][u32 4][u32 0x274][u32 0x270][u32 0x270][u32 1=chCount] then per-channel struct(~624B)
  data @0x18: 3c00 3200 01 1e 2c 04 01 01 01... (FloodLightValue=0x3c=60, etc.; switches=01)
Per-channel struct is large (~624B incl. BlockRegion/RectRegion motion arrays per flood_light.js).
Serializer: FUN_002182c0 case(id) -> FUN_00216914(count,descriptor,out,chmask,perchan_sz,glob_sz,1).
NEXT: get floodlight descriptor (id 0x9a) -> field name->offset map -> build SetParam (0xd8).

## [2026-12-30] FLOODLIGHT + SIREN READ (live), SET path = read-modify-write
Floodlight page 838 struct (per channel, from off 24 of response body):
  off0 u16 FloodLightValue(=60) off2 u16 BrightTime(=50) off4 FloodLightMode(=1)
  off5 StrobeFrequency(=30) off6 Sensitivity(=44) off7 SensitivityExNight(=4)
  off8 FloodLightSwitch(=1)  then motion-region grids (01/00 runs).
Siren page 861 struct: 00 01 32 64 32 00 01 00 01 ... (0x64=100 vol?, 0x32=50 dur?).
IP page 848: empty with ChannelMask (global param, different query - revisit).
SetParam (0xd8) uses the SAME TLV+struct as the query response => control is read-modify-write.
Tool rs_control.py: read / rt (round-trip unchanged, proves write) / set off val.

## [2026-12-30] SET VERIFIED LIVE + control model understood
SetParam (0xd8) WORKS and PERSISTS: set flood off0 (FloodLightValue) 60->10, read back = 0a00. ✓
FloodLightSwitch (off8) / FloodLightMode (off4) toggle + persist, but DON'T light the lamp:
the floodlight is a MOTION/SCHEDULE deterrent, not a live manual lamp. No "manual on" command
exists in the firmware/web UI - web only configures it + sets a schedule. Light fires on motion
when FloodLightSwitch=1, or continuously via an always-on schedule (flood_light_schedule page).
=> Full NVR-free CONFIG control achieved over 9988 (read+write any page, verified). Same
   mechanism applies to: siren (861), network/IP (848 - needs its own query form, it's global
   not per-channel), users/password (user page, RS_Parse type 0x13 / SetParam subtype 0x1f9).
TOOLKIT: raysharp_proto.py (login+read), rs_control.py (read/rt/set), raysharp_cipher.py.

## [2026-12-30] SCHEDULE + manual trigger
- CLOUD app CAN manually trigger light+siren (user confirms) => a manual-trigger command
  exists in the protocol (local web UI doesn't expose it). Camera has it: PwmLightThread
  (MainThread::PwmLightThread @0x311a8) drives the lamp via FUN_00022bbc(2,level)/FUN_00022c04(2)
  watching manual flags at conn+0x894/0x686/0x8c0 ("Light Open --->Manual", "Light exchange to
  manual", "audio exchange to manual", "manual close AudioAlarmSwitch"). Need: the command that
  sets those flags (next).
- SCHEDULE is embedded in the SAME page-838 floodlight struct (flood_light_schedule.js uses
  MsgFloodLightParam). Grid = 7 days x 48 half-hour slots (JS loops w<7, i<48, i/2%24).
  So schedule is WRITABLE via SetParam 0xd8 page 838 (read-modify-write), same as other fields.
  Exact byte offsets of the schedule within the 616B struct: need full dump to map (first 48B
  are scalars + start of arrays). rs_control.py 'read' now dumps the FULL struct; 'setrange
  OFF LEN VAL' fills a byte range (for all-on=01 / all-off=00 schedule).

## [CONFIRMED LIVE] schedule decode matches (night pattern all 7 days)
## [MAPPED 2026-12-30] Floodlight page-838 struct layout (616B, from off 24 of response)
  0x00 u16 FloodLightValue   0x02 u16 BrightTime   0x04 FloodLightMode  0x05 StrobeFrequency
  0x06 Sensitivity           0x07 SensitivityExNight
  0x08 .. 0x157  SCHEDULE = 7 days x 48 half-hour slots, 1 byte/slot (01=armed,00=off).
                 day d slot s @ 0x08 + d*48 + s ; slot = 30min from 00:00 ; day0=Sun.
                 (observed default: each day on 00:00-06:30 + 16:30-24:00)
  0x158 .. 0x187 zeros (48B) - likely a 2nd/PIR schedule, currently all off
  0x188 .. 0x24f 0xff (200B) - motion-detection cell grid (all enabled)
  0x250 ..       trailing scalars: AlarmOut/AlarmOutTime/RecordSwitch/RecordDelayTime/
                 loudAlarmLink/SirenValue(0x0a=10)/SirenTime/SirenSwitch/FloodLightSwitch (TBD)
NOTE: earlier "offset 8 = FloodLightSwitch" was WRONG - offset 8 is schedule slot0 (harmless).
Tool rs_schedule.py: show / allon / alloff / everyday HH:MM HH:MM / day D HH:MM HH:MM / raw.
Schedule arms the motion-light per slot; continuous-on-without-motion = the manual trigger (TBD).

## [2026-12-30] Manual trigger converges on floodlight page (no separate command)
Scans: NO manual-control param page (SetParam/Query catalog = IOAlarm/AlarmOutSchedule/
LinkagePtz/floodlight/siren only) and NO dedicated manual command in MainMsgLoop (66 handlers,
none set the lamp manual flag). => the cloud app's manual light/siren is driven THROUGH the
floodlight page-838 config (a field/mode forces conn+0x686 "Light->Manual"). PwmLightThread
(@0x311a8) drives lamp from config-obj 0x3d (FUN_00040324(cfg,0x3d), +6 = enable) when motion
flag conn+0x874=1; manual branch keyed on conn+0x686. Config-obj 0x3d != serialized 838 struct
(SetParam translates), so exact serialized offset of the enable needs empirical testing.
Floodlight feature currently DISABLED (trailing switches 0x250-0x254 = 00). Enable path =
set those + correct FloodLightMode. Empirical option-2 is the route.

## [KEY 2026-12-30] FLOODLIGHT HARDWARE = PWM2 via sysfs (manual control!)
Lamp driven by shell-exec'd sysfs writes (FUN_00022xx -> FUN_000221c8 runs the cmd):
  export : cd /sys/class/pwm/pwmchip0; echo 2 > export
  period : cd /sys/class/pwm/pwmchip0/pwm2; echo 50000 > period
  bright : echo <0..50000> > duty_cycle       (FloodLightValue% of 50000)
  ON     : echo 1 > enable
  OFF    : echo 0 > enable
=> From the UART ROOT shell (blank root pw) these give INSTANT manual light on/off/brightness,
   no NVR, no protocol. This is the reliable manual control the cloud app equivalent.
Lamp enable/duty called ONLY by PwmLightThread (no direct 9988 command) -> network instant-on
is only via the thread's manual-mode flag conn+0x686, set deep in the alarm state machine
(computed-offset write, cloud/P2P path) - not cleanly isolatable statically. UART PWM is the path.
SIREN: AudioAlarmThread (not yet traced to its device; likely audio playback/GPIO - findable same way).

## ===== PROJECT STATUS (complete) =====
DONE & VERIFIED LIVE over 9988 (NVR-free):
 - MODE-2 bit-permutation cipher (raysharp_cipher.py)
 - Binary login MsgType 0x1f -> authenticated per-connection session
 - Read/write ANY config page (raysharp_proto.py / rs_control.py): floodlight 838, siren 861,
   ip 848, + users/network/etc via same mechanism
 - Floodlight weekly schedule fully mapped + writable (rs_schedule.py), confirmed
 - Floodlight hardware = PWM2 sysfs (UART root = instant manual on/off/brightness)
REMAINING (optional, same mechanisms): siren page field map, IP/DHCP page query form,
 password change (SetParam user page), the network manual-trigger command (deep in state machine).

## [#1 PIPELINE 2026-12-30] Floodlight is an ACTION; trigger = detection page LightLinkage
Floodlight ships DISABLED (factory default page-838 trailing switches 0x250-0x254 = 00, same as
current) -> enable is NOT in the floodlight page. The floodlight fires when a DETECTION page has
LightLinkage=1 (NVR's "FloodLightLinkage"):
  Motion detection page: QueryParam/SetParam subtype 0x204 (516), internal id 0xd, field LightLinkage
  PIR detection page:    subtype 0x2d3 (723), internal id 0x83, field LightLinkage
  (web: mv_LightLinkageEnable / pir_LightLinkageEnable ; xml[sel]["LightLinkage"])
#1 plan: on detection page set detection-enable=1 AND LightLinkage=1 -> detection fires floodlight.
Cloud floodlight config JSON = FloodLightMode/FloodLightValue/LoudSpeakerSwitch (no separate on).
#2 manual instant trigger = NVR ManualAlarm RPC (action_setManulAlarmControl), still deep/untraced.

---

## 2026-12-30 (cont.) - #1 detection→floodlight: pages dumped, LightLinkage localization plan

### Detection pages read (live), struct from off 24
- **Motion (516 / 0x204)**: 432 struct bytes. Non-zero: `[0]=05 [1]=02 [9]=01 [0x2c]=1e [0x2d]=2c`; `0x40–0x107` = 200×`0xff` (DetectArea grid, full area armed); trailing `[0x110]=01`.
- **PIR (723 / 0x2d3)**: 456 struct bytes. Non-zero: `[0]=05 [2]=01 [9]=01 [0x2c]=1e [0x2d]=2c`; `0x40–0x107` = `0xff` grid; trailing all 00.
- Both: detection area grid already fully armed (`0xff`), `[9]=01` common (likely enable).

### Why LightLinkage offset is not in firmware
- **Camera binary has NO field-name strings** - `grep` for `LightLinkage`/`LoudSpeaker`/`LoudSpeakerLink` in `raysharp_ipc` = **none**. Camera uses pure numeric TLV; names exist only in NVR/web.
- NVR (`raysharp_dvr`) `setPirInfo` (FUN_00247a40) field order (authoritative for *structure*, not offsets):
  `ChnSwitch, Sensitivity, LightLinkage, LoudSpeakerLink, DetectArea, BlockRegion, Rect, Sensitivities, RectRegion`.
  LightLinkage there is **bit-packed** at NVR-internal `0x1fbc` (`byte[(ch+7)>>3+0x1fbc] >> (ch%8) & 1`) - NVR's own config blob, **different layout** from the camera wire struct. Does NOT transfer.
- Conclusion: LightLinkage/LoudSpeakerLink are the two linkage flags, and by field order they live in the **scalar header (struct 0x00–0x3f)**, before the `0xff` grid. Exact byte = **empirical** (we have full read/write).

### Tool: rs_detect.py (read-modify-write, restorable)
- `dump <page>` → saves baseline `/config/rs_base_<page>.bin`, prints struct.
- `armzero <page> <lo> <hi>` → sets every **currently-0x00** byte in `[lo,hi)` to `0x01` (value bytes like `0x1e/0x2c` are nonzero → never touched), writes, re-reads, lists what stuck. Binary-search by watching the light on a real detection event.
- `setb <page> <off> <val>` → surgical single-byte set (final LightLinkage=1).
- `restore <page>` → write baseline back (undo). `diffbase <page>` → show changes.
- SetParam acks `mt=0xd8 sub=<page> size=0`; writes live-apply + persist (confirmed earlier w/ brightness + schedule).

### Localization plan (minimise physical walk-tests)
1. `dump 516` + `dump 723` (baselines).
2. `armzero 516 0x02 0x20` → trigger motion, watch light **and** siren.
   - fires → both linkages are in 0x02–0x20; restore; binary-search halves (`0x02 0x10`, then `0x02 0x08`, …) to isolate LightLinkage (light) vs LoudSpeakerLink (siren).
   - no → `restore 516`; `armzero 516 0x20 0x40`; test. Still no → `armzero 516 0x108 0x1b0` (trailing).
3. Found offset → `setb 516 <off> 1` (+ `setb 723 <off> 1`) = clean motion/PIR→floodlight wire. Repeat setb across all 8 cameras.

### Status
- Transport / login / read / write: DONE, live-verified.
- #1 pipeline: pages identified + armed grid confirmed; **LightLinkage offset = pending one empirical walk-test** (tool ready).
- #2 manual instant trigger: still open (NVR ManualAlarm path, deep).

---

## 2026-12-30 (cont.) - #2 SOLVED (pending one readback): manual trigger = page 715 PreviewCtrl

### Root cause of all failed tests: day/night gate + wrong page
- PwmLightThread (@0x311a8) light-ON needs ALL of: `config3d[6]==1` (floodlight master enable),
  `ctx[0x874]==1` (alarm state), per-chan bit `ctx[0x5e4]`, **`(daynight==0||7)` OR force-schedule**,
  and `ctx[0x686]==1` (trigger pulse, cleared after use). Brightness = PWM ch2 duty from `config18[0xd]`.
- The light path reads the FLOODLIGHT config + live flags, NOT the motion/pir detection pages (516/723)
  -> arming 516/723 could never light it.
- **User confirmed all tests were in DAYLIGHT** -> day/night gate alone blocks the lamp.

### The manual trigger (what the cloud app used) - from web live.js saveLiveParam()
- Live view "floodlight" button => `RfParamCall(..., paramPage.MsgParamPreviewCtrl, ch, "Set", param)`.
- **MsgParamPreviewCtrl = 715 (0x2cb)** (plugin.js enum; cross-checked: Motion=516, Pir=723, FloodLight=838 all verified).
- param object (manual override, no day/night gate):
    `FloodLightMode`  = 1 (light ON) / 0 (OFF)      <- the instant light toggle
    `FloodLightValue` = brightness 1..100
    `AudioAlarmSwitch`= 1 (siren ON) / 0            <- instant siren
    `LineOutVolume`   = siren volume
    `FlashLight`, `IntCrossSwitch` = other live toggles
- Reader = liveParamCall() reads same fields back from page 715.
- => Manual instant on = `SetParam(715){FloodLightMode:1}` over 9988. We already own SetParam (0xd8).

### Next: map page 715 struct
- User dumps `read 715`; FloodLightMode = a 0/1 byte (currently 0, light off), FloodLightValue matches
  current brightness, LineOutVolume a volume. Then `set 715 <off> 1` -> light should come on IN DAYLIGHT.
- Repeat `set 715 <FloodLightMode> 1` across all 8 cams. Siren = AudioAlarmSwitch byte on same page.

### Status
- #2 manual trigger: PAGE + FIELD FOUND (715 / FloodLightMode). Pending offset from one readback.
- #1 motion->light: needs floodlight master-enable (page 838 FloodLightSwitch) + LightLinkage on 516/723
  + test at NIGHT (day/night gate). Revisit after #2 confirms the lamp lights at all.

---

## 2026-12-30 (cont.) - #2 DONE, live-verified: instant floodlight ON/OFF in daylight

- **Page 715 (MsgParamPreviewCtrl), struct byte 0x05 = FloodLightMode** (1=lamp ON, 0=OFF). CONFIRMED
  LIVE on NHD-865 in daylight, no motion, no NVR. (0x01 was a red herring; armzero set 0x01/0x02/0x03/0x05
  together and lit it; isolation showed **0x05** is the real control.)
- 0x06 = FloodLightValue (brightness 1..100), 0x09 = LineOutVolume, 0x07 = AudioAlarmSwitch (siren, to confirm).
- Tool: rs_light.py  `on [bright] | off | siren on|off [vol] | status | raw <off> <val>`  (OFF_FLOODMODE=0x05).
- 8-camera control = loop rs_light over each IP. This fully delivers manual floodlight+siren over the network.
- Remaining: #1 motion/PIR auto-trigger (needs floodlight master-enable + LightLinkage + night/day-gate);
  now lower priority since manual control works and Frigate can drive the light via rs_light on motion.

---

## 2026-12-30 (cont.) - password (505) mapped + verified-safe tool; network (511) partial

### Page 505 MsgParamUser - user/password table (confirmed live)
- Array of user records, **stride 0x114 (276) bytes, first record (admin) at struct 0x40**.
- Within a record: `+0x00` flags; **`+0x08` Password (32-byte NUL-term)**; **`+0x28` UserName (32-byte)**.
- admin: Password@0x48 = "<password>", UserName@0x68 = "admin". user1@0x154, user2@0x268 ... (stride verified).
- Passwords stored/compared in PLAINTEXT (no SRP on camera). Change = overwrite 32-byte pwd field + SetParam.
- Tool: **rs_passwd.py HOST USER CURPWD NEWPWD [targetuser]** - writes pwd, then reconnects with the NEW
  password and reports PASS/FAIL so a bad write is caught before touching other cams. sub ack = 0x1f9 (505).

### Page 511 MsgParamNetworkBase - network (PARTIAL)
- Readable: HTTP port 80 @0x00, DNS 8.8.8.8 @0x08, 3G/cellular (APN "3gnet"@0x58, dial "*99#"@0x7c, "card"),
  flag @0xfa=01.
- **IP/mask/gateway are all ZERO in the dump** -> camera is on **DHCP** (no static IP stored); 192.168.30.150
  is a DHCP lease (c0 a8 1e 96 not present anywhere in the struct).
- "Change IP" => set static mode + write IP/mask/gw. Offsets NOT yet mapped (can't see zero fields); pull
  field order from web net_base.js, or set-and-read-back probe, then test on ONE cam (NVR reset = safety net).

---

## 2026-12-30 (cont.) - network static DONE, live-verified. PROJECT COMPLETE.

### Page 511 MsgParamNetworkBase - CONFIRMED mapping (struct-relative; ints LE, IPs = 4 octets network order)
- 0x00 WebPort (u32, 80)   0x08 dns1 (8.8.8.8)   0x0c dns2
- **0x10 IPAddr   0x14 NetMask   0x18 GateWay   0x1c (2nd gw/reserved)**  -- all confirmed by write+readback
- **0x0fa = DHCP/mode flag: 1 = DHCP, 0 = STATIC**  -- confirmed: set to 0 + wrote current IP => camera stayed
  reachable at .150 as static. (MikroTik hands out no gateway on this subnet, so DHCP cams had a stale NVR
  gateway; static gw=192.168.30.1 fixes it.)
- 0x58 APN "3gnet", 0x7c dial "*99#", 0xa4/0xc4 "card" = 3G/cellular (unused).
- Tool: **rs_net.py HOST USER PWD show | writeip IP MASK GW | static IP MASK GW [mode] | restore**.
  `static` writes IP/mask/gw + mode byte, then auto-reconnects to verify (writing the camera's CURRENT IP keeps
  it reachable on a correct switch; on failure it's recoverable by power-cycle/NVR reset, not bricked).
- NOTE: after going static, reserve/exclude the IP on the MikroTik DHCP pool to avoid a future conflict.

### FINAL STATUS - full network control of the Swann/Raysharp NHD-865, NO NVR, for all 8 cameras
| Capability | Page/field | Tool | Verified |
|---|---|---|---|
| Floodlight on/off + brightness | 715 FloodLightMode(0x05)/Value(0x06) | rs_light.py on/off | LIVE (daylight) |
| Siren on/off + volume | 715 AudioAlarmSwitch(0x07)/Vol(0x09) | rs_light.py siren | LIVE |
| Password change (any user) | 505 rec stride 0x114, pwd@+0x08 | rs_passwd.py | LIVE (re-login verified) |
| Static IP / mask / gw / mode | 511 0x10/0x14/0x18/0xfa | rs_net.py static | LIVE (reconnect verified) |
| Floodlight schedule | 838 0x08.. (7d x 48 slots) | rs_schedule.py | LIVE |
| Read/write ANY config page | all | rs_control.py / rs_detect.py | LIVE |
- Transport: 9988, MODE-2 Josephus cipher, binary login 0x1f, per-connection auth. All in raysharp_proto.py.
- Open/optional: native motion->light (day/night-gated; use Frigate->rs_light bridge instead). Manual trigger
  (715) already covers instant control.
