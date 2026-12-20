# Additional STS REST Endpoints & Multi-Account Sharing

Complementary additions on top of `turmacar/jackery-homeassistant` (`1.3.1`), observed on Jackery iOS v2.5.0 with Smart Transfer Switch `HTO785A` (`modelCode: 2001`).

## 1. REST Statistics & Expansion Pack Endpoints

Added to `custom_components/jackery/api.py`:

| Method | Endpoint | Purpose |
|---|---|---|
| `get_device_stat_today(device_sn)` | `GET /v1/device/stat/today?deviceSn=<sn>` | Daily Wh totals (`ds` solar, `dh` home, `dg` grid, `de` discharge) |
| `get_device_stat_carbon(device_sn)` | `GET /v1/device/stat/carbon?deviceSn=<sn>` | Carbon reduction (`scs` kWh, `co2`, `tree`, `coal`) |
| `get_device_stat(device_sn, key, begin_date, end_date, date_type)` | `GET /v1/device/stat` | Time-series kWh for `scs`, `gns`, `ls1,ls2,...,ls12`, or individual `ls<N>` (`day`/`week`/`month`/`year`). *Quirk: `week` returns `x` as strings `["1".."7"]`, while `day`/`month`/`year` return ints.* |
| `get_device_stat_symmetry(device_sn, begin_date, end_date, date_type)` | `GET /v1/device/stat/symmetry` | Battery charge (`bcs` → `p[]`, `totalP`) vs discharge (`bds` → `n[]`, `totalN`) |
| `get_device_stat_cutoff(device_sn, begin_date, end_date)` | `GET /v1/device/stat/cutoff` | Grid outage count (`cnt`) and duration (`totalInterval` ms) |
| `get_battery_pack_list(device_sn)` | `GET /v1/device/battery/pack/list?deviceSn=<sn>` | Attached expansion battery packs (`rb`, `ip`, `it`, `op`, `ot`, `ec`, `bt`, `needUpgrade`) |

## 2. Multi-Account Sharing (Avoiding `10403` Session Eviction)

Jackery enforces one active session per account (`code=10403`). While the iOS app currently hides the **Share** button for `HTO785A`, the backend supports sharing it via the standard QR invitation endpoints:

1. Recipient (secondary HA account): `GET /v1/device/bind/qrcode?userId=<recipient_user_id>` → `{ "qrCodeId": "<32-hex>", "userId": "..." }` (valid 5 min)
2. Owner (primary account): `POST /v1/device/accept_bind?devId=<dev_id>&qrCodeId=<qr_code_id>` (empty multipart `file: ""`)
3. Revoke: `POST /v1/device/bind/remove?bindUserId=<recipient_user_id>&deviceId=<dev_id>`
4. List shares: `GET /v1/device/bind/shared`

Confirmed end-to-end: both primary and secondary accounts retain access to `HTO785A`.

See [`scripts/share_sts.py`](../scripts/share_sts.py) for a standalone interactive helper (`--list`, `--revoke`, `--dry-run`, single/multi/`all` selection). Credentials stay in memory only and are never saved or logged.
