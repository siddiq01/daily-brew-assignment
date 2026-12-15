"""
part_c/app.py: Flask web app for Daily Brew's "Where is my order?" support tool.
Run from repo root: python part_c/app.py
"""

import os
import sys
from flask import Flask, jsonify, render_template, request

# Ensure imports work regardless of whether run from repo root or part_c/
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db import (  # noqa: E402
    get_flagged_summary,
    get_open_tickets_with_context,
    init_db,
    resolve_ticket,
    search_customer_orders,
)

app = Flask(__name__)


@app.route("/")
def index():
    init_db()
    query = request.args.get("q", "").strip()
    search_result = search_customer_orders(query) if query else None
    open_tickets = get_open_tickets_with_context()
    flags = get_flagged_summary()
    return render_template(
        "index.html",
        query=query,
        search_result=search_result,
        open_tickets=open_tickets,
        flags=flags,
    )


@app.route("/api/tickets/<ticket_id>/send", methods=["POST"])
def send_ticket_reply(ticket_id):
    data = request.get_json(silent=True) or {}
    reply_text = (data.get("reply") or "").strip()
    if not reply_text:
        return jsonify({"ok": False, "error": "Reply cannot be empty."}), 400
    result = resolve_ticket(ticket_id, reply_text)
    return jsonify(result)


@app.route("/api/reset-demo", methods=["POST"])
def reset_demo():
    """Rebuild SQLite DB from CSVs so demo tickets can be re-tested anytime."""
    init_db(force_rebuild=True)
    return jsonify({"ok": True})


if __name__ == "__main__":
    init_db()
    app.run(host="127.0.0.1", port=5000, debug=False)
