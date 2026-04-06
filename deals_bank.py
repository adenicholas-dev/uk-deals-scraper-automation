#!/usr/bin/env python3
"""
Deals Bank  --  Central SQLite store for all 22 scrapers
"""

import sqlite3
import json
from datetime import datetime
from pathlib import Path
from typing import Optional

DB_PATH = Path(__file__).parent / "deals_bank.db"

CATEGORY_MAP: dict[str, str] = {
    # ---- ELECTRICS ---------------------------------------------------------
    # Standard scraper labels
    "Televisions":                      "electrics",
    "TVs":                              "electrics",
    "Laptops":                          "electrics",
    "Gaming Laptops":                   "electrics",
    "Monitors":                         "electrics",
    "Computer Monitors":                "electrics",
    "Gaming Monitors":                  "electrics",
    "Mobile Phones":                    "electrics",
    "Mobile Phones (SIM-Free)":         "electrics",
    "Smartphones":                      "electrics",
    "Tablets":                          "electrics",
    "Headphones":                       "electrics",
    "Headphones & Earphones":           "electrics",
    "Audio":                            "electrics",
    "Home Speakers & Audio":            "electrics",
    "Home Speakers":                    "electrics",
    "Smart Speakers":                   "electrics",
    "Smart Home":                       "electrics",
    "Projectors":                       "electrics",
    "Digital Cameras":                  "electrics",
    "Action Cameras":                   "electrics",
    "Security Cameras":                 "electrics",
    "Desktop Computers":                "electrics",
    "Desktops":                         "electrics",
    "Printers":                         "electrics",
    "Gaming Consoles":                  "electrics",
    "Gaming Headsets":                  "electrics",
    "Gaming":                           "electrics",
    "Gaming Desktops":                  "electrics",
    "Gaming Desktop":                   "electrics",
    "Smart TVs":                        "electrics",
    "Smart TV":                         "electrics",
    "Sound Bars":                       "electrics",
    "Top 100 Deals":                    "electrics",
    "Amazon Devices Deals":             "electrics",
    # Tesco
    "tvs":                              "electrics",
    "audio":                            "electrics",
    "electronics":                      "electrics",
    "computers-tablets":                "electrics",
    # Selfridges
    "technology":                       "electrics",
    # Box
    "processors":                       "electrics",
    "all_deals":                        "electrics",
    "monitors":                         "electrics",
    "gaming":                           "electrics",
    "desktop_computers":                "electrics",
    "laptops":                          "electrics",
    # Ebuyer
    "televisions":                      "electrics",
    "headphones":                       "electrics",
    "tv_audio":                         "electrics",
    "computing":                        "electrics",
    "smart_watches":                    "electrics",
    "smart_tech":                       "electrics",
    "vr":                               "electrics",
    # Very category values (hyphenated keys used as category field)
    "mobile-phones":                    "electrics",
    "cameras":                          "electrics",
    "storage":                          "electrics",
    "gaming-accessories":               "electrics",
    # Harrods category values
    "tablets":                          "electrics",
    "computers":                        "electrics",
    "fitness-tracker":                  "electrics",
    # Appliance Direct category values
    "smartphones":                      "electrics",
    "sale_tvs":                         "electrics",
    # Maplin
    "tech-kits":                        "electrics",
    "photo-video":                      "electrics",
    "networking":                       "electrics",
    "all-computing-mobile-accessories": "electrics",
    "all-tv-audio-stage-tech":          "electrics",
    "pc-laptop-accessories":            "electrics",
    # Currys category values
    "desktop-pcs":                      "electrics",
    "printers":                         "electrics",
    "soundbars":                        "electrics",
    "speakers":                         "electrics",
    "smart-speakers":                   "electrics",
    "smart-watches":                    "electrics",
    "ai-glasses":                       "electrics",
    "smart-home":                       "electrics",
    "drones":                           "electrics",
    "gaming-consoles":                  "electrics",
    "gaming-laptops":                   "electrics",
    "gaming-desktops":                  "electrics",
    "gaming-monitors":                  "electrics",
    "gaming-chairs":                    "electrics",
    "electric-scooters":                "electrics",
    "electric-bikes":                   "electrics",
    "hoverboards":                      "electrics",
    # GAME category values
    "ps5":                              "electrics",
    "vr2":                              "electrics",
    "gaming-pcs":                       "electrics",
    "gaming-desks":                     "electrics",
    "microphones":                      "electrics",
    "mobiles":                          "electrics",
    # Richersounds category values
    "projectors":                       "electrics",
    "hi-fi":                            "electrics",
    "blu-ray":                          "electrics",
    "multiroom":                        "electrics",
    "turntables":                       "electrics",
    "amplifiers":                       "electrics",
    "cd-players":                       "electrics",
    "portable-audio":                   "electrics",
    # Costco category values
    "computers_laptops":                "electrics",
    "televisions_video":                "electrics",
    "tablets_ereaders":                 "electrics",
    "cameras_camcorders":               "electrics",
    # Argos source/category values
    "Electronics":                      "electrics",
    "Phones":                           "electrics",
    "TV & Home Cinema":                 "electrics",
    "Cameras":                          "electrics",
    "Computers":                        "electrics",
    "Tablets & eReaders":               "electrics",
    "Smart Tech":                       "electrics",
    "Toys":                             "toys",
    "Baby & Nursery":                   "toys",
    "Games & Puzzles":                  "toys",
    # Euronics category values (underscore format)
    "vacuum_cleaners":                  "home_kitchen",
    "coffee_machines":                  "home_kitchen",
    "microwaves":                                  "home_appliances",
    "small_appliances":                 "home_kitchen",
    "washing_machines":                 "home_appliances",
    "tumble_dryers":                    "home_appliances",
    "fridge_freezers":                  "home_appliances",
    "dishwashers":                      "home_appliances",
    "range_cookers":                    "home_appliances",
    "ovens":                                       "home_appliances",
    # Littlewoods category values (underscore format, same as Euronics)
    "cookers":                          "home_appliances",
    "phones":                           "electrics",
    "toys":                             "toys",
    "garden_furniture":                 "home_kitchen",
    # John Lewis category values
    "soundbars-bluray":                 "electrics",
    "speakers-radios":                  "electrics",

    # ---- HOME APPLIANCES ---------------------------------------------------
    "Washing Machines":                 "home_appliances",
    "Integrated Washing Machines":      "home_appliances",
    "Tumble Dryers":                    "home_appliances",
    "Washer Dryers":                    "home_appliances",
    "Integrated Washer Dryers":         "home_appliances",
    "Fridge Freezers":                  "home_appliances",
    "American Fridge Freezers":         "home_appliances",
    "Fridges":                          "home_appliances",
    "Freezers":                         "home_appliances",
    "Dishwashers":                      "home_appliances",
    "Laundry Appliances":               "home_appliances",
    "Range Cookers":                    "home_appliances",
    "Ovens":                            "home_appliances",
    "Microwaves":                       "home_appliances",
    "Air Fryers":                       "home_appliances",
    # Currys/JL appliance category values (lowercase hyphenated)
    "washing-machines":                 "home_appliances",
    "tumble-dryers":                    "home_appliances",
    "fridge-freezers":                  "home_appliances",
    "air-fryers":                       "home_appliances",
    "laundry":                          "home_appliances",
    "cooking":                          "home_appliances",
    # Appliance Direct category values (underscore format)
    "fans_air_circulators":             "home_appliances",
    "air_conditioners":                 "home_appliances",
    "dehumidifiers":                    "home_appliances",
    "commercial_refrigeration":         "home_appliances",
    "commercial_laundry":               "home_appliances",

    # ---- HOME & KITCHEN ----------------------------------------------------
    "Vacuum Cleaners":                  "home_kitchen",
    "Coffee Machines":                  "home_kitchen",
    "Small Appliances":                 "home_kitchen",
    "Kitchen":                          "home_kitchen",
    "Home & Kitchen":                   "home_kitchen",
    "Food Preparation":                 "home_kitchen",
    "Kettles & Toasters":               "home_kitchen",
    # Currys/JL kitchen category values
    "vacuum-cleaners":                  "home_kitchen",
    "coffee-machines":                  "home_kitchen",
    "power-tools":                      "home_kitchen",
    "garden-tools":                     "home_kitchen",
    "lawn-mowers":                      "home_kitchen",
    "pressure-washers":                 "home_kitchen",
    # Harrods kitchen category values
    "food-processors":                  "home_kitchen",
    "blenders":                         "home_kitchen",
    "toasters":                         "home_kitchen",
    # Appliance Direct kitchen values
    "small_cooking_appliances":         "home_kitchen",
    # "deals": removed — too generic, maps wrong products into home_kitchen

    # ---- TOYS --------------------------------------------------------------
    "Games":                            "toys",
    "Gaming Games":                     "toys",
    # Ebuyer
    "games":                            "toys",
    "lego":                             "toys",
    "retro_gaming":                     "toys",
    "collectibles":                     "toys",
    "toys-games":                       "toys",
    "toys-collectibles":                "toys",
    "toys-construction-toys":           "toys",
    "toys-interactive-toys":            "toys",
    "toys-cars-and-vehicles":           "toys",
    # Littlewoods toy category group_ids (verified Feb 2026)
    "toys-games":                       "toys",
    "toys-construction-toys":           "toys",
    "toys-interactive-toys":            "toys",
}

AC_FIELDS: dict[str, dict] = {
    "electrics": {
        1: "%1_DEAL_1%", 2: "%1_DEAL_2%", 3: "%1_DEAL_3%",
        4: "%1_DEAL_4%", 5: "%1_DEAL_5%", "amazon": "%1_DEAL_AMAZON%",
    },
    "toys": {
        1: "%2_DEAL_1%", 2: "%2_DEAL_2%", 3: "%2_DEAL_3%",
        4: "%2_DEAL_4%", 5: "%2_DEAL_5%", "amazon": "%2_DEAL_AMAZON%",
    },
    "home_kitchen": {
        1: "%3_DEAL_1%", 2: "%3_DEAL_2%", 3: "%3_DEAL_3%",
        4: "%3_DEAL_4%", 5: "%3_DEAL_5%", "amazon": "%3_DEAL_AMAZON%",
    },
    "home_appliances": {
        1: "%4_DEAL_1%", 2: "%4_DEAL_2%", 3: "%4_DEAL_3%",
        4: "%4_DEAL_4%", 5: "%4_DEAL_5%", "amazon": "%4_DEAL_AMAZON%",
    },
}


# ── Central title filter — blocks junk from ALL scrapers ──────────────────────
# Any deal whose title contains one of these phrases (case-insensitive) is
# rejected at insert time, regardless of which scraper sent it.
JUNK_TITLE_KEYWORDS: list[str] = [
    # Monitor accessories
    "monitor arm", "monitor mount", "monitor stand", "desk mount", "desk arm",

    # USB peripherals & hubs
    "usb hub", "usb-c hub", "usb type-c hub", "multiport hub",
    "usb adapter", "usb-c adapter", "usb to dvi", "usb to hdmi",
    "dvi adapter", "vga adapter", "hdmi adapter", "hdmi dongle",
    "adapter converter", "to dvi", "to vga", "to hdmi adapter",
    "usb-c adapter", "type-c adapter", "usbc adapter",
    "port expander", "usb splitter", "kvm switch",

    # Chargers & cables
    "fast charger", "pd charger", "usb charger", "wall charger", "car charger",
    "charging cable", "usb cable", "hdmi cable", "braided cable",
    "lightning cable", "usb-c cable",

    # Surge protectors & power
    "surge protector", "power strip", "extension lead", "extension cord",
    "multi-plug", "plug adapter", "travel adapter",

    # Table/furniture covers
    "table cover", "desk cover", "game table cover",

    # Other small accessories
    "screen protector", "tempered glass", "phone case", "tablet case",
    "laptop sleeve", "laptop bag", "carrying case",
    "keyboard cover", "keyboard skin",
    "controller skin", "console skin",
    "watch strap", "watch band",
    "stylus pen", "replacement stylus",
    "memory card", "sd card", "micro sd",
    "cable management",
]

def _is_junk_title(title: str) -> bool:
    """Return True if the deal title matches any known junk/accessory keyword."""
    t = title.lower()
    return any(kw in t for kw in JUNK_TITLE_KEYWORDS)


class DealsBank:

    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS deals (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    category     TEXT NOT NULL,
                    is_amazon    INTEGER NOT NULL DEFAULT 0,
                    source       TEXT,
                    title        TEXT NOT NULL,
                    now_price    REAL,
                    was_price    REAL,
                    saving       REAL,
                    discount_pct REAL,
                    url          TEXT,
                    image_url    TEXT,
                    currency     TEXT DEFAULT 'GBP',
                    scraped_at   TEXT,
                    inserted_at  TEXT NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_category ON deals(category)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_discount ON deals(discount_pct)")
            conn.commit()

    def wipe(self):
        with self._conn() as conn:
            conn.execute("DELETE FROM deals")
            conn.commit()
        print(f"[Bank] Wiped all deals.")

    def insert_deals(self, deals: list[dict], is_amazon: bool = False,
                     category_override: Optional[str] = None):
        inserted = skipped = 0
        with self._conn() as conn:
            for d in deals:
                # Source: try 'source' first, fall back to 'category' or 'collection'
                source = str(d.get("source") or d.get("category") or
                             d.get("collection") or "").strip()
                category = category_override or CATEGORY_MAP.get(source, "")
                if not category:
                    skipped += 1
                    if skipped <= 3:   # show first 3 unknown values to aid debugging
                        print(f"    [Bank] Unknown category: '{source}' (title: {str(d.get('title',''))[:40]})")
                    continue

                def _f(val):
                    try:
                        return float(val) if val not in (None, "", "None", "nan") else 0.0
                    except (ValueError, TypeError):
                        return 0.0

                now_price = _f(d.get("now_price") or d.get("current_price") or d.get("our_price") or d.get("final_price") or d.get("sale_price") or 0)
                was_price = _f(d.get("was_price") or d.get("original_price") or
                               d.get("previous_price") or d.get("rrp_price") or
                               d.get("full_price") or d.get("shelf_price") or
                               d.get("rrp") or 0)
                saving    = _f(d.get("saving") or d.get("savings") or d.get("save_amount") or
                               (was_price - now_price if was_price > now_price else 0))
                disc      = _f(d.get("discount_pct") or d.get("discount_percent") or
                               d.get("discount") or 0)
                title     = str(d.get("title") or d.get("name") or "").strip()
                url       = str(d.get("url") or "").strip()
                image_url = str(d.get("image_url") or d.get("image") or "").strip()
                # Drop relative URLs — they won't render in emails
                if image_url and not image_url.startswith("http"):
                    image_url = ""

                if not title or not now_price:
                    skipped += 1
                    continue

                if _is_junk_title(title):
                    skipped += 1
                    continue

                conn.execute("""
                    INSERT INTO deals
                    (category, is_amazon, source, title, now_price, was_price,
                     saving, discount_pct, url, image_url, currency,
                     scraped_at, inserted_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    category,
                    1 if is_amazon else 0,
                    source,
                    title,
                    float(now_price),
                    float(was_price),
                    float(saving),
                    float(disc),
                    url,
                    image_url,
                    d.get("currency", "GBP"),
                    d.get("scraped_at", ""),
                    datetime.now().isoformat(),
                ))
                inserted += 1
            conn.commit()

        print(f"[Bank] Inserted {inserted} deals | Skipped {skipped} (unknown category)")
        return inserted

    def get_top_deals(self, category: str, limit: int = 5,
                      amazon_only: bool = False) -> list[sqlite3.Row]:
        with self._conn() as conn:
            if amazon_only:
                rows = conn.execute("""
                    SELECT * FROM deals
                    WHERE category = ? AND is_amazon = 1
                    ORDER BY discount_pct DESC, saving DESC
                    LIMIT ?
                """, (category, limit)).fetchall()
            else:
                rows = conn.execute("""
                    SELECT * FROM deals
                    WHERE category = ? AND is_amazon = 0
                    ORDER BY discount_pct DESC, saving DESC
                    LIMIT ?
                """, (category, limit)).fetchall()
        return rows


    # ------------------------------------------------------------------
    # Deduplication — remove same product duplicates, keep best value
    # ------------------------------------------------------------------

    @staticmethod
    def _normalise_title(title: str) -> str:
        """Normalise title for comparison — strip noise, keep key words"""
        import re
        t = title.lower()
        t = re.sub(r'\[.*?\]|\(.*?\)', '', t)   # remove bracketed text
        t = re.sub(r'["\']', '', t)                 # remove quotes
        for word in ['the','with','and','for','in','a','an',
                     'cordless','wireless','smart','absolute','detect']:
            t = re.sub(rf'\b{word}\b', ' ', t)
        t = re.sub(r'\s+', ' ', t).strip()
        return t

    @staticmethod
    def _extract_numbers(title: str) -> set:
        """Extract meaningful numbers — catches size/model/series differences.
        Strips country suffixes (GB/EU/UK) and sub-model codes (S100, X300)
        so TE651209GB == TE651209 and S100 variant == base model."""
        import re
        t = title
        # Remove country/region suffixes: TE651209GB → TE651209
        t = re.sub(r'(?<=[A-Z0-9])(GB|EU|UK|US|DE|FR|AU)\b', '', t, flags=re.IGNORECASE)
        # Remove standalone sub-model codes like S100, X300, Z50 (1-2 letters + 2-3 digits)
        t = re.sub(r'\b[A-Z]{1,2}\d{2,3}\b', '', t)
        return set(re.findall(r'\d+', t))

    @staticmethod
    def _extract_brand(title: str) -> str:
        return title.strip().split()[0].lower() if title.strip() else ""

    def _title_similarity(self, a: str, b: str) -> float:
        """
        Returns similarity score 0-1 between two product titles.
        Rules:
          - Different first word (brand) → 0.0
          - Any number differs → 0.0  (catches XM4 vs XM5, 55" vs 65", Series 9 vs 10)
          - Otherwise → SequenceMatcher ratio
        """
        from difflib import SequenceMatcher
        if self._extract_brand(a) != self._extract_brand(b):
            return 0.0
        nums_a = self._extract_numbers(a)
        nums_b = self._extract_numbers(b)
        if nums_a and nums_b and nums_a != nums_b:
            return 0.0
        return SequenceMatcher(
            None,
            self._normalise_title(a),
            self._normalise_title(b)
        ).ratio()


    def clean_miscategorised(self):
        """
        Fix deals that landed in wrong categories from source='deals'
        (Overclockers/OcUK catch-all category).
        - Moves genuine appliances to home_appliances
        - Deletes remaining PC components from home_kitchen
        """
        moved = removed = 0
        with self._conn() as conn:
            # Move genuine appliances to correct category
            appliance_kws = [
                'washing machine', 'dishwasher', 'fridge', 'freezer',
                'oven', 'cooker', 'dryer', 'tumble'
            ]
            for kw in appliance_kws:
                r = conn.execute("""
                    UPDATE deals SET category = 'home_appliances'
                    WHERE category = 'home_kitchen' AND source = 'deals'
                    AND LOWER(title) LIKE ?
                """, (f'%{kw}%',))
                moved += r.rowcount

            # Delete remaining source='deals' from home_kitchen
            # These are PC components already covered by proper scrapers
            r = conn.execute("""
                DELETE FROM deals
                WHERE category = 'home_kitchen' AND source = 'deals'
            """)
            removed = r.rowcount
            conn.commit()

        if moved:
            print(f"  [Clean] Moved {moved} appliance items → home_appliances")
        if removed:
            print(f"  [Clean] Removed {removed} PC components from home_kitchen")
        if not moved and not removed:
            print(f"  [Clean] Nothing to clean")
        return removed

    def deduplicate(self, threshold: float = 0.78) -> int:
        """
        Remove duplicate products across sites.
        For each group of matching titles, keep the best value deal
        (scored by discount_pct, saving and was_price combined).
        Returns number of duplicates removed.
        """
        removed = 0
        with self._conn() as conn:
            for cat in ["electrics", "toys", "home_appliances", "home_kitchen"]:
                rows = conn.execute("""
                    SELECT id, title, now_price, was_price, saving, discount_pct, source
                    FROM deals WHERE category = ?
                    ORDER BY id
                """, (cat,)).fetchall()

                if len(rows) < 2:
                    continue

                to_delete = set()

                for i in range(len(rows)):
                    if rows[i]["id"] in to_delete:
                        continue
                    group = [rows[i]]

                    for j in range(i + 1, len(rows)):
                        if rows[j]["id"] in to_delete:
                            continue
                        score = self._title_similarity(
                            rows[i]["title"], rows[j]["title"]
                        )
                        if score >= threshold:
                            group.append(rows[j])

                    if len(group) > 1:
                        # Score each deal: weight discount%, saving, original price
                        def value_score(r):
                            disc    = float(r["discount_pct"] or 0)
                            saving  = float(r["saving"] or 0)
                            was     = float(r["was_price"] or 0)
                            # Normalise: disc% (40%) + saving£ (40%) + was_price (20%)
                            # saving and was_price scaled to 0-100 range assuming max £1000
                            return (disc * 0.4) + (min(saving, 1000) / 10 * 0.4) + (min(was, 1000) / 10 * 0.2)

                        best = max(group, key=value_score)
                        for r in group:
                            if r["id"] != best["id"]:
                                to_delete.add(r["id"])

                if to_delete:
                    conn.execute(
                        f"DELETE FROM deals WHERE id IN ({','.join('?' * len(to_delete))})",
                        list(to_delete)
                    )
                    conn.commit()
                    removed += len(to_delete)
                    print(f"  [Dedup] {cat}: removed {len(to_delete)} duplicates")

        print(f"[Dedup] Total removed: {removed} duplicates")
        return removed

    # ------------------------------------------------------------------
    # Best value deals — scoring formula for top 5 sent to AC/Slack
    # ------------------------------------------------------------------

    def get_best_deals(self, category: str, limit: int = 5,
                       amazon_only: bool = False) -> list:
        """
        Returns top deals by best VALUE score:
          40% discount_pct + 40% actual £saving + 20% original price
        This ensures high-value products with good discounts rank above
        cheap items with high % discounts.
        """
        with self._conn() as conn:
            amazon_filter = "AND is_amazon = 1" if amazon_only else "AND is_amazon = 0"
            rows = conn.execute(f"""
                SELECT *,
                    (discount_pct * 0.4)
                    + (MIN(saving, 1000) / 10.0 * 0.4)
                    + (MIN(was_price, 1000) / 10.0 * 0.2) AS value_score
                FROM deals
                WHERE category = ? {amazon_filter}
                  AND discount_pct > 0
                  AND saving > 0
                  AND was_price > 0
                ORDER BY value_score DESC
                LIMIT ?
            """, (category, limit)).fetchall()
        return rows

    def stats(self):
        with self._conn() as conn:
            total = conn.execute("SELECT COUNT(*) FROM deals").fetchone()[0]
            print(f"\n[Bank] Total deals: {total}")
            for cat in ["electrics", "toys", "home_appliances", "home_kitchen"]:
                n     = conn.execute("SELECT COUNT(*) FROM deals WHERE category=?", (cat,)).fetchone()[0]
                n_amz = conn.execute("SELECT COUNT(*) FROM deals WHERE category=? AND is_amazon=1", (cat,)).fetchone()[0]
                print(f"  {cat:<20} {n:>4} deals  ({n_amz} Amazon)")


if __name__ == "__main__":
    bank = DealsBank()
    bank.stats()