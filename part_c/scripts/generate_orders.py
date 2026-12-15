"""
part_c/scripts/generate_orders.py

Preserves the exact 4 seed orders and 2 seed tickets from the assignment,
then expands orders.csv to 1,000 realistic rows and tickets.csv to 14 rows
so all search, suggested-reply, and flag features can be tested thoroughly.
"""

import csv
import os
import random
from datetime import datetime, timedelta

SEED_ORDERS = [
    ["DB10231", "9876500011", "Asha R", "2026-11-20T10:12:00", "shipped", "Delhivery", "DL883201", "560034", "Cold Brew 6-pack x1", "540"],
    ["DB10232", "9876500022", "Rohit K", "2026-11-21T14:40:00", "delivered", "BlueDart", "BD772110", "400050", "Beans 250g x2", "798"],
    ["DB10233", "9876500011", "Asha R", "2026-11-25T09:05:00", "packed", "", "", "560034", "Instant Coffee x3", "747"],
    ["DB10234", "9876500033", "Meera S", "2026-11-18T18:22:00", "returned", "Delhivery", "DL883355", "110017", "Cold Brew 6-pack x1", "540"],
]

SEED_TICKETS = [
    ["T501", "9876500011", "2026-11-26T11:00:00", "whatsapp", "where is my order??", "open"],
    ["T502", "9876500033", "2026-11-26T12:30:00", "email", "I never got my coffee, refund please", "open"],
]

FIRST_NAMES = [
    "Aarav", "Ananya", "Vivaan", "Diya", "Aditya", "Ishita", "Kabir", "Neha",
    "Rohan", "Priya", "Siddharth", "Kavya", "Arjun", "Sneha", "Vikram", "Pooja",
    "Karan", "Nisha", "Rahul", "Tanvi", "Nikhil", "Riya", "Dev", "Shruti",
]
LAST_INITIALS = list("ABCDEFGHKLMNPRSTV")

CATALOG = [
    ("Cold Brew 6-pack x1", 540),
    ("Hazelnut Cold Brew 6-pack x1", 540),
    ("Cold Brew Starter Bundle x1", 999),
    ("Beans 250g x1", 399),
    ("Beans 250g x2", 798),
    ("Beans 500g x1", 749),
    ("Instant Coffee x1", 249),
    ("Instant Coffee x2", 498),
    ("Instant Coffee x3", 747),
]

PINCODES = ["560034", "400050", "110017", "380015", "411001", "500081", "600001", "700001", "302001"]
COURIERS = [("Delhivery", "DL"), ("BlueDart", "BD"), ("Xpressbees", "XB"), ("DTDC", "DT")]


def generate_data(total_orders=1000, seed=42):
    rng = random.Random(seed)
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data_dir = os.path.join(base_dir, "data")
    os.makedirs(data_dir, exist_ok=True)

    # Create a pool of ~450 customers so many customers have multiple orders
    customers = [
        ("9876500011", "Asha R", "560034"),
        ("9876500022", "Rohit K", "400050"),
        ("9876500033", "Meera S", "110017"),
    ]
    used_phones = {c[0] for c in customers}
    while len(customers) < 450:
        phone = f"9{rng.randint(100000000, 999999999)}"
        if phone in used_phones:
            continue
        used_phones.add(phone)
        name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_INITIALS)}"
        customers.append((phone, name, rng.choice(PINCODES)))

    orders = list(SEED_ORDERS)
    # Reference window: Nov 12, 2026 to Dec 12, 2026 so we get both fresh and >7-day shipped orders
    end_dt = datetime(2026, 12, 12, 18, 0, 0)
    start_dt = end_dt - timedelta(days=30)

    next_order_num = 10235
    awb_counter = 884000

    for _ in range(total_orders - len(SEED_ORDERS)):
        phone, name, pincode = rng.choice(customers)
        order_id = f"DB{next_order_num}"
        next_order_num += 1

        offset_seconds = rng.randint(0, int((end_dt - start_dt).total_seconds()))
        created_at = (start_dt + timedelta(seconds=offset_seconds)).strftime("%Y-%m-%dT%H:%M:%S")

        # Realistic status distribution: mostly delivered, some shipped/packed, a few returned
        status = rng.choices(
            ["delivered", "shipped", "packed", "returned"],
            weights=[0.58, 0.22, 0.14, 0.06],
            k=1,
        )[0]

        if status == "packed":
            courier, awb = "", ""
        else:
            courier_name, prefix = rng.choice(COURIERS)
            awb_counter += rng.randint(1, 17)
            courier = courier_name
            awb = f"{prefix}{awb_counter}"

        item_name, total = rng.choice(CATALOG)
        orders.append([order_id, phone, name, created_at, status, courier, awb, pincode, item_name, str(total)])

    orders_path = os.path.join(data_dir, "orders.csv")
    with open(orders_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["order_id", "customer_phone", "customer_name", "created_at", "status", "courier", "awb", "pincode", "items", "total"])
        writer.writerows(orders)

    # Build realistic support tickets including repeat open-ticket customers
    extra_tickets = [
        # Second open ticket for Asha R (9876500011) -> triggers ">1 open ticket" flag
        ["T503", "9876500011", "2026-12-10T09:15:00", "email", "Still waiting on my packed instant coffee order too!", "open"],
    ]

    # Group by customer latest order so demo ticket messages match each customer's actual latest order
    seed_phones = {"9876500011", "9876500022", "9876500033"}
    latest_by_phone = {}
    for o in orders[4:]:
        phone, created_at, st = o[1], o[3], o[4]
        if phone in seed_phones:
            continue
        if phone not in latest_by_phone or created_at > latest_by_phone[phone][0]:
            latest_by_phone[phone] = (created_at, st)

    shipped_custs = [p for p, (_, st) in latest_by_phone.items() if st == "shipped"][:3]
    packed_custs = [p for p, (_, st) in latest_by_phone.items() if st == "packed"][:2]
    delivered_custs = [p for p, (_, st) in latest_by_phone.items() if st == "delivered"][:2]
    returned_custs = [p for p, (_, st) in latest_by_phone.items() if st == "returned"][:1]

    ticket_num = 504
    sample_cases = [
        (shipped_custs[0], "whatsapp", "Tracking hasn't updated in days, where is my parcel?", "open"),
        (shipped_custs[0], "email", "Following up again on my delayed cold brew order.", "open"),  # >1 open ticket
        (shipped_custs[1], "whatsapp", "Hi, can you share my courier tracking link?", "open"),
        (packed_custs[0], "whatsapp", "Placed order yesterday, has it shipped yet?", "open"),
        (packed_custs[1], "email", "Need to know when my beans will dispatch.", "open"),
        (delivered_custs[0], "whatsapp", "App says delivered but I didn't collect it yet.", "open"),
        (returned_custs[0], "email", "Order shows returned to origin, please resend or refund.", "open"),
        (delivered_custs[1], "whatsapp", "Got my order, thanks!", "closed"),
    ]
    for idx, (phone, channel, msg, t_status) in enumerate(sample_cases):
        ts = (datetime(2026, 12, 11, 10, 0, 0) + timedelta(hours=idx * 3)).strftime("%Y-%m-%dT%H:%M:%S")
        extra_tickets.append([f"T{ticket_num}", phone, ts, channel, msg, t_status])
        ticket_num += 1

    tickets_path = os.path.join(data_dir, "tickets.csv")
    with open(tickets_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["ticket_id", "customer_phone", "created_at", "channel", "message", "status"])
        writer.writerows(SEED_TICKETS + extra_tickets)

    print(f"Generated {len(orders)} orders -> {orders_path}")
    print(f"Generated {len(SEED_TICKETS) + len(extra_tickets)} tickets -> {tickets_path}")


if __name__ == "__main__":
    generate_data()
