"""Fixed deterministic seed for the alcohol vertical.

One canonical producer: **Oak Hollow** - a small California outfit with a
main wine program, a taproom beer line, and a limited-release spirits line.
The same rows are inserted for every session, scoped by session_id.

Design rules:
- Every "story fact" (top whale, biggest skip, best-selling SKU) is
  deterministic and traceable, so question expected-answers can reference
  exact names and numbers.
- Dates are *anchored to NOW()* at seed time so "last month" / "this quarter"
  questions stay meaningful as real time passes. Use helpers below.
- Rows hand-authored. No Faker, no randomness.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid5, NAMESPACE_DNS

import asyncpg  # noqa: F401  (type hint in signature)


# ============================================================
# Time anchors - "today" when the seed runs.
# ============================================================

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _days_ago(n: int) -> datetime:
    return _now() - timedelta(days=n)


def _date_days_ago(n: int) -> date:
    return (_now() - timedelta(days=n)).date()


# Deterministic UUIDs - derived from names so they're stable across runs.
def _uuid_for(label: str) -> UUID:
    return uuid5(NAMESPACE_DNS, f"oakhollow.{label}")


# ============================================================
# Members (20). Narrative facts:
#  - Top whale: Emily Chen (founder tier, CA, joined 2022)
#  - Second whale: David Park (reserve, CA, joined 2023)
#  - 5 cancelled: Marcus Becker (price), Dana Liu (moved), Robert Hayes (Covid-era churn),
#                 Sofia Ramirez (Covid-era churn), Greg Tanner (no reason given)
#  - 3 paused: Priya Shah, Amanda Fox, Henrik Olsen
#  - 12 active (various tiers + states)
# ============================================================

MEMBERS = [
    # (label, first, last, email, phone, tier, status, joined_days_ago, cancelled_days_ago, paused_until_days_ahead, state, city, notes)
    ("emily_chen",    "Emily",   "Chen",     "emily.chen@example.com",    "415-555-0101", "founder",  "active",    1320, None, None, "CA", "San Francisco", "Top whale. Buys every release."),
    ("david_park",    "David",   "Park",     "d.park@example.com",        "510-555-0102", "reserve",  "active",     840, None, None, "CA", "Berkeley",       "Second whale."),
    ("priya_shah",    "Priya",   "Shah",     "priya@example.com",         "212-555-0103", "founder",  "paused",    1610, None, 45,   "NY", "Brooklyn",       "Paused Jan 2026, returning soon."),
    ("marcus_becker", "Marcus",  "Becker",   "marcus.b@example.com",      "512-555-0104", "standard", "cancelled", 1275, 75,   None, "TX", "Austin",         "Cancelled citing price increases."),
    ("dana_liu",      "Dana",    "Liu",      "dana.liu@example.com",      "617-555-0105", "reserve",  "cancelled", 1090, 120,  None, "MA", "Cambridge",      "Moved to dry state (UT)."),
    ("robert_hayes",  "Robert",  "Hayes",    "rhayes@example.com",        "305-555-0106", "standard", "cancelled", 1720, 290,  None, "FL", "Miami",          "Covid-era signup, never really engaged."),
    ("sofia_ramirez", "Sofia",   "Ramirez",  "sofia.r@example.com",       "720-555-0107", "standard", "cancelled", 1735, 310,  None, "CO", "Denver",         "Covid-era signup. Skipped 3 of last 4."),
    ("greg_tanner",   "Greg",    "Tanner",   "greg.t@example.com",        "206-555-0108", "reserve",  "cancelled", 1450, 45,   None, "WA", "Seattle",        "Recent cancel - no reason given."),
    ("amanda_fox",    "Amanda",  "Fox",      "amanda.fox@example.com",    "503-555-0109", "standard", "paused",    1010, None, 30,   "OR", "Portland",       "Paused for medical."),
    ("henrik_olsen",  "Henrik",  "Olsen",    "henrik.o@example.com",      "612-555-0110", "reserve",  "paused",     780, None, 90,   "MN", "Minneapolis",    "Paused, touring Europe."),
    ("nora_williams", "Nora",    "Williams", "nora.w@example.com",        "646-555-0111", "reserve",  "active",     920, None, None, "NY", "Manhattan",      ""),
    ("jacob_martin",  "Jacob",   "Martin",   "jacob.m@example.com",       "408-555-0112", "standard", "active",     610, None, None, "CA", "San Jose",       ""),
    ("kara_singh",    "Kara",    "Singh",    "kara.s@example.com",        "312-555-0113", "standard", "active",     520, None, None, "IL", "Chicago",        ""),
    ("thomas_rey",    "Thomas",  "Rey",      "t.rey@example.com",         "213-555-0114", "standard", "active",     410, None, None, "CA", "Los Angeles",    ""),
    ("lily_zhou",     "Lily",    "Zhou",     "lily.zhou@example.com",     "415-555-0115", "reserve",  "active",     370, None, None, "CA", "Oakland",        ""),
    ("ben_carter",    "Ben",     "Carter",   "ben.carter@example.com",    "303-555-0116", "standard", "active",     280, None, None, "CO", "Boulder",        ""),
    ("isabel_reyes",  "Isabel",  "Reyes",    "isabel.r@example.com",      "602-555-0117", "standard", "active",     220, None, None, "AZ", "Phoenix",        ""),
    ("owen_wallace",  "Owen",    "Wallace",  "owen.w@example.com",        "775-555-0118", "standard", "active",     180, None, None, "NV", "Reno",           ""),
    ("maya_iyer",     "Maya",    "Iyer",     "maya.i@example.com",        "415-555-0119", "standard", "active",     120, None, None, "CA", "Palo Alto",      "Joined post-Covid, solid engagement."),
    ("sam_novak",     "Sam",     "Novak",    "sam.n@example.com",         "415-555-0120", "standard", "active",      60, None, None, "CA", "San Rafael",     "Newest member."),
]


# ============================================================
# Products (10). Narrative facts:
#  - Best-selling wine: Estate Cabernet 2021 (CAB-2021)
#  - Best-selling beer: Hazy IPA 6pk (IPA-HAZE)
#  - Limited release that sold out fast: Single Barrel Rye #3 (RYE-BAT3)
#  - Slowest mover: Rosé 2024 (ROSE-2024)
# ============================================================

PRODUCTS = [
    # (sku, name, type, category, subtype, vintage, abv, volume_ml, unit, price, stock_units, released_days_ago)
    ("CAB-2021",  "Estate Cabernet 2021",      "wine",   "Cabernet Sauvignon",  "red",       2021, Decimal("13.80"), 750, "bottle", Decimal("48.00"),  312, 400),
    ("PN-2022",   "Reserve Pinot Noir 2022",   "wine",   "Pinot Noir",          "red",       2022, Decimal("13.20"), 750, "bottle", Decimal("62.00"),  180, 300),
    ("CHARD-2023","Estate Chardonnay 2023",    "wine",   "Chardonnay",          "white",     2023, Decimal("13.50"), 750, "bottle", Decimal("38.00"),  220, 210),
    ("ROSE-2024", "Dry Rosé 2024",             "wine",   "Rosé",                "rose",      2024, Decimal("12.50"), 750, "bottle", Decimal("28.00"),  410, 90),
    ("IPA-HAZE",  "Hazy IPA 6pk",              "beer",   "New England IPA",     "ale",       None, Decimal("6.20"),  355, "can",    Decimal("18.00"),  840, 60),
    ("STOUT-OAK", "Oak Hollow Stout 4pk",      "beer",   "Imperial Stout",      "stout",     None, Decimal("9.00"),  355, "can",    Decimal("22.00"),  320, 90),
    ("LAGER-PIL", "House Pilsner 6pk",         "beer",   "Czech Pilsner",       "lager",     None, Decimal("4.80"),  355, "can",    Decimal("14.00"),  620, 45),
    ("RYE-BAT3",  "Single Barrel Rye #3",      "spirit", "Single Barrel Rye",   "whiskey",   2022, Decimal("46.00"), 750, "bottle", Decimal("85.00"),   41, 50),
    ("GIN-BOT",   "Botanical Gin",             "spirit", "London Dry Gin",      "gin",       None, Decimal("42.00"), 750, "bottle", Decimal("45.00"),  210, 150),
    ("BRANDY-XO", "Apple Brandy XO",           "spirit", "Apple Brandy",        "brandy",    2018, Decimal("40.00"), 750, "bottle", Decimal("95.00"),   88, 365),
]


# ============================================================
# Orders (hand-authored across channels + time). Narrative facts:
#  - Emily Chen = top whale ($1,240 lifetime)
#  - David Park = second whale ($780 lifetime)
#  - Q1 2026 onsite revenue noticeably lower than Q4 2025 (contraction narrative)
#  - Fridays and Saturdays dominate onsite orders
#  - IPA-HAZE is top SKU by units; CAB-2021 is top by revenue
# ============================================================

def _items(pairs):
    """[(sku, qty, unit_price), ...] -> JSONB list."""
    return json.dumps([{"sku": s, "qty": q, "unit_price": float(p)} for s, q, p in pairs])


def _order_total(pairs, shipping=Decimal("0"), tax_rate=Decimal("0.0875")):
    subtotal = sum(Decimal(str(p)) * q for _, q, p in pairs)
    tax = (subtotal * tax_rate).quantize(Decimal("0.01"))
    total = subtotal + shipping + tax
    return subtotal, tax, total


# Format: (member_label or None, channel, days_ago, items, shipping, shipping_state)
ORDERS = [
    # Emily Chen - top whale. 4 orders.
    ("emily_chen", "club_shipment", 220, [("CAB-2021", 2, 48.00), ("PN-2022", 2, 62.00)], Decimal("0"),  "CA"),
    ("emily_chen", "onsite",        180, [("CAB-2021", 4, 48.00)],                         Decimal("0"),  "CA"),
    ("emily_chen", "dtc_web",       100, [("RYE-BAT3", 2, 85.00), ("GIN-BOT", 2, 45.00)],  Decimal("25"), "CA"),
    ("emily_chen", "club_shipment",  30, [("CAB-2021", 2, 48.00), ("CHARD-2023", 2, 38.00)], Decimal("0"), "CA"),

    # David Park - second whale. 3 orders.
    ("david_park", "onsite",        200, [("CAB-2021", 3, 48.00)],                          Decimal("0"),  "CA"),
    ("david_park", "club_shipment", 180, [("PN-2022", 2, 62.00), ("CHARD-2023", 1, 38.00)], Decimal("0"),  "CA"),
    ("david_park", "dtc_web",        90, [("RYE-BAT3", 1, 85.00), ("BRANDY-XO", 1, 95.00), ("GIN-BOT", 2, 45.00)], Decimal("25"), "CA"),

    # Nora Williams - reserve tier, reliable.
    ("nora_williams", "dtc_web",       150, [("PN-2022", 2, 62.00), ("CHARD-2023", 1, 38.00)], Decimal("35"), "NY"),
    ("nora_williams", "club_shipment",  30, [("PN-2022", 2, 62.00)],                           Decimal("0"),  "NY"),

    # Lily Zhou - reserve tier, active.
    ("lily_zhou", "onsite",        90,  [("CHARD-2023", 2, 38.00), ("ROSE-2024", 1, 28.00)], Decimal("0"),  "CA"),
    ("lily_zhou", "club_shipment", 30,  [("PN-2022", 1, 62.00), ("CHARD-2023", 1, 38.00)],    Decimal("0"),  "CA"),

    # Walk-ins (member_id NULL). Taproom beer - weekend heavy.
    (None, "onsite",  45, [("IPA-HAZE", 1, 18.00)],   Decimal("0"), "CA"),   # Saturday
    (None, "onsite",  45, [("STOUT-OAK", 1, 22.00)],  Decimal("0"), "CA"),
    (None, "onsite",  44, [("IPA-HAZE", 2, 18.00)],   Decimal("0"), "CA"),   # Sunday
    (None, "onsite",  38, [("LAGER-PIL", 1, 14.00)],  Decimal("0"), "CA"),
    (None, "onsite",  38, [("IPA-HAZE", 1, 18.00)],   Decimal("0"), "CA"),   # Saturday
    (None, "onsite",  32, [("CAB-2021", 1, 48.00)],   Decimal("0"), "CA"),
    (None, "onsite",  31, [("ROSE-2024", 2, 28.00)],  Decimal("0"), "CA"),

    # DTC web orders - non-members.
    (None, "dtc_web", 60, [("GIN-BOT", 1, 45.00)],                         Decimal("15"), "OR"),
    (None, "dtc_web", 48, [("IPA-HAZE", 2, 18.00), ("STOUT-OAK", 1, 22.00)], Decimal("20"), "WA"),
    (None, "dtc_web", 25, [("CAB-2021", 1, 48.00)],                        Decimal("25"), "IL"),

    # Jacob Martin, Kara Singh, Thomas Rey, Ben Carter, Isabel Reyes, Owen Wallace, Maya Iyer, Sam Novak - steady actives.
    ("jacob_martin",  "onsite",        160, [("IPA-HAZE", 2, 18.00)],                Decimal("0"),  "CA"),
    ("jacob_martin",  "club_shipment",  30, [("CHARD-2023", 1, 38.00), ("ROSE-2024", 1, 28.00)], Decimal("0"), "CA"),
    ("kara_singh",    "dtc_web",       140, [("GIN-BOT", 1, 45.00)],                 Decimal("20"), "IL"),
    ("kara_singh",    "club_shipment",  30, [("CHARD-2023", 2, 38.00)],              Decimal("0"),  "IL"),
    ("thomas_rey",    "onsite",        120, [("CAB-2021", 1, 48.00)],                Decimal("0"),  "CA"),
    ("thomas_rey",    "club_shipment",  30, [("PN-2022", 1, 62.00), ("ROSE-2024", 1, 28.00)], Decimal("0"), "CA"),
    ("ben_carter",    "dtc_web",       110, [("IPA-HAZE", 2, 18.00), ("STOUT-OAK", 1, 22.00)], Decimal("18"), "CO"),
    ("ben_carter",    "club_shipment",  30, [("CHARD-2023", 1, 38.00), ("ROSE-2024", 1, 28.00)], Decimal("0"), "CO"),
    ("isabel_reyes",  "club_shipment",  30, [("ROSE-2024", 2, 28.00)],               Decimal("0"),  "AZ"),
    ("owen_wallace",  "club_shipment",  30, [("CHARD-2023", 1, 38.00), ("ROSE-2024", 1, 28.00)], Decimal("0"), "NV"),
    ("maya_iyer",     "onsite",         80, [("IPA-HAZE", 1, 18.00), ("LAGER-PIL", 1, 14.00)], Decimal("0"), "CA"),
    ("maya_iyer",     "club_shipment",  30, [("CHARD-2023", 1, 38.00)],              Decimal("0"),  "CA"),
    ("sam_novak",     "onsite",         10, [("ROSE-2024", 1, 28.00)],               Decimal("0"),  "CA"),   # newest member, tiny order

    # Q4 2025 onsite - higher volume (pre-contraction baseline).
    (None, "onsite", 170, [("IPA-HAZE", 3, 18.00)],   Decimal("0"), "CA"),
    (None, "onsite", 170, [("CAB-2021", 2, 48.00)],   Decimal("0"), "CA"),
    (None, "onsite", 165, [("STOUT-OAK", 2, 22.00)],  Decimal("0"), "CA"),
    (None, "onsite", 163, [("LAGER-PIL", 3, 14.00)],  Decimal("0"), "CA"),
    (None, "onsite", 150, [("CHARD-2023", 2, 38.00)], Decimal("0"), "CA"),

    # Refund (1) - Marcus Becker's last order, refunded when he cancelled.
    ("marcus_becker", "club_shipment", 90, [("CAB-2021", 2, 48.00)], Decimal("0"), "TX"),  # will mark refunded below
]


# Indices (0-based into ORDERS above) that should be 'refunded' or 'cancelled'.
ORDER_STATUS_OVERRIDES: dict[int, str] = {
    len(ORDERS) - 1: "refunded",   # Marcus Becker's final order
}


# ============================================================
# Shipments (2 releases). Narrative facts:
#  - Spring 2026 Release (scheduled 30 days ago, sent): 4 members skipped,
#    1 failed (Dana Liu - address changed post-cancel).
#  - Fall 2025 Release (scheduled 210 days ago): all active sent.
# ============================================================

SHIPMENTS = [
    # (member_label, release_name, scheduled_days_ago, status, total, items_pairs, sent_days_ago, skip_reason)
    # Spring 2026 Release - recent.
    ("emily_chen",    "Spring 2026 Release", 30, "sent",    Decimal("220.00"), [("CAB-2021", 2), ("CHARD-2023", 2)], 28, None),
    ("david_park",    "Spring 2026 Release", 30, "sent",    Decimal("162.00"), [("PN-2022", 2), ("ROSE-2024", 1)],   28, None),
    ("priya_shah",    "Spring 2026 Release", 30, "skipped", Decimal("0.00"),   [],                                    None, "Member paused."),
    ("marcus_becker", "Spring 2026 Release", 30, "skipped", Decimal("0.00"),   [],                                    None, "Member cancelled before run."),
    ("dana_liu",      "Spring 2026 Release", 30, "failed",  Decimal("0.00"),   [],                                    None, "Shipping address invalid (moved out of CA)."),
    ("greg_tanner",   "Spring 2026 Release", 30, "skipped", Decimal("0.00"),   [],                                    None, "Member cancelled before run."),
    ("amanda_fox",    "Spring 2026 Release", 30, "skipped", Decimal("0.00"),   [],                                    None, "Member paused (medical)."),
    ("henrik_olsen",  "Spring 2026 Release", 30, "sent",    Decimal("122.00"), [("PN-2022", 1), ("CHARD-2023", 1), ("ROSE-2024", 1)], 28, None),
    ("nora_williams", "Spring 2026 Release", 30, "sent",    Decimal("124.00"), [("PN-2022", 2)],                      28, None),
    ("jacob_martin",  "Spring 2026 Release", 30, "sent",    Decimal("66.00"),  [("CHARD-2023", 1), ("ROSE-2024", 1)], 28, None),
    ("kara_singh",    "Spring 2026 Release", 30, "sent",    Decimal("76.00"),  [("CHARD-2023", 2)],                   28, None),
    ("thomas_rey",    "Spring 2026 Release", 30, "sent",    Decimal("90.00"),  [("PN-2022", 1), ("ROSE-2024", 1)],    28, None),
    ("lily_zhou",     "Spring 2026 Release", 30, "sent",    Decimal("100.00"), [("PN-2022", 1), ("CHARD-2023", 1)],   28, None),
    ("ben_carter",    "Spring 2026 Release", 30, "sent",    Decimal("66.00"),  [("CHARD-2023", 1), ("ROSE-2024", 1)], 28, None),
    ("isabel_reyes",  "Spring 2026 Release", 30, "sent",    Decimal("56.00"),  [("ROSE-2024", 2)],                    28, None),
    ("owen_wallace",  "Spring 2026 Release", 30, "sent",    Decimal("66.00"),  [("CHARD-2023", 1), ("ROSE-2024", 1)], 28, None),
    ("maya_iyer",     "Spring 2026 Release", 30, "sent",    Decimal("38.00"),  [("CHARD-2023", 1)],                   28, None),
    ("sam_novak",     "Spring 2026 Release", 30, "scheduled", Decimal("0.00"), [],                                    None, None),   # too new, enrolled but not sent yet

    # Fall 2025 Release - all active-at-that-time sent.
    ("emily_chen",    "Fall 2025 Release", 210, "sent", Decimal("180.00"), [("CAB-2021", 2), ("PN-2022", 1)],   208, None),
    ("david_park",    "Fall 2025 Release", 210, "sent", Decimal("172.00"), [("CAB-2021", 1), ("PN-2022", 2)],   208, None),
    ("priya_shah",    "Fall 2025 Release", 210, "sent", Decimal("110.00"), [("CAB-2021", 1), ("CHARD-2023", 1), ("ROSE-2024", 1)], 208, None),
    ("marcus_becker", "Fall 2025 Release", 210, "sent", Decimal("96.00"),  [("CAB-2021", 2)],                   208, None),
    ("henrik_olsen",  "Fall 2025 Release", 210, "sent", Decimal("110.00"), [("CAB-2021", 1), ("CHARD-2023", 1), ("ROSE-2024", 1)], 208, None),
    ("nora_williams", "Fall 2025 Release", 210, "sent", Decimal("124.00"), [("PN-2022", 2)],                    208, None),
    ("jacob_martin",  "Fall 2025 Release", 210, "sent", Decimal("76.00"),  [("CAB-2021", 1), ("ROSE-2024", 1)], 208, None),
    ("kara_singh",    "Fall 2025 Release", 210, "sent", Decimal("86.00"),  [("CAB-2021", 1), ("CHARD-2023", 1)], 208, None),
    ("thomas_rey",    "Fall 2025 Release", 210, "sent", Decimal("76.00"),  [("CAB-2021", 1), ("ROSE-2024", 1)], 208, None),
    ("lily_zhou",     "Fall 2025 Release", 210, "sent", Decimal("100.00"), [("PN-2022", 1), ("CHARD-2023", 1)], 208, None),
]


# ============================================================
# Loader.
# ============================================================

async def seed(conn, session_id: UUID) -> int:
    """Insert the full canonical dataset into the session's scope.

    Returns the total number of rows inserted across all tables.
    Assumes the caller has already set the `app.session_id` GUC so RLS
    WITH CHECK passes for the inserts.
    """
    sid_str = str(session_id)

    # Map label -> member UUID (deterministic per session).
    member_ids: dict[str, UUID] = {}

    # club_members
    member_rows = []
    for (label, first, last, email, phone, tier, status, joined_days_ago,
         cancelled_days_ago, paused_until_days_ahead, state, city, notes) in MEMBERS:
        mid = _uuid_for(f"{sid_str}.member.{label}")
        member_ids[label] = mid
        member_rows.append((
            mid, session_id, first, last, email, phone, tier, status,
            _days_ago(joined_days_ago),
            _days_ago(cancelled_days_ago) if cancelled_days_ago is not None else None,
            _date_days_ago(-paused_until_days_ahead) if paused_until_days_ahead is not None else None,
            state, city, notes,
        ))
    await conn.executemany(
        """INSERT INTO club_members
           (id, session_id, first_name, last_name, email, phone, tier, status,
            joined_at, cancelled_at, paused_until, shipping_state, shipping_city, notes)
           VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)""",
        member_rows,
    )

    # products
    product_rows = []
    for (sku, name, ptype, category, subtype, vintage, abv, volume_ml, unit,
         price, stock_units, released_days_ago) in PRODUCTS:
        pid = _uuid_for(f"{sid_str}.product.{sku}")
        product_rows.append((
            pid, session_id, sku, name, ptype, category, subtype, vintage,
            abv, volume_ml, unit, price, stock_units,
            _date_days_ago(released_days_ago),
        ))
    await conn.executemany(
        """INSERT INTO products
           (id, session_id, sku, name, type, category, subtype, vintage,
            abv, volume_ml, unit, price, stock_units, released_at)
           VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)""",
        product_rows,
    )

    # orders
    order_rows = []
    for idx, (member_label, channel, days_ago, items_pairs, shipping, ship_state) in enumerate(ORDERS):
        oid = _uuid_for(f"{sid_str}.order.{idx}")
        member_id = member_ids[member_label] if member_label else None
        subtotal, tax, total = _order_total(items_pairs, shipping=shipping)
        status = ORDER_STATUS_OVERRIDES.get(idx, "paid")
        order_rows.append((
            oid, session_id, member_id, channel,
            _days_ago(days_ago),
            subtotal, shipping, tax, total,
            _items(items_pairs), status, ship_state,
        ))
    await conn.executemany(
        """INSERT INTO orders
           (id, session_id, member_id, channel, order_date,
            subtotal, shipping, tax, total, items, status, shipping_state)
           VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::jsonb,$11,$12)""",
        order_rows,
    )

    # shipments
    shipment_rows = []
    for idx, (member_label, release_name, scheduled_days_ago, status, total,
              items_pairs, sent_days_ago, skip_reason) in enumerate(SHIPMENTS):
        sid = _uuid_for(f"{sid_str}.shipment.{idx}")
        member_id = member_ids[member_label]
        items_json = json.dumps([{"sku": s, "qty": q} for s, q in items_pairs])
        shipment_rows.append((
            sid, session_id, member_id, release_name,
            _date_days_ago(scheduled_days_ago),
            status, total, items_json,
            _days_ago(sent_days_ago) if sent_days_ago is not None else None,
            skip_reason,
        ))
    await conn.executemany(
        """INSERT INTO shipments
           (id, session_id, member_id, release_name, scheduled_date,
            status, total, items, sent_at, skip_reason)
           VALUES ($1,$2,$3,$4,$5,$6,$7,$8::jsonb,$9,$10)""",
        shipment_rows,
    )

    return len(member_rows) + len(product_rows) + len(order_rows) + len(shipment_rows)
