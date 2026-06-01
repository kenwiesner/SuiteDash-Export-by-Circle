#!/usr/bin/env python3
"""Export SuiteDash clients into one CSV per Circle."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


DEFAULT_BASE_URL = "https://app.suitedash.com/secure-api"
DEFAULT_FIELDS = [
    "uid",
    "role",
    "first_name",
    "last_name",
    "email",
    "phone",
    "work_email",
    "home_email",
    "title",
    "companies",
    "circles",
    "tags",
    "created",
]


def parse_args() -> argparse.Namespace:
    load_env_file(Path(".env"))
    parser = argparse.ArgumentParser(
        description="Fetch SuiteDash contacts, keep Clients, and write one CSV per Circle."
    )
    parser.add_argument(
        "--output-dir",
        default="exports",
        help="Directory where circle CSV files will be written. Default: exports",
    )
    parser.add_argument(
        "--base-url",
        default=os.getenv("SUITEDASH_BASE_URL", DEFAULT_BASE_URL),
        help=f"SuiteDash Secure API base URL. Default: {DEFAULT_BASE_URL}",
    )
    parser.add_argument(
        "--public-id",
        default=os.getenv("SUITEDASH_PUBLIC_ID"),
        help="SuiteDash Secure API Public ID. Can also use SUITEDASH_PUBLIC_ID.",
    )
    parser.add_argument(
        "--secret-key",
        default=os.getenv("SUITEDASH_SECRET_KEY"),
        help="SuiteDash Secure API Secret Key. Can also use SUITEDASH_SECRET_KEY.",
    )
    parser.add_argument(
        "--include-uncircled",
        action="store_true",
        help="Write clients without circles to Unassigned.csv.",
    )
    parser.add_argument(
        "--fields",
        default=",".join(DEFAULT_FIELDS),
        help="Comma-separated contact fields to include in each CSV.",
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=0.0,
        help="Seconds to pause between paginated API requests.",
    )
    return parser.parse_args()


def load_env_file(path: Path) -> None:
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"'")
        if key and key not in os.environ:
            os.environ[key] = value


def request_json(
    base_url: str,
    path: str,
    public_id: str,
    secret_key: str,
    params: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    url = f"{base_url.rstrip('/')}/{path.lstrip('/')}"
    if params:
        url = f"{url}?{urlencode(params)}"

    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "X-Public-ID": public_id.strip(),
            "X-Secret-Key": secret_key.strip(),
        },
    )

    try:
        with urlopen(request, timeout=60) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        if exc.code == 401:
            raise RuntimeError(
                "SuiteDash rejected the API credentials. Check that SUITEDASH_PUBLIC_ID "
                "and SUITEDASH_SECRET_KEY exactly match the values from SuiteDash "
                "Integrations > Secure API."
            ) from exc
        raise RuntimeError(f"SuiteDash API returned HTTP {exc.code}: {body}") from exc
    except URLError as exc:
        raise RuntimeError(f"Could not reach SuiteDash API: {exc.reason}") from exc


def fetch_all_contacts(args: argparse.Namespace) -> List[Dict[str, Any]]:
    contacts: List[Dict[str, Any]] = []
    page = 1

    while True:
        payload = request_json(
            args.base_url,
            "/contacts",
            args.public_id,
            args.secret_key,
            {"page": page, "orderBy": "name"},
        )
        page_contacts = payload.get("data") or []
        if not isinstance(page_contacts, list):
            raise RuntimeError("SuiteDash API response did not contain a contact list in data.")

        contacts.extend(page_contacts)
        pagination = (payload.get("meta") or {}).get("pagination") or {}

        if not should_fetch_next_page(page, page_contacts, pagination):
            break

        page += 1
        if args.sleep:
            time.sleep(args.sleep)

    return contacts


def should_fetch_next_page(
    page: int, page_contacts: List[Dict[str, Any]], pagination: Dict[str, Any]
) -> bool:
    if not page_contacts:
        return False

    last_page = first_int(
        pagination,
        "last_page",
        "lastPage",
        "total_pages",
        "totalPages",
        "pages",
        "page_count",
    )
    if last_page is not None:
        return page < last_page

    total = first_int(pagination, "total", "total_items", "totalItems", "count")
    per_page = first_int(pagination, "per_page", "perPage", "limit", "page_size", "pageSize")
    if total is not None and per_page:
        return page * per_page < total

    next_page = pagination.get("next") or pagination.get("next_page") or pagination.get("nextPage")
    if next_page:
        return True

    return False


def first_int(mapping: Dict[str, Any], *keys: str) -> Optional[int]:
    for key in keys:
        value = mapping.get(key)
        if value is None:
            continue
        try:
            return int(value)
        except (TypeError, ValueError):
            continue
    return None


def group_clients_by_circle(
    contacts: List[Dict[str, Any]], include_uncircled: bool
) -> Dict[str, List[Dict[str, Any]]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for contact in contacts:
        if str(contact.get("role", "")).lower() != "client":
            continue

        circles = contact.get("circles") or []
        if not circles and include_uncircled:
            circles = ["Unassigned"]

        for circle in circles:
            circle_name = named_value(circle)
            if circle_name:
                grouped[circle_name].append(contact)

    return dict(sorted(grouped.items(), key=lambda item: item[0].lower()))


def write_exports(
    grouped: Dict[str, List[Dict[str, Any]]], output_dir: Path, fields: List[str]
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    for circle, clients in grouped.items():
        file_path = output_dir / f"{safe_filename(circle)}.csv"
        with file_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            for client in clients:
                writer.writerow({field: csv_value(client.get(field)) for field in fields})


def csv_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return "; ".join(csv_value(item) for item in value)
    if isinstance(value, dict):
        if "name" in value:
            return csv_value(value["name"])
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def named_value(value: Any) -> str:
    if isinstance(value, dict):
        return csv_value(value.get("name") or value.get("title") or value.get("uid"))
    return csv_value(value)


def safe_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" ._")
    return cleaned or "Circle"


def main() -> int:
    args = parse_args()
    if args.public_id:
        args.public_id = args.public_id.strip()
    if args.secret_key:
        args.secret_key = args.secret_key.strip()

    if not args.public_id or not args.secret_key:
        print(
            "Missing credentials. Set SUITEDASH_PUBLIC_ID and SUITEDASH_SECRET_KEY, "
            "or pass --public-id and --secret-key.",
            file=sys.stderr,
        )
        return 2

    fields = [field.strip() for field in args.fields.split(",") if field.strip()]
    try:
        contacts = fetch_all_contacts(args)
        grouped = group_clients_by_circle(contacts, args.include_uncircled)
        write_exports(grouped, Path(args.output_dir), fields)
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1

    client_count = sum(len(clients) for clients in grouped.values())
    print(f"Fetched {len(contacts)} contacts.")
    print(f"Exported {client_count} circle memberships across {len(grouped)} circle CSV files.")
    print(f"Output directory: {Path(args.output_dir).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
