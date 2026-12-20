#!/usr/bin/env python3
"""Share any or all Jackery devices (including STS HTO785A) with a secondary account.

Because Jackery enforces one active login session per account (code 10403),
sharing devices to a dedicated secondary account lets Home Assistant poll and
maintain MQTT without logging out the primary mobile app. The iOS app currently
hides the Share button for the Smart Transfer Switch (HTO785A), even though the
backend accepts it via POST /v1/device/accept_bind.

No proxies, certificates, or special network setup are required—this script
reuses JackeryAPI.login() directly over HTTPS. Credentials stay in memory only
and are never printed or written to disk.

Usage:
    python3 scripts/share_sts.py            # Interactive menu (supports 'a' for all)
    python3 scripts/share_sts.py --list     # List devices & currently shared accounts
    python3 scripts/share_sts.py --revoke   # Revoke a shared device
    python3 scripts/share_sts.py --dry-run  # Preview without mutating shares
"""

from __future__ import annotations

import argparse
import base64
import getpass
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import requests

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_jackery_api():
    """Load api.py directly without triggering custom_components/__init__.py."""
    api_path = REPO_ROOT / "custom_components" / "jackery" / "api.py"
    spec = importlib.util.spec_from_file_location("jackery_api_standalone", api_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load {api_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.JackeryAPI


JackeryAPI = _load_jackery_api()

DEFAULT_BASE_URL = "https://us-iot.jackeryapp.com"


def _is_sts_device(device: dict[str, Any]) -> bool:
    return device.get("devModel") == "HTO785A" or device.get("modelCode") == 2001


def _decode_jwt_user_id(token: str) -> str | None:
    parts = token.split(".")
    if len(parts) < 2:
        return None
    payload_b64 = parts[1] + ("=" * (-len(parts[1]) % 4))
    try:
        payload = json.loads(base64.urlsafe_b64decode(payload_b64).decode("utf-8"))
    except Exception:
        return None
    for key in ("userId", "user_id", "uid", "sub"):
        val = payload.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return None


def _auth_headers(token: str) -> dict[str, str]:
    return {
        "accept": "*/*",
        "app_version": "2.5.0",
        "platform": "1",
        "regioncode": "US",
        "user-agent": (
            "DxPowerProject/2.5.0 (com.hb.jackery; build:126; iOS) Alamofire/5.12.2"
        ),
        "token": token,
    }


def _api_post(
    base_url: str, token: str, path: str, params: dict[str, Any]
) -> dict[str, Any]:
    resp = requests.post(
        f"{base_url}{path}",
        params=params,
        headers=_auth_headers(token),
        files={"file": ("", b"", "application/octet-stream")},
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get("code") != 0:
        raise RuntimeError(f"{path} failed: {data.get('msg')} (code={data.get('code')})")
    return data


def _api_get(
    base_url: str, token: str, path: str, params: dict[str, Any] | None = None
) -> dict[str, Any]:
    resp = requests.get(
        f"{base_url}{path}",
        params=params,
        headers=_auth_headers(token),
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get("code") != 0:
        raise RuntimeError(f"{path} failed: {data.get('msg')} (code={data.get('code')})")
    return data


def _login_prompt(label: str, base_url: str) -> JackeryAPI:
    print(f"\n--- {label} Jackery account ---")
    email = input("Email: ").strip()
    password = getpass.getpass("Password (hidden): ")
    client = JackeryAPI(account=email, password=password)
    client.base_url = base_url
    client.login()
    return client


def _resolve_user_id(client: JackeryAPI, devices: list[dict[str, Any]]) -> str:
    if getattr(client, "_mqtt_user_id", ""):
        return str(client._mqtt_user_id)
    uid = _decode_jwt_user_id(client._token or "")
    if uid:
        return uid
    for dev in devices:
        if dev.get("userId"):
            return str(dev["userId"])
    return input("Recipient numeric userId: ").strip()


def _select_devices(
    devices: list[dict[str, Any]], prompt: str, allow_all: bool = False
) -> list[dict[str, Any]]:
    print("\nDevices on account:")
    for i, dev in enumerate(devices, start=1):
        tag = " [STS]" if _is_sts_device(dev) else ""
        name = dev.get("devNickname") or dev.get("devName") or "Unknown"
        model = dev.get("devModel") or ""
        print(f"  {i}. {name} ({model}){tag}")
    if allow_all:
        print("  a. All devices")
    while True:
        raw = input(prompt).strip().lower()
        if allow_all and raw in ("a", "all"):
            return list(devices)
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        if parts and all(p.isdigit() and 1 <= int(p) <= len(devices) for p in parts):
            seen: set[int] = set()
            selected: list[dict[str, Any]] = []
            for p in parts:
                idx = int(p)
                if idx not in seen:
                    seen.add(idx)
                    selected.append(devices[idx - 1])
            return selected
        extra = ", comma-separated (e.g. 1,3), or 'a' for all" if allow_all else ""
        print(f"Enter a number between 1 and {len(devices)}{extra}.")


def cmd_list(base_url: str) -> int:
    primary = _login_prompt("Primary", base_url)
    devices = primary.get_device_list().get("data", [])
    print("\nDevices:")
    for dev in devices:
        tag = " [STS]" if _is_sts_device(dev) else ""
        print(
            f"  - {dev.get('devNickname') or dev.get('devName')} "
            f"({dev.get('devModel')}){tag}"
        )
    shared = _api_get(base_url, primary._token or "", "/v1/device/bind/shared").get(
        "data", {}
    )
    print("\nCurrently shared with:")
    share_list = shared.get("share") or []
    if not share_list:
        print("  (none)")
    for s in share_list:
        print(
            f"  - {s.get('userName')} (account={s.get('account')}, "
            f"devices={s.get('count')}, level={s.get('level')})"
        )
    return 0


def cmd_share(base_url: str, dry_run: bool) -> int:
    print(
        "Note: Logging in as the primary account will log out the primary "
        "mobile app ONCE. After sharing completes, log back in on your phone "
        "and point Home Assistant at the secondary account."
    )
    secondary = _login_prompt("Secondary (Home Assistant)", base_url)
    sec_devices = secondary.get_device_list().get("data", [])
    sec_user_id = _resolve_user_id(secondary, sec_devices)
    qr_resp = _api_get(
        base_url,
        secondary._token or "",
        "/v1/device/bind/qrcode",
        params={"userId": sec_user_id},
    )
    qr_code_id = qr_resp.get("data", {}).get("qrCodeId")
    if not qr_code_id:
        raise RuntimeError("Did not receive qrCodeId from /v1/device/bind/qrcode")
    print("Generated a fresh 5-minute share invitation for the secondary account.")

    primary = _login_prompt("Primary (Owner)", base_url)
    pri_devices = primary.get_device_list().get("data", [])
    if not pri_devices:
        print("No devices found on primary account.")
        return 1

    targets = _select_devices(
        pri_devices,
        "Select device number(s) to share (e.g. 1, 1,3, or 'a' for all): ",
        allow_all=True,
    )
    names = ", ".join(
        t.get("devNickname") or t.get("devName") or str(t["devId"]) for t in targets
    )
    confirm = input(f"Share [{names}] with secondary account? [y/N]: ").strip()
    if confirm.lower() != "y":
        print("Aborted.")
        return 0

    if dry_run:
        print(
            f"[dry-run] Would call POST /v1/device/accept_bind for {len(targets)} "
            "device(s) (no changes made)."
        )
        return 0

    for i, target in enumerate(targets):
        if i > 0:
            qr_resp = _api_get(
                base_url,
                secondary._token or "",
                "/v1/device/bind/qrcode",
                params={"userId": sec_user_id},
            )
            qr_code_id = qr_resp.get("data", {}).get("qrCodeId")
            if not qr_code_id:
                raise RuntimeError("Did not receive qrCodeId from /v1/device/bind/qrcode")
        resp = _api_post(
            base_url,
            primary._token or "",
            "/v1/device/accept_bind",
            params={"devId": target["devId"], "qrCodeId": qr_code_id},
        )
        nick = (resp.get("data") or {}).get("nickName") or target.get("devNickname")
        print(f"  ✓ Shared '{nick}' with the secondary account.")

    print("\nDone! Pull to refresh in the secondary app (or reload Home Assistant).")
    return 0


def cmd_revoke(base_url: str, dry_run: bool) -> int:
    primary = _login_prompt("Primary (Owner)", base_url)
    shared = _api_get(base_url, primary._token or "", "/v1/device/bind/shared").get(
        "data", {}
    )
    share_list = shared.get("share") or []
    if not share_list:
        print("No shared accounts found.")
        return 0

    print("\nShared accounts:")
    for i, s in enumerate(share_list, start=1):
        print(f"  {i}. {s.get('userName')} ({s.get('account')}, devices={s.get('count')})")
    idx = int(input("Select account number to revoke from: ").strip()) - 1
    recipient = share_list[idx]

    devices = primary.get_device_list().get("data", [])
    target = _select_devices(devices, "Select device number to revoke: ")[0]

    confirm = input(
        f"Revoke '{target.get('devNickname') or target.get('devName')}' "
        f"from {recipient.get('account')}? [y/N]: "
    ).strip()
    if confirm.lower() != "y":
        print("Aborted.")
        return 0

    if dry_run:
        print("[dry-run] Would call POST /v1/device/bind/remove (no changes made).")
        return 0

    _api_post(
        base_url,
        primary._token or "",
        "/v1/device/bind/remove",
        params={
            "bindUserId": recipient["bindUserId"],
            "deviceId": target["devId"],
        },
    )
    print("Revoked successfully.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Share any or all Jackery devices with a secondary account."
    )
    parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help=f"Jackery regional API base URL (default: {DEFAULT_BASE_URL})",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Preview actions without modifying shares"
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--list", action="store_true", help="List devices and shared users")
    group.add_argument("--revoke", action="store_true", help="Revoke a shared device")
    args = parser.parse_args()

    if args.list:
        return cmd_list(args.base_url)
    if args.revoke:
        return cmd_revoke(args.base_url, args.dry_run)
    return cmd_share(args.base_url, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
