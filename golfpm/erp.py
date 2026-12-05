"""Synthetic ERP order data (stand-in for PeopleSoft and the RBMG_ORDERS_BY_DATE report).

Tables (CSV files in data/erp/, loaded into SQLite):
  CUSTOMERS, SHIP_TO_SITES, CUSTOMER_CONTACTS, ITEMS,
  ORDER_HEADERS, ORDER_LINES, SHIPMENTS, INVOICES, FEED_METADATA
and the view RBMG_ORDERS_BY_DATE (one row per order line, like the daily report).

`python -m golfpm.erp` regenerates data/erp/*.csv (deterministic, seeded) and the SQLite file.
The orders the demo emails and the validated test set use (SO-104582, SO-104611, SO-104590,
SO-104655, SO-104702, SO-104790, SO-104500) are fixed and never change.
Everything here is invented: no real customers, orders, people or tracking numbers.
"""
from __future__ import annotations

import csv
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ERP_DIR = ROOT / "data" / "erp"
DB_PATH = ROOT / "data" / "runtime" / "golfpm_erp.db"
AS_OF = "2026-11-30 06:00 ET"
TODAY = date(2026, 11, 30)

TABLES = {
    "CUSTOMERS": ["CUSTOMER_ID", "CUSTOMER_NAME", "CUSTOMER_TYPE", "CITY", "STATE", "COUNTRY", "REGION", "TERRITORY_REP", "ACCOUNT_STATUS"],
    "SHIP_TO_SITES": ["SITE_ID", "CUSTOMER_ID", "SITE_NAME", "ADDRESS", "CITY", "STATE", "COUNTRY"],
    "CUSTOMER_CONTACTS": ["CONTACT_ID", "CUSTOMER_ID", "CONTACT_NAME", "ROLE", "EMAIL", "PHONE"],
    "ITEMS": ["ITEM_ID", "DESCRIPTION", "PRODUCT_LINE", "UOM", "ITEM_STATUS", "REPLACED_BY", "REQUIRES_PM_APPROVAL"],
    "ORDER_HEADERS": ["ORDER_NO", "CUSTOMER_ID", "CUSTOMER_PO", "SITE_ID", "ORDER_DATE", "REQUESTED_DATE", "ORDER_STATUS",
                      "HOLD_CODE", "INTERNAL_NOTE", "CSR"],
    "ORDER_LINES": ["ORDER_NO", "LINE_NO", "ITEM_ID", "QTY_ORDERED", "QTY_SHIPPED", "QTY_BACKORDERED", "LINE_STATUS",
                    "PROMISED_SHIP_DATE", "SHIP_DATE", "DELIVERED_DATE", "SHIPMENT_ID"],
    "SHIPMENTS": ["SHIPMENT_ID", "ORDER_NO", "SHIP_DATE", "CARRIER", "TRACKING_NO", "DELIVERED_DATE"],
    "INVOICES": ["INVOICE_NO", "ORDER_NO", "INVOICE_DATE"],
    "FEED_METADATA": ["SOURCE", "AS_OF"],
}

# Order header statuses the agent understands
OPEN_STATUSES = ("Booked", "Scheduled to ship", "Partially shipped", "Backordered", "On hold")
CLOSED_STATUSES = ("Shipped", "Delivered", "Closed", "Cancelled")

CARRIERS = ["UPS Ground", "FedEx Freight", "XPO Logistics", "Estes Express", "Southern Freight"]

ITEMS = [
    ("RB-7710", "752-E golf rotor, full circle, electric valve-in-head, 1-1/2 in ACME inlet", "Golf rotors", "EA", "Active", "", 0),
    ("RB-7712", "752-E golf rotor, part circle 30-345 deg, electric valve-in-head, 1-1/2 in ACME inlet", "Golf rotors", "EA", "Active", "", 0),
    ("RB-7710-IA", "752 Series rotor internal assembly with drive, for RB-7710/7712", "Rotor parts", "EA", "Active", "", 0),
    ("RB-4471", "Nozzle retainer (discontinued)", "Rotor parts", "EA", "Discontinued", "RB-4475", 0),
    ("RB-4475", "Nozzle retainer", "Rotor parts", "EA", "Active", "", 0),
    ("RB-4480", "Nozzle set (discontinued)", "Rotor parts", "SET", "Discontinued", "RB-4485", 0),
    ("RB-4485", "Nozzle set with adapter for pre-2014 bodies", "Rotor parts", "SET", "Active", "", 0),
    ("RB-SOL24", "GBS25 valve-in-head solenoid, 24 VAC, 25 kV surge", "Rotor parts", "EA", "Active", "", 0),
    ("RB-5520", "FD-101 field decoder, 1 station, surge protected", "Decoders", "EA", "Active", "", 0),
    ("RB-5540", "FD-401 field decoder, 4 station, surge protected", "Decoders", "EA", "Active", "", 0),
    ("RB-SP200", "LSP-1 line surge protector and grounding kit", "Decoders", "KIT", "Active", "", 0),
    ("RB-3100", "PAR+ES field satellite controller, 48 station", "Control", "EA", "Active", "", 0),
    ("RB-WS100", "On-site weather station for central control", "Control", "EA", "Active", "", 0),
    ("RB-WIRE14", "Two-wire path cable, 14 AWG, 2,500 ft reel", "Control", "REEL", "Active", "", 0),
    ("RB-9100", "GSV Series golf valve, 1-1/2 in, PRS-Dial", "Valves", "EA", "Active", "", 1),
    ("RB-9150", "GSV Series golf valve, 2 in, PRS-Dial", "Valves", "EA", "Active", "", 1),
    ("RB-6200", "44LRC quick coupling valve, 1 in, locking cover", "Valves", "EA", "Active", "", 0),
    ("RB-6210", "44K quick coupler key with swivel hose ell", "Valves", "EA", "Active", "", 0),
    ("RB-SJ15", "Rain Bird swing joint, 1-1/2 in, ACME", "Fittings", "EA", "Active", "", 0),
    ("RB-SJ10", "Rain Bird swing joint, 1 in", "Fittings", "EA", "Active", "", 0),
]

# (id, name, type, city, state, country, region, rep, [sites], [contacts]) ; the first eight are the story accounts
CUSTOMERS = [
    ("ACC-PINEHOLLOW", "Pine Hollow Golf Club", "Course", "Asheville", "NC", "US", "Southeast", "Brian Keller",
     [("Pine Hollow Golf Club", "1200 Pine Hollow Rd")],
     [("Mike Alvarez", "Golf Course Superintendent", "mike.alvarez@pinehollowgc.example.com"),
      ("Jeff Hale", "General Manager", "jeff.hale@pinehollowgc.example.com")]),
    ("ACC-CEDARRIDGE", "Cedar Ridge Country Club", "Course", "Lexington", "KY", "US", "Southeast", "Brian Keller",
     [("Cedar Ridge Country Club", "45 Cedar Ridge Pkwy")],
     [("Jen Walsh", "Assistant Superintendent", "jen.walsh@cedarridgecc.example.com"),
      ("Luis Romero", "Irrigation Technician", "luis.romero@cedarridgecc.example.com"),
      ("Irrigation desk", "Shared mailbox", "irrigation@cedarridgecc.example.com")]),
    ("ACC-FAIRWAY", "Fairway Irrigation Supply", "Distributor", "Charlotte", "NC", "US", "Southeast", "Brian Keller",
     [("Lakeview Golf Club", "880 Lakeview Dr, Greenville, SC"), ("Fairway Irrigation Supply (stock)", "2210 Distribution Way"),
      ("Willow Creek Golf Club", "300 Willow Creek Ln, Rock Hill, SC")],
     [("Dana Price", "Account Manager", "dana.price@fairwayirrigation.example.com"),
      ("Orders desk", "Shared mailbox", "orders@fairwayirrigation.example.com"),
      ("Parts desk", "Shared mailbox", "parts@fairwayirrigation.example.com"),
      ("Purchasing", "Shared mailbox", "purchasing@fairwayirrigation.example.com")]),
    ("ACC-LAKEVIEW", "Lakeview Golf Club", "Course", "Greenville", "SC", "US", "Southeast", "Brian Keller",
     [("Lakeview Golf Club", "880 Lakeview Dr")],
     [("Sam Ortiz", "Golf Course Superintendent", "sam.ortiz@lakeviewgolf.example.com"),
      ("Operations", "Shared mailbox", "ops@lakeviewgolf.example.com")]),
    ("ACC-HARBORPOINT", "Harbor Point Club", "Course", "Annapolis", "MD", "US", "Mid-Atlantic", "Karen Doyle",
     [("Harbor Point Club", "9 Harbor Point Rd")],
     [("Pat Greene", "General Manager", "gm@harborpointclub.example.com"),
      ("Chris Dunn", "Irrigation Technician", "irrigation@harborpointclub.example.com")]),
    ("ACC-MEADOWBROOK", "Meadowbrook Golf Club", "Course", "Dayton", "OH", "US", "Midwest", "Tom Becker",
     [("Meadowbrook Golf Club", "77 Meadowbrook Ave")],
     [("Pro shop", "Shared mailbox", "pro.shop@meadowbrookgc.example.com"),
      ("Club office", "Shared mailbox", "office@meadowbrookgc.example.com")]),
    ("ACC-CAMPODELSOL", "Campo del Sol", "Course", "Monterrey", "NL", "MX", "International", "Elena Ruiz",
     [("Campo del Sol", "Carretera Nacional km 266")],
     [("Mantenimiento", "Maintenance", "mantenimiento@campodelsol.example.com")]),
    ("ACC-RIVERBEND", "Riverbend Golf Club", "Course", "Chattanooga", "TN", "US", "Southeast", "Brian Keller",
     [("Riverbend Golf Club", "123 River Road")],
     [("Superintendent", "Golf Course Superintendent", "super@riverbendgc.example.com")]),
    # additional accounts for a realistic volume
    ("ACC-COPPERCANYON", "Copper Canyon Golf Club", "Course", "Scottsdale", "AZ", "US", "Southwest", "Marco Diaz",
     [("Copper Canyon Golf Club", "7400 E Canyon Trail")], [("Ray Whitfield", "Golf Course Superintendent", "rwhitfield@coppercanyongc.example.com")]),
    ("ACC-HERONBAY", "Heron Bay Country Club", "Course", "Naples", "FL", "US", "Southeast", "Lisa Tran",
     [("Heron Bay Country Club", "1500 Heron Bay Blvd")], [("Andre Michaud", "Director of Agronomy", "amichaud@heronbaycc.example.com")]),
    ("ACC-SILVERLAKE", "Silver Lake Golf Course", "Course", "Boise", "ID", "US", "Northwest", "Greg Olsen",
     [("Silver Lake Golf Course", "210 Silver Lake Rd")], [("Kim Novak", "Golf Course Superintendent", "knovak@silverlakegolf.example.com")]),
    ("ACC-OAKMONTRIDGE", "Oak Mont Ridge Golf Club", "Course", "Austin", "TX", "US", "South Central", "Marco Diaz",
     [("Oak Mont Ridge Golf Club", "4100 Ridge Crest Dr")], [("Darnell Hayes", "Golf Course Superintendent", "dhayes@oakmontridge.example.com")]),
    ("ACC-BLUESTONE", "Bluestone Links", "Course", "Monterey", "CA", "US", "West", "Greg Olsen",
     [("Bluestone Links", "1 Bluestone Point")], [("Sofia Marin", "Golf Course Superintendent", "smarin@bluestonelinks.example.com")]),
    ("ACC-WILLOWCREEK", "Willow Creek Golf Club", "Course", "Rock Hill", "SC", "US", "Southeast", "Brian Keller",
     [("Willow Creek Golf Club", "300 Willow Creek Ln")], [("Ben Carter", "Golf Course Superintendent", "bcarter@willowcreekgc.example.com")]),
    ("ACC-STONEGATE", "Stonegate National", "Course", "Chesterfield", "MO", "US", "Midwest", "Tom Becker",
     [("Stonegate National", "18 Stonegate Dr")], [("Paula Grant", "Golf Course Superintendent", "pgrant@stonegatenational.example.com")]),
    ("ACC-PRAIRIEWIND", "Prairie Wind Golf Club", "Course", "Omaha", "NE", "US", "Midwest", "Tom Becker",
     [("Prairie Wind Golf Club", "9800 Prairie Wind Rd")], [("Jake Lindstrom", "Golf Course Superintendent", "jlindstrom@prairiewindgc.example.com")]),
    ("ACC-MAPLEHURST", "Maplehurst Country Club", "Course", "Burlington", "ON", "CA", "International", "Elena Ruiz",
     [("Maplehurst Country Club", "2200 Maplehurst Line")], [("Claire Dubois", "Golf Course Superintendent", "cdubois@maplehurstcc.example.com")]),
    ("ACC-SUNRIDGE", "Sun Ridge Resort Golf", "Course", "Palm Desert", "CA", "US", "West", "Greg Olsen",
     [("Sun Ridge Resort, North Course", "45 Resort Way"), ("Sun Ridge Resort, South Course", "47 Resort Way")],
     [("Victor Alvarado", "Director of Golf Maintenance", "valvarado@sunridgeresort.example.com")]),
    ("ACC-GREENLINE", "Greenline Golf Construction", "Contractor", "Atlanta", "GA", "US", "Southeast", "Lisa Tran",
     [("Willow Creek GC renovation site", "300 Willow Creek Ln, Rock Hill, SC")], [("Projects desk", "Shared mailbox", "projects@greenlinegolfbuild.example.com")]),
    ("ACC-TURFSOURCE", "TurfSource Distributors", "Distributor", "Dallas", "TX", "US", "South Central", "Marco Diaz",
     [("TurfSource Dallas warehouse", "5100 Industrial Blvd"), ("Oak Mont Ridge Golf Club", "4100 Ridge Crest Dr, Austin, TX"),
      ("Copper Canyon Golf Club", "7400 E Canyon Trail, Scottsdale, AZ")],
     [("Rita Gomez", "Account Manager", "rgomez@turfsource.example.com"), ("Orders desk", "Shared mailbox", "orders@turfsource.example.com")]),
    ("ACC-NORTHERNGREENS", "Northern Greens Supply", "Distributor", "Minneapolis", "MN", "US", "Midwest", "Tom Becker",
     [("Northern Greens warehouse", "800 Supply Ct"), ("Prairie Wind Golf Club", "9800 Prairie Wind Rd, Omaha, NE"),
      ("Stonegate National", "18 Stonegate Dr, Chesterfield, MO")],
     [("Erik Larsen", "Account Manager", "elarsen@northerngreens.example.com")]),
]

# The fixed orders the demo emails and the validated test set rely on
FIXED = [
    # order_no, customer, po, site_name, order_date, requested, status, hold, note, lines[(item, qty, shipped, backordered, line_status, promised, ship, delivered)], shipment(carrier, tracking)
    ("SO-104582", "ACC-PINEHOLLOW", "PH-2211", "Pine Hollow Golf Club", "2026-11-02", "2026-12-12", "Scheduled to ship", "",
     "Plant East line 3 capacity constrained", [("RB-7710", 24, 0, 0, "Scheduled", "2026-12-09", "", "")], None),
    ("SO-104611", "ACC-PINEHOLLOW", "PH-2240", "Pine Hollow Golf Club", "2026-11-06", "2026-12-01", "Backordered", "",
     "Awaiting component from supplier", [("RB-5520", 12, 0, 12, "Backordered", "", "", "")], None),
    ("SO-104590", "ACC-CEDARRIDGE", "CR-0912", "Cedar Ridge Country Club", "2026-11-03", "2026-11-20", "Shipped", "", "",
     [("RB-7712", 10, 10, 0, "Shipped", "2026-11-18", "2026-11-18", "")], ("Southern Freight", "SF4418823071")),
    ("SO-104655", "ACC-FAIRWAY", "55120", "Lakeview Golf Club", "2026-11-04", "2026-11-24", "Shipped", "", "",
     [("RB-7710", 30, 30, 0, "Shipped", "2026-11-20", "2026-11-20", "")], ("Southern Freight", "SF4419016524")),
    ("SO-104702", "ACC-FAIRWAY", "55187", "Fairway Irrigation Supply (stock)", "2026-11-12", "2026-12-15", "Scheduled to ship", "", "",
     [("RB-7710", 24, 0, 0, "Scheduled", "2026-12-14", "", "")], None),
    ("SO-104790", "ACC-FAIRWAY", "55201", "Lakeview Golf Club", "2026-11-18", "2026-12-04", "On hold", "PM approval: golf application",
     "PM approval required: golf application review", [("RB-9100", 6, 0, 0, "On hold", "", "", "")], None),
    # Pine Hollow orders for the live demo: shipped with tracking, partly shipped, closed and invoiced
    ("SO-104671", "ACC-PINEHOLLOW", "PH-2252", "Pine Hollow Golf Club", "2026-11-13", "2026-11-28", "Shipped", "", "",
     [("RB-SJ15", 40, 40, 0, "Shipped", "2026-11-25", "2026-11-25", ""), ("RB-6200", 6, 6, 0, "Shipped", "2026-11-25", "2026-11-25", "")],
     ("UPS Ground", "1Z4F82A70398215576")),
    ("SO-104688", "ACC-PINEHOLLOW", "PH-2263", "Pine Hollow Golf Club", "2026-11-16", "2026-12-08", "Partially shipped", "",
     "Split ship approved by CSR",
     [("RB-7712", 16, 16, 0, "Shipped", "2026-11-24", "2026-11-24", ""), ("RB-SOL24", 20, 0, 0, "Scheduled", "2026-12-11", "", "")],
     ("FedEx Freight", "7731908264")),
    ("SO-104433", "ACC-PINEHOLLOW", "PH-2105", "Pine Hollow Golf Club", "2026-09-22", "2026-10-10", "Closed", "", "",
     [("RB-7710", 36, 36, 0, "Delivered", "2026-10-06", "2026-10-06", "2026-10-09"),
      ("RB-4485", 36, 36, 0, "Delivered", "2026-10-06", "2026-10-06", "2026-10-09")],
     ("XPO Logistics", "4417203385")),
    ("SO-104500", "ACC-RIVERBEND", "RB-118", "Riverbend Golf Club", "2026-10-28", "2026-12-05", "Scheduled to ship", "", "",
     [("RB-7710", 18, 0, 0, "Scheduled", "2026-12-02", "", "")], None),
]

NOTES = ["", "", "", "", "Customer prefers liftgate delivery", "Call superintendent before delivery",
         "Plant East line 3 capacity constrained", "Split ship approved by CSR", "Expedite requested, not approved",
         "Awaiting component from supplier"]
HOLDS = ["PM approval: golf application", "Credit review", "Pricing approval pending"]


def _d(x: date) -> str:
    return x.isoformat()


def _tracking(rng: random.Random, carrier: str) -> str:
    if carrier == "UPS Ground":
        return "1Z" + "".join(rng.choice("0123456789ABCDEFGHJKLMNPRSTUVWXYZ") for _ in range(6)) + "03" + "".join(rng.choice("0123456789") for _ in range(8))
    if carrier == "FedEx Freight":
        return "".join(rng.choice("0123456789") for _ in range(10))
    prefix = {"XPO Logistics": "", "Estes Express": "", "Southern Freight": "SF"}[carrier]
    return prefix + "".join(rng.choice("0123456789") for _ in range(10 - len(prefix)))


def generate(seed: int = 2291) -> dict[str, list[list]]:
    rng = random.Random(seed)
    rows: dict[str, list[list]] = {t: [] for t in TABLES}
    rows["FEED_METADATA"].append(["RBMG_ORDERS_BY_DATE daily export (synthetic)", AS_OF])
    for it in ITEMS:
        rows["ITEMS"].append(list(it))
    site_of: dict[tuple[str, str], str] = {}
    contact_no = 1
    for cid, name, ctype, city, state, country, region, rep, sites, contacts in CUSTOMERS:
        rows["CUSTOMERS"].append([cid, name, ctype, city, state, country, region, rep, "Active"])
        for i, (site, addr) in enumerate(sites, 1):
            sid = f"{cid.replace('ACC-', 'ST-')}-{i:02d}"
            site_of[(cid, site)] = sid
            rows["SHIP_TO_SITES"].append([sid, cid, site, addr, city, state, country])
        for cname, role, email in contacts:
            phone = f"+1 {rng.randint(201, 989)} 555 0{rng.randint(100, 199)}"
            rows["CUSTOMER_CONTACTS"].append([f"CT-{contact_no:04d}", cid, cname, role, email, phone])
            contact_no += 1

    ship_no = 1
    inv_no = 880140

    def add_order(order_no, cid, po, site, od, req, status, hold, note, lines, shipment, csr="GolfPM CSR"):
        nonlocal ship_no
        rows["ORDER_HEADERS"].append([order_no, cid, po, site_of[(cid, site)], od, req, status, hold, note, csr])
        sid = ""
        if shipment:
            sid = f"SH-{ship_no:06d}"
            ship_no += 1
            ship_date = max(l[6] for l in lines if l[6])
            delivered = max((l[7] for l in lines if l[7]), default="")
            rows["SHIPMENTS"].append([sid, order_no, ship_date, shipment[0], shipment[1], delivered])
        for n, (item, q, qs, qb, ls, prom, sd, dd) in enumerate(lines, 1):
            rows["ORDER_LINES"].append([order_no, n, item, q, qs, qb, ls, prom, sd, dd, sid if qs else ""])

    for f in FIXED:
        add_order(*f)
    rows["INVOICES"].append(["INV-880112", "SO-104433", "2026-10-09"])

    # generated history: about 175 more orders between August and the as-of date
    items_active = [i for i in ITEMS if i[4] == "Active"]
    qty_for = {"Golf rotors": (12, 60), "Rotor parts": (6, 48), "Decoders": (8, 40), "Control": (1, 4), "Valves": (4, 16), "Fittings": (24, 120)}
    used = {f[0] for f in FIXED}
    used_po = {f[2] for f in FIXED} | {"55240"}
    n = 104380
    for _ in range(175):
        n += rng.randint(1, 4)
        while f"SO-{n}" in used:
            n += 1
        order_no = f"SO-{n}"
        used.add(order_no)
        cust = rng.choice(CUSTOMERS)
        cid = cust[0]
        site = rng.choice(cust[8])[0]
        od = TODAY - timedelta(days=rng.randint(2, 115))
        age = (TODAY - od).days
        po = None
        while po is None or po in used_po:
            po = (f"{rng.randint(55300, 55999)}" if cust[2] in ("Distributor", "Contractor")
                  else f"{cid[4:6]}-{rng.randint(1000, 4999)}")
        used_po.add(po)
        # status by age, with some exceptions
        roll = rng.random()
        if roll < 0.04:
            status = "Cancelled"
        elif roll < 0.08 and age < 40:
            status = "On hold"
        elif roll < 0.15 and age < 60:
            status = "Backordered"
        elif age > 45:
            status = "Closed" if rng.random() < 0.85 else "Delivered"
        elif age > 25:
            status = rng.choice(["Delivered", "Delivered", "Closed", "Shipped", "Partially shipped"])
        elif age > 12:
            status = rng.choice(["Shipped", "Partially shipped", "Scheduled to ship", "Delivered"])
        else:
            status = rng.choice(["Booked", "Scheduled to ship", "Scheduled to ship"])
        lines = []
        picks = rng.sample(items_active, rng.randint(1, 4))
        ship_date = od + timedelta(days=rng.randint(5, 20))
        if ship_date >= TODAY and status in ("Shipped", "Delivered", "Closed", "Partially shipped"):
            ship_date = TODAY - timedelta(days=rng.randint(1, 4))
        deliver = ship_date + timedelta(days=rng.randint(2, 6))
        if deliver >= TODAY:
            deliver = None
            if status in ("Delivered", "Closed"):
                status = "Shipped"
        promised_future = TODAY + timedelta(days=rng.randint(3, 30))
        hold = ""
        for k, it in enumerate(picks):
            lo, hi = qty_for[it[2]]
            q = rng.randint(lo, hi)
            if status == "Cancelled":
                lines.append((it[0], q, 0, 0, "Cancelled", "", "", ""))
            elif status in ("Closed", "Delivered"):
                lines.append((it[0], q, q, 0, "Delivered", _d(ship_date), _d(ship_date), _d(deliver)))
            elif status == "Shipped":
                lines.append((it[0], q, q, 0, "Shipped", _d(ship_date), _d(ship_date), ""))
            elif status == "Partially shipped":
                if k == 0 or rng.random() < 0.4:
                    part = q if len(picks) > 1 and k == 0 else max(1, q // 2)
                    rest = q - part
                    lines.append((it[0], q, part, 0, "Shipped" if rest == 0 else "Partially shipped", _d(ship_date), _d(ship_date), ""))
                    if rest:
                        pass
                else:
                    lines.append((it[0], q, 0, 0, "Scheduled", _d(promised_future), "", ""))
            elif status == "Backordered":
                bo = rng.random() < 0.7 or k == 0
                lines.append((it[0], q, 0, q if bo else 0, "Backordered" if bo else "Scheduled", "" if bo else _d(promised_future), "", ""))
            elif status == "On hold":
                hold = "PM approval: golf application" if it[6] else rng.choice(HOLDS[1:])
                lines.append((it[0], q, 0, 0, "On hold", "", "", ""))
            elif status == "Scheduled to ship":
                lines.append((it[0], q, 0, 0, "Scheduled", _d(promised_future), "", ""))
            else:  # Booked: entered, not yet scheduled
                lines.append((it[0], q, 0, 0, "Booked", "", "", ""))
        if status == "On hold" and not hold:
            hold = HOLDS[0]
        # partial shipment remainder: any partially shipped line gets a promised date for the rest
        lines = [(i, q, qs, qb, ls, (_d(promised_future) if ls == "Partially shipped" else prom), sd, dd)
                 for i, q, qs, qb, ls, prom, sd, dd in lines]
        shipped = any(l[2] for l in lines)
        carrier = rng.choice(CARRIERS)
        shipment = (carrier, _tracking(rng, carrier)) if shipped else None
        req = _d(od + timedelta(days=rng.randint(10, 35)))
        note = rng.choice(NOTES) if status not in ("Closed", "Cancelled") else ""
        if status == "On hold":
            note = "PM approval required: golf application review" if hold.startswith("PM") else hold
        add_order(order_no, cid, po, site, _d(od), req, status, hold, note, lines, shipment)
        if status == "Closed":
            inv_no += rng.randint(1, 9)
            rows["INVOICES"].append([f"INV-{inv_no}", order_no, _d(deliver or ship_date)])
    return rows


def write_csv(rows: dict[str, list[list]] | None = None) -> None:
    rows = rows or generate()
    ERP_DIR.mkdir(parents=True, exist_ok=True)
    for table, cols in TABLES.items():
        with open(ERP_DIR / f"{table.lower()}.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(cols)
            w.writerows(rows[table])


VIEW_SQL = """
CREATE VIEW RBMG_ORDERS_BY_DATE AS
SELECT h.ORDER_NO, h.ORDER_DATE, h.CUSTOMER_ID, c.CUSTOMER_NAME, h.CUSTOMER_PO, s.SITE_NAME AS SHIP_TO,
       h.ORDER_STATUS, h.HOLD_CODE, l.LINE_NO, l.ITEM_ID, i.DESCRIPTION, l.QTY_ORDERED, l.QTY_SHIPPED,
       l.QTY_BACKORDERED, l.LINE_STATUS, l.PROMISED_SHIP_DATE, l.SHIP_DATE, l.DELIVERED_DATE,
       sh.CARRIER, sh.TRACKING_NO, h.INTERNAL_NOTE
FROM ORDER_HEADERS h
JOIN CUSTOMERS c ON c.CUSTOMER_ID = h.CUSTOMER_ID
JOIN SHIP_TO_SITES s ON s.SITE_ID = h.SITE_ID
JOIN ORDER_LINES l ON l.ORDER_NO = h.ORDER_NO
JOIN ITEMS i ON i.ITEM_ID = l.ITEM_ID
LEFT JOIN SHIPMENTS sh ON sh.SHIPMENT_ID = l.SHIPMENT_ID
"""


def build_sqlite(path: Path = DB_PATH) -> Path:
    """Load data/erp/*.csv into a SQLite file (rebuilt when the CSVs are newer)."""
    if not (ERP_DIR / "order_headers.csv").exists():
        write_csv()
    newest = max(p.stat().st_mtime for p in ERP_DIR.glob("*.csv"))
    if path.exists() and path.stat().st_mtime >= newest:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    for table, cols in TABLES.items():
        con.execute(f"CREATE TABLE {table} ({', '.join(c + ' TEXT' for c in cols)})")
        with open(ERP_DIR / f"{table.lower()}.csv", newline="") as fh:
            data = list(csv.reader(fh))[1:]
        con.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(cols))})", data)
    con.execute(VIEW_SQL)
    con.commit()
    con.close()
    tmp.replace(path)
    return path


if __name__ == "__main__":
    write_csv()
    p = build_sqlite()
    con = sqlite3.connect(p)
    for t in TABLES:
        print(f"{t:18} {con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]:5} rows")
    print(dict(con.execute("SELECT ORDER_STATUS, COUNT(*) FROM ORDER_HEADERS GROUP BY 1 ORDER BY 2 DESC").fetchall()))
