"""
part_c/db.py: SQLite storage and indexed lookup helpers for the support tool.
"""

import csv
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(BASE_DIR, "support.db")


@contextmanager
def get_connection(db_path=DB_PATH):
    """Open a SQLite connection and guarantee it closes on exit (prevents Windows file locks)."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def init_db(db_path=DB_PATH, force_rebuild=False):
    """Create tables & indexes and load orders.csv / tickets.csv into SQLite."""
    if os.path.exists(db_path) and not force_rebuild:
        return

    orders_csv = os.path.join(DATA_DIR, "orders.csv")
    tickets_csv = os.path.join(DATA_DIR, "tickets.csv")
    if not os.path.exists(orders_csv) or not os.path.exists(tickets_csv):
        from scripts.generate_orders import generate_data
        generate_data()

    with get_connection(db_path) as conn:
        conn.executescript(
            """
            DROP TABLE IF EXISTS orders;
            DROP TABLE IF EXISTS tickets;

            CREATE TABLE orders (
                order_id TEXT PRIMARY KEY,
                customer_phone TEXT NOT NULL,
                customer_name TEXT NOT NULL,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL,
                courier TEXT,
                awb TEXT,
                pincode TEXT NOT NULL,
                items TEXT NOT NULL,
                total INTEGER NOT NULL
            );

            CREATE TABLE tickets (
                ticket_id TEXT PRIMARY KEY,
                customer_phone TEXT NOT NULL,
                created_at TEXT NOT NULL,
                channel TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT NOT NULL
            );

            -- B-tree indexes keep lookup fast even at 1 lakh (100,000+) orders
            CREATE INDEX idx_orders_phone_date ON orders(customer_phone, created_at DESC);
            CREATE INDEX idx_orders_awb ON orders(awb);
            CREATE INDEX idx_tickets_phone_status ON tickets(customer_phone, status);
            """
        )

        with open(orders_csv, encoding="utf-8") as f:
            reader = csv.DictReader(f)
            conn.executemany(
                """
                INSERT INTO orders (
                    order_id, customer_phone, customer_name, created_at,
                    status, courier, awb, pincode, items, total
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        r["order_id"],
                        r["customer_phone"],
                        r["customer_name"],
                        r["created_at"],
                        r["status"],
                        r["courier"],
                        r["awb"],
                        r["pincode"],
                        r["items"],
                        int(r["total"]),
                    )
                    for r in reader
                ],
            )

        with open(tickets_csv, encoding="utf-8") as f:
            reader = csv.DictReader(f)
            conn.executemany(
                """
                INSERT INTO tickets (
                    ticket_id, customer_phone, created_at, channel, message, status
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        r["ticket_id"],
                        r["customer_phone"],
                        r["created_at"],
                        r["channel"],
                        r["message"],
                        r["status"],
                    )
                    for r in reader
                ],
            )
        conn.commit()


def is_delayed_shipped(order_dict, now=None):
    """Flag rule: shipped more than 7 days ago and still not delivered."""
    if order_dict["status"] != "shipped":
        return False
    ref = now or datetime.now()
    created_dt = datetime.fromisoformat(order_dict["created_at"])
    return (ref - created_dt) > timedelta(days=7)


def days_ago(iso_str, now=None):
    ref = now or datetime.now()
    created_dt = datetime.fromisoformat(iso_str)
    return max(0, (ref - created_dt).days)


def build_suggested_reply(order, delayed=False):
    """Generate an editable support reply template based on latest order status."""
    if not order:
        return (
            "Hi! Thanks for reaching out to Daily Brew. Could you please share "
            "your order ID so we can check this right away?"
        )

    name = order["customer_name"].split()[0]
    oid = order["order_id"]
    status = order["status"]

    if status == "packed":
        return (
            f"Hi {name}, your Daily Brew order {oid} ({order['items']}) is packed "
            f"and ready for pickup! It will be handed over to our courier partner "
            f"shortly and you'll receive the tracking link once dispatched."
        )
    if status == "shipped":
        courier = order["courier"] or "our courier partner"
        awb = order["awb"] or "pending"
        if delayed:
            return (
                f"Hi {name}, we sincerely apologize for the delay on order {oid} "
                f"(shipped via {courier}, AWB {awb}). Because it has been in transit "
                f"for over 7 days, we've escalated this with {courier} and will update "
                f"you within 24 hours — or arrange a replacement/refund if stuck."
            )
        return (
            f"Hi {name}, your Daily Brew order {oid} has been shipped via {courier} "
            f"(AWB: {awb}). Delivery typically takes 3–7 business days depending on "
            f"your pin code ({order['pincode']})."
        )
    if status == "delivered":
        return (
            f"Hi {name}, our records show your order {oid} ({order['items']}) was "
            f"delivered via {order['courier']} (AWB: {order['awb']}). If you haven't "
            f"received it or noticed any issue, please reply here so we can investigate immediately."
        )
    if status == "returned":
        return (
            f"Hi {name}, your order {oid} ({order['items']}) was marked as returned "
            f"to origin by {order['courier']} (AWB: {order['awb']}). Would you like us "
            f"to process a full refund or reship it to pin code {order['pincode']}?"
        )
    return f"Hi {name}, we are checking the status of your order {oid} and will update you shortly."


def search_customer_orders(query, db_path=DB_PATH):
    """
    Search by phone number, order ID, or AWB.
    Resolves the matching customer's phone and returns ALL of their orders, newest first.
    """
    q = query.strip()
    if not q:
        return {"matched_phone": None, "orders": [], "open_ticket_count": 0}
    q_upper = q.upper()

    now = datetime.now()
    with get_connection(db_path) as conn:
        # Step 1: Resolve customer_phone via indexed equality lookups (uppercase in Python so B-tree indexes apply)
        row = conn.execute(
            """
            SELECT customer_phone FROM orders
            WHERE customer_phone = ?
               OR order_id = ?
               OR awb = ?
            LIMIT 1
            """,
            (q, q_upper, q_upper),
        ).fetchone()

        if not row:
            return {"matched_phone": None, "orders": [], "open_ticket_count": 0}

        phone = row["customer_phone"]

        # Step 2: Fetch ALL orders for that customer, newest first
        order_rows = conn.execute(
            """
            SELECT * FROM orders
            WHERE customer_phone = ?
            ORDER BY created_at DESC
            """,
            (phone,),
        ).fetchall()

        open_tickets_row = conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM tickets
            WHERE customer_phone = ? AND status = 'open'
            """,
            (phone,),
        ).fetchone()

    orders = []
    for r in order_rows:
        d = dict(r)
        d["delayed_shipped"] = is_delayed_shipped(d, now=now)
        d["days_ago"] = days_ago(d["created_at"], now=now)
        d["is_exact_match"] = (
            q.upper() == d["order_id"].upper()
            or (d["awb"] and q.upper() == d["awb"].upper())
            or q == d["customer_phone"]
        )
        orders.append(d)

    return {
        "matched_phone": phone,
        "orders": orders,
        "open_ticket_count": open_tickets_row["cnt"],
    }


def get_open_tickets_with_context(db_path=DB_PATH):
    """Return all open tickets paired with customer's latest order, flags, and suggested reply."""
    now = datetime.now()
    with get_connection(db_path) as conn:
        open_tickets = conn.execute(
            """
            SELECT * FROM tickets
            WHERE status = 'open'
            ORDER BY created_at DESC
            """
        ).fetchall()

        # Count open tickets per customer for the ">1 open ticket" flag
        counts = {
            r["customer_phone"]: r["cnt"]
            for r in conn.execute(
                """
                SELECT customer_phone, COUNT(*) AS cnt
                FROM tickets
                WHERE status = 'open'
                GROUP BY customer_phone
                """
            ).fetchall()
        }

        enriched = []
        for t in open_tickets:
            ticket = dict(t)
            latest = conn.execute(
                """
                SELECT * FROM orders
                WHERE customer_phone = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (ticket["customer_phone"],),
            ).fetchone()

            latest_order = dict(latest) if latest else None
            delayed = is_delayed_shipped(latest_order, now=now) if latest_order else False
            if latest_order:
                latest_order["delayed_shipped"] = delayed
                latest_order["days_ago"] = days_ago(latest_order["created_at"], now=now)

            open_count = counts.get(ticket["customer_phone"], 1)
            enriched.append(
                {
                    **ticket,
                    "latest_order": latest_order,
                    "open_ticket_count": open_count,
                    "multi_open_tickets": open_count > 1,
                    "delayed_shipped": delayed,
                    "suggested_reply": build_suggested_reply(latest_order, delayed=delayed),
                }
            )
    return enriched


def get_flagged_summary(db_path=DB_PATH):
    """Return counts and lists for both required support flags."""
    now = datetime.now()
    cutoff = (now - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S")
    with get_connection(db_path) as conn:
        delayed_orders = [
            {**dict(r), "days_ago": days_ago(r["created_at"], now=now)}
            for r in conn.execute(
                """
                SELECT * FROM orders
                WHERE status = 'shipped' AND created_at < ?
                ORDER BY created_at ASC
                """,
                (cutoff,),
            ).fetchall()
        ]
        repeat_ticket_customers = [
            dict(r)
            for r in conn.execute(
                """
                SELECT customer_phone, COUNT(*) AS open_count
                FROM tickets
                WHERE status = 'open'
                GROUP BY customer_phone
                HAVING COUNT(*) > 1
                ORDER BY open_count DESC
                """
            ).fetchall()
        ]
        total_orders = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    return {
        "total_orders": total_orders,
        "delayed_orders": delayed_orders,
        "repeat_ticket_customers": repeat_ticket_customers,
    }


def resolve_ticket(ticket_id, reply_text, db_path=DB_PATH):
    """Mark a ticket closed after support reviews/edits and sends the reply."""
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE tickets SET status = 'closed' WHERE ticket_id = ?",
            (ticket_id,),
        )
        conn.commit()
    return {"ok": True, "ticket_id": ticket_id, "sent_reply": reply_text}
