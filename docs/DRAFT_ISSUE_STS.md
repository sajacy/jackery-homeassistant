# Feature Request: Add Support for Jackery Smart Transfer Switch (`HTO785A` / `JA-TS02A`)

## Summary
Add Home Assistant support for the **Jackery Smart Transfer Switch (STS)** (`devModel: "HTO785A"`, `deviceName: "JA-TS02A"`, `modelCode: 2001`), including its live telemetry, energy/carbon statistics, linked **Explorer 5000 Plus** units (`HTE1195000A`, `modelCode: 13`), and optional MQTT-based circuit & mode controls.

I captured both the HTTPS REST API (`us-iot.jackeryapp.com`) and the MQTT over TLS protocol (`us-emqx.jackeryapp.com:8883`) from the **Jackery iOS app v2.5.0** and documented the full redacted spec in [`docs/STS_PROTOCOL_SPEC.md`](./STS_PROTOCOL_SPEC.md).

## Key Protocol Findings
- **REST (`https://us-iot.jackeryapp.com`)** is read-only for STS:
  - `GET /v1/device/property?deviceId=<id>` — live snapshot (`op`, `ip`, `rb`, `ot`, `dt`, `en`, `rc`, `ups`, `pss`, `fz`, cumulative `ds`/`dh`/`dg`/`de`, and nested `ac1`/`ac2` + `bp[]` expansion battery data). Does **not** include per-circuit states.
  - `GET /v1/device/stat/today?deviceSn=<sn>` — daily Wh totals (`ds`, `dh`, `dg`, `de`).
  - `GET /v1/device/stat/carbon?deviceSn=<sn>` — carbon reduction (`scs`, `co2`, `tree`, `coal`).
  - `GET /v1/device/stat?...&key=<scs|gns|ls1..ls12|ls<N>>` — day/week/month/year kWh series *(note: `week` returns `x` as strings `["1".."7"]`, while `day`/`month`/`year` return ints)*.
  - `GET /v1/device/stat/symmetry?...&negative=bds&positive=bcs` — battery charge/discharge symmetry.
  - `GET /v1/device/stat/cutoff?...` — grid outage/cutoff count and duration.
- **MQTT over TLS (`us-emqx.jackeryapp.com:8883`, v3.1.1)** handles **all** control & per-circuit data:
  - Subscribe: `hb/app/<userId>/{device,notice,alert}` (QoS 0); Publish: `hb/app/<userId>/command` (QoS 1).
  - `cmd: 10` (`QueryCircuitProperty`) — returns all 12 circuits (`idx`, `sw`, `pc`, Base64 UTF-8 `nm`, `pr`, `sph`).
  - `cmd: 12` (`DevicePropertyChange`) — toggle circuit `idx` (`sw: 0|1`).
  - `cmd: 5` (`DevicePropertyChange`) — Charge Now (`rc: 0|1`).
  - `cmd: 7` (`DevicePropertyChange`) — Reserve Energy / discharge threshold % (`dt: 0..100`).
  - `cmd: 20` (`DevicePropertyChange`) — Working Mode (`en: 0=off/manual, 1=self-powered, 2=auto-charge`).
  - `cmd: 15` / `cmd: 21` — Query TOU charging plans (`cds[]`) and active strategy (`cep`).
  - Unsolicited `actionId: 1` live delta pushes (~4s) include changed `cir[].pc` watts and `op`/`ac1`/`ac2` updates.

## Why This Matters for the Jackery Ecosystem
Whole-home battery buyers increasingly treat Home Assistant Energy Dashboard compatibility as table stakes alongside hardware specs. The Smart Transfer Switch (`HTO785A`) already exposes rich solar, grid, home, battery, and circuit-level data—surfacing it cleanly turns the STS into a centerpiece for storm-prep, time-of-use savings, and outage load-shedding automations.

*Note for Jackery:* Community integrations like this exist because there is strong owner demand. Publishing a documented API (token-based cloud or local LAN) or maintaining an official Home Assistant integration would eliminate breakage across app updates and make the STS ecosystem even more compelling for smart-home buyers.

## Multi-Account Sharing (Avoiding App Logouts)
Jackery enforces a single active session per account, so polling from Home Assistant can occasionally log out the mobile app. Using a **dedicated secondary account** avoids this completely. While the iOS app currently hides the **Share** button for `HTO785A`, the backend supports sharing it via:
1. `GET /v1/device/bind/qrcode?userId=<recipient_user_id>` (on the secondary account)
2. `POST /v1/device/accept_bind?devId=<sts_device_id>&qrCodeId=<qr_code_id>` (on the primary account)

Confirmed end-to-end: both primary and secondary accounts retain full access to the Smart Transfer Switch.

## Proposed Scope / Milestones
1. **Phase 1 (REST sensors — included in this PR):** Recognize `HTO785A` (`modelCode: 2001`) and expose STS power/battery/mode sensors, cumulative & daily Wh totals, carbon stats, fault flag, and nested `ac1`/`ac2` sensors.
2. **Phase 2 (REST stats):** Optional per-circuit daily energy (`key=ls<N>`), expansion battery (`GET /v1/device/battery/pack/list`), and cutoff sensors.
3. **Phase 3 (MQTT control & live circuits):** Subscribe to `hb/app/<userId>/device`, query `cmd: 10` for 12 circuit entities (`switch` + `sensor` W), and expose `number` (reserve `dt`), `select` (mode `en`), and `switch` (Charge Now `rc`).

## Environment Tested
- Jackery iOS app `2.5.0` (build `126`)
- Smart Transfer Switch `HTO785A` / `JA-TS02A` (firmware `1.3`)
- 2× Explorer 5000 Plus `HTE1195000A` (1 with expansion battery pack)
- Region: `US`
