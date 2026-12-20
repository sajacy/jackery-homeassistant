# Jackery Smart Transfer Switch (`HTO785A` / `JA-TS02A`) — REST & MQTT Protocol Spec

Captured from **Jackery iOS app v2.5.0** (`DxPowerProject/2.5.0`, `modelCode: 2001`, firmware `1.3`) with two linked **Explorer 5000 Plus** units (`HTE1195000A`, `modelCode: 13`, one with an expansion battery pack).

> [!NOTE]
> All tokens, cookies, passwords, user IDs, device serials, and circuit names are redacted/parameterized below so this spec is safe to share directly in a GitHub issue or PR for `theak/jackery-homeassistant`.

---

## 1. Architecture Summary

- **REST API** (`https://us-iot.jackeryapp.com`, no certificate pinning): read-only telemetry snapshots, energy statistics (day/week/month/year), outage/cutoff stats, carbon reduction, device list, and OTA status.
- **MQTT over TLS** (`us-emqx.jackeryapp.com:8883`, MQTT v3.1.1, no certificate pinning): **all** control commands, circuit queries/toggles, working modes, reserve threshold, TOU charging plans, and real-time (~4s) delta telemetry pushes.

Regional hosts are returned dynamically by `GET /v1/app/config/global` (`regionConfig.{US,EU,SG,JP}` → `http-host-url` and `device-mqtt-host-url`).

---

## 2. MQTT Protocol (`us-emqx.jackeryapp.com:8883`)

### Connection & Topics
- **Protocol:** MQTT v3.1.1 (`proto=MQTT`, `v=4`, `keepalive=60`) over TLS 1.2
- **Client ID:** `<userId>@APP`
- **Username:** `<userId>@<client_uuid>`
- **Password:** `<auth_token>`
- **Subscribe (QoS 0):**
  - `hb/app/<userId>/device` — live delta telemetry, query responses, command acks
  - `hb/app/<userId>/notice`
  - `hb/app/<userId>/alert`
- **Publish commands (QoS 1):**
  - `hb/app/<userId>/command`

### Command Envelope
Every `C->S` command published to `hb/app/<userId>/command` uses:
```json
{
  "id": 1797727301,
  "timestamp": 1797727301286,
  "deviceSn": "<device_sn>",
  "messageType": "<MessageType>",
  "actionId": 10,
  "version": 1,
  "body": { "cmd": 10, "code": 0 }
}
```
Responses arrive on `hb/app/<userId>/device` with matching `actionId`, `body.cmd`, and `code: 0`.

### Complete Command Table (Observed)

| `cmd` / `actionId` | `messageType` | Request `body` | Response `body` / Effect |
|---|---|---|---|
| **`3`** | `DevicePropertyChange` | `{"cmd": 3, "uo": -28800, "timezone": "America/Los_Angeles", "code": 0}` | Sync UTC offset (`uo` seconds) & IANA timezone |
| **`5`** | `DevicePropertyChange` | `{"cmd": 5, "rc": 1 \| 0, "code": 0}` | **Charge Now** (`1` = ON, `0` = OFF). Applied at STS level; both `ac1` & `ac2` also emit `rc` updates. |
| **`7`** | `DevicePropertyChange` | `{"cmd": 7, "dt": <0-100>, "code": 0}` | **Reserve Energy / Discharge Threshold (%)** (tested `42` → `25`) |
| **`10`** | `QueryCircuitProperty` | `{"cmd": 10, "code": 0}` | **Query all 12 circuits** → returns `body.cir[]` (schema below) |
| **`12`** | `DevicePropertyChange` | `{"cmd": 12, "idx": <1-12>, "sw": 0 \| 1, "code": 0}` | **Toggle circuit `idx`** (`0` = OFF, `1` = ON) → ack `{"cmd": 12, "cir": [{"idx": 12, "sw": 0}]}` |
| **`15`** | `QueryElectricityStrategy` | `{"cmd": 15, "code": 0}` | **Query Charging Plans / TOU schedules** → returns `body.cds[]` (schema below) |
| **`20`** | `DevicePropertyChange` | `{"cmd": 20, "en": 0 \| 1 \| 2, "code": 0}` | **Working Mode**: `0` = off/bypass/manual, `1` = Self-Powered, `2` = Automatic Charging Mode |
| **`21`** | `QueryCurrentElectricityStrategy` | `{"cmd": 21, "code": 0}` | **Query active TOU strategy** → returns `body.cep` (`null` if none active) |

### Circuit Object (`cmd: 10` → `body.cir[]`)
```json
{
  "idx": 2,
  "sw": 1,
  "pc": 12,
  "nm": "SGVhdCBQdW1w",
  "pr": 1,
  "sph": 0
}
```
| Key | Type | Meaning |
|---|---|---|
| `idx` | int | Circuit index (`1`–`12`) |
| `sw` | int | Switch state (`0` = OFF, `1` = ON) |
| `pc` | int | Current power consumption (W) |
| `nm` | string | **Base64-encoded UTF-8** circuit label (`""` if unnamed) |
| `pr` | int | Priority / essential flag (`0` / `1`) |
| `sph` | int | Split-phase / 240V pairing flag (`0`) |

### Charging Plan / TOU Object (`cmd: 15` → `body.cds[]`)
```json
{
  "pid": "1768809268",
  "sw": 1,
  "tt": 2,
  "st": "07:00",
  "et": "20:00",
  "lps": "1111100"
}
```
| Key | Type | Meaning |
|---|---|---|
| `pid` | string | Plan ID (Unix timestamp when created) |
| `sw` | int | Enabled (`1` = ON, `0` = OFF) |
| `tt` | int | Plan type (`1` = Charge window, `2` = Discharge / Self-powered window) |
| `st` / `et` | string | Start / end local time (`HH:MM`) |
| `lps` | string | 7-char weekday bitmask (`Mon..Sun`, e.g. `"1111100"` = weekdays, `"0000011"` = weekends, `"1111111"` = daily) |

### Unsolicited Live Delta Pushes (`actionId: 1`, ~every 4s)
Sent on `hb/app/<userId>/device` with `messageType: "DevicePropertyChange"`:
- **Circuit watts delta** (only changed circuits included):
  `{"body": {"messageId": 0, "cir": [{"pc": 112, "idx": 3}, {"pc": 26, "idx": 4}]}}`
- **STS / AC1 / AC2 delta:**
  `{"body": {"op": 575, "ot": 39, "ac1": {"op": 326}, "ac2": {"op": 249, "ot": 39}}}`
- **Full property snapshot** (periodic, also seen after mode changes):
  includes `ac1, ac2, ddt, de, dg, dh, ds, dt, en, fz, ip, op, ot, ps, pss, pst, rb, rc, uo, ups`

*(Linked `HTE1195000A` units emit their own `actionId: 0` deltas with keys such as `bt`, `ip`, `it`, `op`, `ot`, `pc`, `rb`, `sltb`, `tt`.)*

---

## 3. REST API (`https://us-iot.jackeryapp.com`)

All responses use the envelope:
```json
{ "rsaForAesKey": null, "token": "", "code": 0, "msg": "SUCCESS", "data": ..., "encryption": false }
```
Authenticated via JWT `token` request header.

### Device & Telemetry Endpoints
| Method & Path | Purpose / Key Fields |
|---|---|
| `GET /v1/device/bind/list` | Bound devices (`devId`, `devSn`, `devModel`, `modelCode`, `devName`, `devNickname`, `elec`, `devState`, `bs`, `region`) |
| `GET /v1/device/property?deviceId=<id>` | Full latest STS snapshot (`data.device` + `data.properties`). **Does NOT include per-circuit `cir[]` states.** |
| `GET /v1/device/stat/today?deviceSn=<sn>` | Daily totals (Wh): `de` (discharging), `dg` (grid consumption), `dh` (home consumption), `ds` (solar generation) |
| `GET /v1/device/stat/carbon?deviceSn=<sn>` | Carbon reduction: `scs` (kWh solar), `co2`, `tree`, `coal` |
| `GET /v1/device/ota/list?deviceSnList=<sn>` | Firmware version (`currentVersion`) & OTA status (`updateStatus`) |
| `GET /v2/device/system/list` | Device systems (returned `[]`) |

### `data.properties` Field Map (STS `HTO785A`)
| Key | Meaning | Example |
|---|---|---|
| `op` | Home output power (W) | `469` |
| `ip` | Grid input power (W) | `0` / `562` |
| `rb` | Combined battery SoC (%) | `52` |
| `ot` | Remaining output time (0.1 hr units) | `43` (`4.3H`) |
| `ds` / `dh` / `dg` / `de` | Cumulative Solar / Home / Grid / Discharging (Wh) | `268` / `18231` / `20218` / `11987` |
| `dt` | Reserve energy / discharge threshold (%) | `25` |
| `en` | Working mode (`0` = off/manual, `1` = self-powered, `2` = auto charge) | `1` |
| `rc` | Charge Now (`0` = OFF, `1` = ON) | `0` |
| `ups` | UPS mode flag | `1` |
| `pss` | Power supply source (`1` = battery, `0` = grid) | `1` / `0` |
| `ps` / `pst` / `ddt` | Power status / threshold / display/delay params | `0` / `0` / `30` |
| `uo` | UTC offset (seconds) | `-28800` |
| `fz` | Fault flags (`rtc, bs2, bs1, ec1, ta2, ta1, ec2, gs, ntc, ol, es`) | all `0` |
| `ac1`, `ac2` | Linked E5000 Plus units: `sn, mc, bi, bs, rb, trb, op, ot, ip, it, bp: [{sn, rb}]` | `rb: 63, trb: 61, op: 256, it: 999` |

*(Note: `it: 999` is a `99.9H` sentinel when `ip == 0`. `trb` is total combined SoC including expansion battery pack(s) `bp[]`, while `rb` is the head unit SoC.)*

### Statistics / Chart Endpoints (Day, Week, Month, Year)
1. **`GET /v1/device/stat?beginDate=<YYYY-MM-DD>&endDate=<YYYY-MM-DD>&dateType=<day|week|month|year>&deviceSn=<sn>&key=<key>`**
   - `key=scs` — Solar generation (kWh)
   - `key=gns` — Grid consumption (kWh)
   - `key=ls1,ls2,...,ls12` — Total Home consumption across all 12 circuits (kWh)
   - `key=ls<N>` — Individual circuit `N` (e.g. `ls4`, `ls12`) (kWh)
   - Response `data`: `{ "x": [...], "y": [...], "total": <float> }`
   - **API quirk:** `x` is integers for `day` (`0..23`), `month` (`1..31`), and `year` (`1..12`), but **strings** for `week` (`["1".."7"]`).
2. **`GET /v1/device/stat/symmetry?beginDate=<YYYY-MM-DD>&endDate=<YYYY-MM-DD>&dateType=<day|week|month|year>&deviceSn=<sn>&negative=bds&positive=bcs`**
   - Battery charge (`bcs` → `p[]`, `totalP`) vs. discharge (`bds` → `n[]`, `totalN`).
3. **`GET /v1/device/stat/cutoff?beginDate=<YYYY-MM-DD>&endDate=<YYYY-MM-DD>&deviceSn=<sn>`**
   - Grid outage/cutoff stats (called alongside `key=gns`): `{ "cnt": 0 }` or `{ "cnt": 70, "totalInterval": 361321157 }`.

### App / Misc Endpoints
- `GET /v1/device/battery/pack/list?deviceSn=<sn>` — expansion battery pack(s) attached to a power station (`deviceSn`, `parentDeviceSn`, `rb`, `ip`, `it`, `op`, `ot`, `ec`, `bt`, `needUpgrade`)
- `POST /v1/device/bind/nickname?deviceId=<id>&nickname=<name>` — rename a bound device (empty multipart form `file: ""`)
- `GET /v1/device/shelly/devices` — Shelly integration metadata (`boundDevices`, `supportedDevices`)
- `GET /v1/app/config/global`
- `GET /v1/app/banner/list`
- `GET /v1/app/version/getNewVersion?type=1&versionName=2.5.0`
- `GET /v1/api/push/unreadCount`
- `GET /v1/api/isUpgradeRequired`
- `POST /v1/auth/updateRegisterId?registerId=<id>` *(push token registration)*

### Sharing / Multi-Account Endpoints (Confirmed Working for STS)
Because Jackery allows only one active login session per account, sharing the STS with a **dedicated secondary account** prevents Home Assistant polling/re-logins from logging out the primary mobile app. The iOS UI currently hides the **Share** button for `HTO785A`, but the backend accepts it:

| Method & Path | Purpose |
|---|---|
| `GET /v1/device/bind/qrcode?userId=<recipient_user_id>` | Generates a 5-minute `{ "qrCodeId": "<32-hex>", "userId": "..." }` invitation for the recipient account |
| `POST /v1/device/accept_bind?devId=<sts_device_id>&qrCodeId=<qr_code_id>` | Grants share access using the **primary** account's `token` header (empty multipart form `file: ""`) → returns `code: 0` with `nickName`, `deviceId`, `deviceSn` |
| `POST /v1/device/bind/remove?bindUserId=<recipient_user_id>&deviceId=<device_id>` | Revokes shared access (empty multipart form `file: ""`) |
| `GET /v1/device/bind/shared` | Lists `receive[]` and `share[]` relationships (`bindUserId`, `userName`, `account`, `level`, `count`, `systemCount`) |
| `POST /v1/device/bind/share/list?bindUserId=<id>&level=3` | Lists devices shared with a specific user |
| `POST /v1/device/system/share/listByUserId?bindUserId=<id>&level=3` | Lists systems shared with a specific user |
