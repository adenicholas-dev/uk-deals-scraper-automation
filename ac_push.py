#!/usr/bin/env python3
"""
ActiveCampaign Push Script
===========================
Reads top deals from the bank and pushes them to all AC contacts.

How it works:
  1. Fetch all contacts from AC
  2. For each category, pick top 5 deals + top 1 Amazon deal
  3. Format each deal as an HTML block
  4. Update every contact's custom fields via AC API v3

Usage:
    python ac_push.py              # push to all contacts
    python ac_push.py --dry-run    # preview HTML without pushing
    python ac_push.py --test-email you@example.com  # push to one contact only
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime

try:
    import requests
except ImportError:
    sys.exit("ERROR: pip install requests")

# Explicit .env loader -- works even without python-dotenv installed
from pathlib import Path as _Path
import os as _os
_env_path = _Path(__file__).parent / ".env"
if _env_path.exists():
    with open(_env_path) as _f:
        for _line in _f:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _, _v = _line.partition("=")
                _os.environ.setdefault(_k.strip(), _v.strip())

from deals_bank import DealsBank, AC_FIELDS

# ---------------------------------------------------------------------------
# AC credentials -- set in .env or as env vars
# ---------------------------------------------------------------------------
AC_API_URL = os.environ.get("AC_API_URL")
AC_API_KEY = os.environ.get("AC_API_KEY", "")

CATEGORIES = ["electrics", "toys", "home_appliances", "home_kitchen"]

CATEGORY_LABELS = {
    "electrics":      "Electronics",
    "toys":           "Toys",
    "home_appliances": "Home Appliances",
    "home_kitchen":   "Home & Kitchen",
}


# ---------------------------------------------------------------------------
# HTML formatter -- one deal → one HTML block for a Text Area field
# ---------------------------------------------------------------------------
def format_deal_html(deal, is_amazon: bool = False) -> str:
    """
    Format a single deal using the official SeeItKeepIt email card template.
    Regular deals: orange CTA button (#F06C2C)
    Amazon deals:  blue CTA button  (#21508F)
    """
    title  = deal["title"] or ""
    now    = float(deal["now_price"] or 0)
    was    = float(deal["was_price"] or 0)
    disc   = float(deal["discount_pct"] or 0)
    url    = deal["url"] or "#"
    img    = deal["image_url"] or ""
    # Skip relative URLs — they won't render in email clients
    if img and not img.startswith("http"):
        img = ""
    saving = float(deal["saving"] or 0)

    if len(title) > 80:
        title = title[:77] + "..."

    btn_color   = "#21508F" if is_amazon else "#F06C2C"
    border_color = "#21508F" if is_amazon else "#F06C2C"

    img_block = (
        f'<img src="{img}" alt="{title}" ' 
        f'style="width:100%;height:200px;object-fit:contain;object-position:center;' 
        f'display:block;background:#f9f9f9;padding:12px;">'
    ) if img else ""

    was_html = (
        f'<span style="text-decoration:line-through;color:#999;">£{was:.2f}</span>'
    ) if was and was > now else ""

    return (
        f'<div style="background:#ffffff;border-radius:10px;' 
        f'border-right:4px solid {border_color};' 
        f'margin:12px 0;overflow:hidden;font-family:Arial,sans-serif;">' 
        f'{img_block}' 
        f'<div style="width:100%;display:block;line-height:0;font-size:0;">' 
        f'<img src="https://seeitkeepit.com/wp-content/uploads/2026/03/seeitkeepit-email-card-banner-4.png" ' 
        f'alt="" style="width:100%;display:block;"></div>' 
        f'<div style="padding:16px 24px 20px;">' 
        f'<span style="display:inline-block;font-size:11px;font-weight:800;color:#ffffff;' 
        f'background:#e53e3e;padding:4px 10px;border-radius:20px;' 
        f'text-transform:uppercase;letter-spacing:0.5px;margin-bottom:10px;">' 
        f'🔥 {disc:.0f}% Off</span>' 
        f'<h3 style="font-size:20px;font-weight:700;color:#1a1a1a;' 
        f'line-height:1.3;margin:0 0 10px;">{title}</h3>' 
        f'<div style="font-size:15px;color:#666;margin:0 0 16px;">' 
        f'{was_html}' 
        f'<span style="font-size:22px;font-weight:800;color:#e53e3e;margin-left:6px;">£{now:.2f}</span>' 
        f'</div>' 
        f'<table border="0" cellpadding="0" cellspacing="0" width="100%"><tr><td>' 
        f'<a href="{url}" target="_blank" ' 
        f'style="display:inline-block;background:{btn_color};color:#ffffff;' 
        f'font-family:Arial,sans-serif;font-size:14px;font-weight:800;' 
        f'text-decoration:none;padding:10px 20px;border-radius:8px;' 
        f'letter-spacing:0.5px;">See Deal Details →</a>' 
        f'</td></tr></table>' 
        f'</div></div>'
    )


def format_empty_html(category_label: str) -> str:
    """Return empty string when no deal available — field stays blank in email."""
    return ""


# ---------------------------------------------------------------------------
# AC API helpers
# ---------------------------------------------------------------------------
def _headers() -> dict:
    return {
        "Api-Token": AC_API_KEY,
        "Content-Type": "application/json",
    }


def get_all_contacts() -> list[dict]:
    """Fetch all contacts from AC."""
    contacts = []
    offset   = 0
    limit    = 100

    while True:
        r = requests.get(
            f"{AC_API_URL}/api/3/contacts",
            headers=_headers(),
            params={"limit": limit, "offset": offset},
            timeout=30,
        )
        if not r.ok:
            print(f"  [AC] Error fetching contacts: {r.status_code} {r.text[:200]}")
            break

        data  = r.json()
        batch = data.get("contacts", [])
        contacts.extend(batch)

        if len(batch) < limit:
            break
        offset += limit

    print(f"  [AC] Found {len(contacts)} contact(s)")
    return contacts


def get_field_ids() -> dict[str, int]:
    """
    Fetch all custom fields from AC and return a map of
    personalization_tag → field_id.
    We need the integer field IDs to update field values.
    """
    r = requests.get(
        f"{AC_API_URL}/api/3/fields",
        headers=_headers(),
        params={"limit": 100},
        timeout=30,
    )
    if not r.ok:
        print(f"  [AC] Error fetching fields: {r.status_code}")
        return {}

    fields   = r.json().get("fields", [])
    field_map = {}
    for f in fields:
        tag = f.get("perstag", "")          # e.g. "1_DEAL_1"
        fid = f.get("id")
        if tag and fid:
            # AC stores the tag without % signs in the API response
            field_map[f"%{tag}%"] = int(fid)

    print(f"  [AC] Found {len(field_map)} custom field(s)")
    return field_map


def update_contact_field(contact_id: int, field_id: int, value: str) -> bool:
    """Update a single custom field for a contact."""
    payload = {
        "fieldValue": {
            "contact": contact_id,
            "field":   field_id,
            "value":   value,
        }
    }
    r = requests.post(
        f"{AC_API_URL}/api/3/fieldValues",
        headers=_headers(),
        json=payload,
        timeout=30,
    )
    return r.ok


# ---------------------------------------------------------------------------
# Main push logic
# ---------------------------------------------------------------------------
def build_deal_payload(bank: DealsBank) -> dict[str, str]:
    """
    Build the full payload: {personalization_tag: html_content}
    for all 24 fields across all 4 categories.
    """
    payload = {}

    for cat in CATEGORIES:
        label       = CATEGORY_LABELS[cat]
        fields      = AC_FIELDS[cat]

        # Top 5 non-Amazon deals
        top_deals   = bank.get_best_deals(cat, limit=5, amazon_only=False)  # value-scored
        # Top 1 Amazon deal
        amazon_deal = bank.get_top_deals(cat, limit=1, amazon_only=True)

        # Fill deal slots 1-5
        for slot in range(1, 6):
            tag = fields[slot]
            if slot <= len(top_deals):
                payload[tag] = format_deal_html(top_deals[slot - 1], is_amazon=False)
            else:
                payload[tag] = format_empty_html(label)

        # Amazon slot
        amazon_tag = fields["amazon"]
        if amazon_deal:
            payload[amazon_tag] = format_deal_html(amazon_deal[0], is_amazon=True)
        else:
            payload[amazon_tag] = format_empty_html(f"{label} Amazon")

    return payload


def push_to_ac(dry_run: bool = False, test_email: str = "") -> None:
    print(f"\n{'='*60}")
    print(f"  ActiveCampaign Push  --  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*60}")

    if not AC_API_KEY:
        sys.exit("ERROR: AC_API_KEY not set. Add to .env file.")

    bank = DealsBank()
    bank.stats()

    # Build the HTML payload for all 24 fields
    print("\n  Building deal payload...")
    payload = build_deal_payload(bank)
    print(f"  Built {len(payload)} field values")

    if dry_run:
        print("\n  [DRY RUN] Payload preview:\n")
        for tag, html in payload.items():
            print(f"  {tag}:")
            # Show just first 120 chars of HTML
            print(f"    {html[:120]}...")
            print()
        return

    # Get field IDs from AC
    print("\n  Fetching AC field IDs...")
    field_ids = get_field_ids()
    if not field_ids:
        sys.exit("ERROR: Could not fetch field IDs from AC.")

    # Get all contacts
    print("\n  Fetching AC contacts...")
    contacts = get_all_contacts()
    if not contacts:
        sys.exit("ERROR: No contacts found in AC.")

    # Filter to test email if specified
    if test_email:
        contacts = [c for c in contacts if c.get("email", "").lower() == test_email.lower()]
        if not contacts:
            sys.exit(f"ERROR: No contact found with email {test_email}")
        print(f"  Test mode -- pushing to {test_email} only")

    # Push to each contact
    print(f"\n  Pushing to {len(contacts)} contact(s)...")
    total_updates = 0
    total_errors  = 0

    for contact in contacts:
        contact_id    = int(contact["id"])
        contact_email = contact.get("email", "")
        print(f"\n  Contact: {contact_email} (id={contact_id})")

        for tag, html_value in payload.items():
            field_id = field_ids.get(tag)
            if not field_id:
                print(f"    [WARN] Field ID not found for tag {tag} -- skipping")
                continue

            ok = update_contact_field(contact_id, field_id, html_value)
            if ok:
                total_updates += 1
            else:
                total_errors += 1
                print(f"    [ERROR] Failed to update {tag}")

            time.sleep(0.1)   # small delay to avoid rate limiting

    print(f"\n{'='*60}")
    print(f"  Done. {total_updates} fields updated | {total_errors} errors")
    print(f"  Pushed at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*60}\n")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="Push deals to ActiveCampaign")
    ap.add_argument("--dry-run",    action="store_true",
                    help="Preview HTML output without pushing to AC")
    ap.add_argument("--test-email", default="",
                    help="Push to one specific contact email only")
    args = ap.parse_args()

    push_to_ac(dry_run=args.dry_run, test_email=args.test_email)


if __name__ == "__main__":
    main()