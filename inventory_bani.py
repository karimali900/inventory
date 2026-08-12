import os
import smtplib
import sqlite3
import time
from contextlib import asynccontextmanager
from datetime import datetime
from email.mime.text import MIMEText
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

DB_PATH = Path("inventory.db")

SMTP_SERVER = os.environ.get("SMTP_SERVER", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASS = os.environ.get("SMTP_PASS", "")
ALERT_EMAILS = os.environ.get("ALERT_EMAILS", "").split(",") if os.environ.get("ALERT_EMAILS") else []

#WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "")

def send_email(subject: str, body: str, html_body: str = "") -> str:
    if not SMTP_PASS:
        return "SMTP password not configured (set SMTP_PASS)"
    if not ALERT_EMAILS:
        return "No alert emails configured (set ALERT_EMAILS)"
    try:
        msg = MIMEText(html_body, "html") if html_body else MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = SMTP_USER
        msg["To"] = ", ".join(ALERT_EMAILS)
        if SMTP_PORT == 465:
            with smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT) as server:
                server.login(SMTP_USER, SMTP_PASS)
                server.send_message(msg)
        else:
            with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
                server.starttls()
                server.login(SMTP_USER, SMTP_PASS)
                server.send_message(msg)
        return ""
    except Exception as e:
        return str(e)

def send_webhook(subject: str, body: str) -> str:
    if not WEBHOOK_URL:
        return "No webhook URL configured (set WEBHOOK_URL)"
    try:
        import urllib.request
        import json
        data = json.dumps({"subject": subject, "body": body, "source": "inventory"}).encode()
        req = urllib.request.Request(WEBHOOK_URL, data=data, headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10)
        return ""
    except Exception as e:
        return str(e)

def build_alert_html(items: list, threshold_items: list = None):
    threshold_items = threshold_items or items
    rows = ""
    for i in items:
        status = i["current_stock"] <= i["warning_threshold"]
        en_badge = '<span style="background:#eab308;color:#000;padding:2px 8px;border-radius:4px;font-weight:bold">LOW</span>' if status else '<span style="background:#22c55e;color:#fff;padding:2px 8px;border-radius:4px;">OK</span>'
        ar_badge = '<span style="background:#eab308;color:#000;padding:2px 8px;border-radius:4px;font-weight:bold">منخفض</span>' if status else '<span style="background:#22c55e;color:#fff;padding:2px 8px;border-radius:4px;">جيد</span>'
        rows += f"<tr><td style='padding:6px 10px;border-bottom:1px solid #ddd'>{i['name']}</td><td style='padding:6px 10px;border-bottom:1px solid #ddd;text-align:right'>{i['current_stock']}</td><td style='padding:6px 10px;border-bottom:1px solid #ddd;text-align:right'>{i['warning_threshold']}</td><td style='padding:6px 10px;border-bottom:1px solid #ddd;text-align:center'>{en_badge} {ar_badge}</td></tr>"
    svg = _svg_chart(items)
    return f"""<!DOCTYPE html>
<html dir="ltr">
<head><meta charset="utf-8"></head>
<body style="font-family:'Segoe UI',Arial,sans-serif;background:#f8fafc;padding:20px;margin:0">
<div style="max-width:700px;margin:auto">
  <div style="background:linear-gradient(135deg,#0369a1,#0284c7);color:white;padding:20px;border-radius:12px 12px 0 0;text-align:center">
    <h1 style="margin:0;font-size:20px">📊 Inventory Report / تقرير المخزون</h1>
  </div>
  {svg}
  <div style="background:white;border-radius:0 0 12px 12px;overflow:hidden;border:1px solid #e2e8f0">
    <table style="width:100%;border-collapse:collapse;font-size:13px">
      <thead>
        <tr style="background:#0369a1;color:white">
          <th style="padding:10px;text-align:left">Item / الصنف</th>
          <th style="padding:10px;text-align:right">Stock / المخزون</th>
          <th style="padding:10px;text-align:right">Threshold / الحد</th>
          <th style="padding:10px;text-align:center">Status / الحالة</th>
        </tr>
      </thead>
      <tbody>{rows}</tbody>
    </table>
  </div>
  <p style="color:#94a3b8;font-size:11px;margin-top:12px;text-align:center">Inventory System — نظام إدارة المخزون</p>
</div>
</body></html>"""

def _svg_chart(items):
    if not items:
        return ""
    values = [i["current_stock"] for i in items]
    thresh = [i["warning_threshold"] for i in items]
    max_v = max(max(values), max(thresh), 1)
    n = len(items)
    w = max(500, n * 90)
    h = 260
    bar_w = max(28, min(55, (w - 60) // n - 12))
    bars = ""
    labels = ""
    for idx, (i, v, t) in enumerate(zip(items, values, thresh)):
        bx = 35 + idx * (bar_w + 14)
        bh = (v / max_v) * 180
        th = (t / max_v) * 180
        color = "#eab308" if v <= t else "#38bdf8"
        bars += f'<rect x="{bx}" y="{205 - bh}" width="{bar_w}" height="{bh}" fill="{color}" rx="4" />'
        bars += f'<line x1="{bx}" y1="{205 - th}" x2="{bx + bar_w}" y2="{205 - th}" stroke="#ef4444" stroke-width="2" stroke-dasharray="4,3" />'
        labels += f'<text x="{bx + bar_w / 2}" y="226" text-anchor="middle" font-size="10" fill="#475569">{i["name"]}</text>'
        labels += f'<text x="{bx + bar_w / 2}" y="238" text-anchor="middle" font-size="9" fill="#94a3b8">{v} / {t}</text>'
    return f'''<div style="background:white;padding:16px;border-left:1px solid #e2e8f0;border-right:1px solid #e2e8f0">
  <svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" style="display:block;margin:auto">
    <line x1="25" y1="205" x2="{w - 15}" y2="205" stroke="#cbd5e1" stroke-width="1"/>
    <line x1="25" y1="25" x2="25" y2="205" stroke="#cbd5e1" stroke-width="1"/>
    {bars}
    {labels}
    <text x="{w - 10}" y="16" text-anchor="end" font-size="9" fill="#94a3b8">Stock Level / مستوى المخزون</text>
  </svg>
</div>'''

def get_db():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            description TEXT DEFAULT '',
            current_stock REAL NOT NULL DEFAULT 0,
            warning_threshold REAL NOT NULL DEFAULT 10,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_id INTEGER NOT NULL,
            type TEXT NOT NULL CHECK(type IN ('addition', 'distribution')),
            quantity REAL NOT NULL,
            previous_stock REAL NOT NULL,
            new_stock REAL NOT NULL,
            note TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY (item_id) REFERENCES items(id)
        );
        CREATE TABLE IF NOT EXISTS distributions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_id INTEGER NOT NULL,
            station TEXT NOT NULL,
            weight REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL,
            FOREIGN KEY (item_id) REFERENCES items(id)
        );
    """)
    conn.close()

class ItemCreate(BaseModel):
    name: str
    description: str = ""
    beginning_stock: float = 0
    warning_threshold: float = 10

class ItemUpdate(BaseModel):
    description: str | None = None
    warning_threshold: float | None = None

class StockChange(BaseModel):
    quantity: float
    note: str = ""

class DistributionCreate(BaseModel):
    station: str
    weight: float

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(title="Inventory Accounting", lifespan=lifespan)
templates = Jinja2Templates(directory="templates")

@app.get("/inventory", response_class=HTMLResponse)
async def inventory_page(request: Request):
    return templates.TemplateResponse(request=request, name="inventory.html", context={"request": request})

@app.get("/", response_class=HTMLResponse)
async def root_redirect():
    return HTMLResponse('<html><head><meta http-equiv="refresh" content="0;url=/inventory"></head><body></body></html>')

@app.get("/api/inventory/items")
async def list_items():
    conn = get_db()
    rows = conn.execute("SELECT * FROM items ORDER BY name").fetchall()
    conn.close()
    return [dict(r) for r in rows]

@app.get("/api/inventory/items/{item_id}")
async def get_item(item_id: int):
    conn = get_db()
    row = conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(404, "Item not found")
    return dict(row)

@app.post("/api/inventory/items")
async def create_item(data: ItemCreate):
    conn = get_db()
    now = datetime.utcnow().isoformat()
    try:
        conn.execute(
            "INSERT INTO items (name, description, current_stock, warning_threshold, created_at, updated_at) VALUES (?,?,?,?,?,?)",
            (data.name, data.description, data.beginning_stock, data.warning_threshold, now, now),
        )
        conn.commit()
        item_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        if data.beginning_stock > 0:
            conn.execute(
                "INSERT INTO transactions (item_id, type, quantity, previous_stock, new_stock, note, created_at) VALUES (?, 'addition', ?, 0, ?, 'Beginning inventory', ?)",
                (item_id, data.beginning_stock, data.beginning_stock, now),
            )
            conn.commit()
        row = conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        conn.close()
        return dict(row)
    except sqlite3.IntegrityError:
        conn.close()
        raise HTTPException(400, f"Item '{data.name}' already exists")

@app.put("/api/inventory/items/{item_id}")
async def update_item(item_id: int, data: ItemUpdate):
    conn = get_db()
    row = conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, "Item not found")
    updates = {}
    if data.description is not None:
        updates["description"] = data.description
    if data.warning_threshold is not None:
        updates["warning_threshold"] = data.warning_threshold
    if updates:
        updates["updated_at"] = datetime.utcnow().isoformat()
        for k, v in updates.items():
            conn.execute(f"UPDATE items SET {k}=? WHERE id=?", (v, item_id))
        conn.commit()
    row = conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    conn.close()
    return dict(row)

@app.post("/api/inventory/items/{item_id}/add")
async def add_stock(item_id: int, data: StockChange):
    if data.quantity <= 0:
        raise HTTPException(400, "Quantity must be positive")
    conn = get_db()
    row = conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, "Item not found")
    prev = row["current_stock"]
    new_stock = prev + data.quantity
    now = datetime.utcnow().isoformat()
    conn.execute("UPDATE items SET current_stock=?, updated_at=? WHERE id=?", (new_stock, now, item_id))
    conn.execute(
        "INSERT INTO transactions (item_id, type, quantity, previous_stock, new_stock, note, created_at) VALUES (?, 'addition', ?, ?, ?, ?, ?)",
        (item_id, data.quantity, prev, new_stock, data.note, now),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    conn.close()
    return dict(row)

@app.get("/api/inventory/items/{item_id}/transactions")
async def get_transactions(item_id: int, limit: int = 50):
    conn = get_db()
    row = conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, "Item not found")
    rows = conn.execute(
        "SELECT * FROM transactions WHERE item_id=? ORDER BY created_at DESC LIMIT ?",
        (item_id, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]

@app.post("/api/inventory/items/{item_id}/distribute")
async def distribute_stock(item_id: int, data: DistributionCreate):
    if data.weight <= 0:
        raise HTTPException(400, "Weight must be positive")
    conn = get_db()
    row = conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, "Item not found")
    now = datetime.utcnow().isoformat()
    conn.execute(
        "INSERT INTO distributions (item_id, station, weight, status, created_at) VALUES (?, ?, ?, 'pending', ?)",
        (item_id, data.station, data.weight, now),
    )
    conn.commit()
    dist_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    dist = conn.execute("SELECT * FROM distributions WHERE id=?", (dist_id,)).fetchone()
    conn.close()
    return dict(dist)

@app.get("/api/inventory/items/{item_id}/distributions")
async def get_distributions(item_id: int, limit: int = 50):
    conn = get_db()
    row = conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, "Item not found")
    rows = conn.execute(
        "SELECT * FROM distributions WHERE item_id=? ORDER BY created_at DESC LIMIT ?",
        (item_id, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]

@app.get("/api/inventory/distributions")
async def list_all_distributions(limit: int = 100):
    conn = get_db()
    rows = conn.execute(
        """SELECT d.*, i.name as item_name FROM distributions d
           JOIN items i ON i.id = d.item_id
           ORDER BY d.created_at DESC LIMIT ?""",
        (limit,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]

@app.put("/api/inventory/distributions/{dist_id}/complete")
async def complete_distribution(dist_id: int):
    conn = get_db()
    dist = conn.execute("SELECT * FROM distributions WHERE id=?", (dist_id,)).fetchone()
    if not dist:
        conn.close()
        raise HTTPException(404, "Distribution not found")
    if dist["status"] == "completed":
        conn.close()
        return dict(dist)
    item_id = dist["item_id"]
    item = conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    weight = dist["weight"]
    prev = item["current_stock"]
    if prev < weight:
        conn.close()
        raise HTTPException(400, f"Insufficient stock. Available: {prev}, required: {weight}")
    new_stock = prev - weight
    now = datetime.utcnow().isoformat()
    conn.execute("UPDATE items SET current_stock=?, updated_at=? WHERE id=?", (new_stock, now, item_id))
    conn.execute(
        "INSERT INTO transactions (item_id, type, quantity, previous_stock, new_stock, note, created_at) VALUES (?, 'distribution', ?, ?, ?, ?, ?)",
        (item_id, weight, prev, new_stock, f"Distribution to {dist['station']}", now),
    )
    conn.execute("UPDATE distributions SET status='completed' WHERE id=?", (dist_id,))
    conn.commit()
    dist = conn.execute("SELECT * FROM distributions WHERE id=?", (dist_id,)).fetchone()
    if new_stock <= item["warning_threshold"]:
        low_items = conn.execute("SELECT * FROM items WHERE current_stock <= warning_threshold").fetchall()
        html = build_alert_html([dict(r) for r in low_items])
        text = f"Low Stock Alert: {item['name']} - Stock: {new_stock}/{item['warning_threshold']}"
        send_email(f"Low Stock Alert: {item['name']}", text, html)
        send_webhook(f"Low Stock Alert: {item['name']}", text)
    conn.close()
    return dict(dist)

@app.get("/api/inventory/history")
async def get_global_history(limit: int = 50, offset: int = 0):
    conn = get_db()
    rows = conn.execute(
        """SELECT t.*, i.name as item_name FROM transactions t
           JOIN items i ON i.id = t.item_id
           ORDER BY t.created_at DESC LIMIT ? OFFSET ?""",
        (limit, offset),
    ).fetchall()
    total = conn.execute("SELECT COUNT(*) as c FROM transactions").fetchone()["c"]
    conn.close()
    return {"transactions": [dict(r) for r in rows], "total": total}

@app.get("/api/inventory/report")
async def get_report():
    conn = get_db()
    items = conn.execute("SELECT * FROM items ORDER BY name").fetchall()
    dist_data = conn.execute(
        """SELECT station, SUM(weight) as total FROM distributions
           WHERE status='completed' GROUP BY station ORDER BY total DESC"""
    ).fetchall()
    recent = conn.execute(
        """SELECT d.*, i.name as item_name FROM distributions d
           JOIN items i ON i.id = d.item_id
           WHERE d.status='completed' ORDER BY d.created_at DESC LIMIT 20"""
    ).fetchall()
    conn.close()
    return {
        "items": [dict(r) for r in items],
        "distributions_by_station": [dict(r) for r in dist_data],
        "recent": [dict(r) for r in recent],
    }

@app.post("/api/inventory/send-report")
async def send_report_manual():
    conn = get_db()
    low_items = conn.execute("SELECT * FROM items WHERE current_stock <= warning_threshold").fetchall()
    all_items = conn.execute("SELECT * FROM items").fetchall()
    conn.close()
    html = build_alert_html([dict(r) for r in all_items], [dict(r) for r in low_items])
    text = "Inventory Report - " + ", ".join(f"{i['name']}: {i['current_stock']}" for i in all_items)
    email_err = send_email("Inventory Report", text, html)
    webhook_err = send_webhook("Inventory Report", text)
    errors = []
    if email_err: errors.append("Email: " + email_err)
    if webhook_err: errors.append("Webhook: " + webhook_err)
    return {"ok": not errors, "sent_to": ALERT_EMAILS if ALERT_EMAILS else [], "webhook": bool(WEBHOOK_URL), "errors": errors}

@app.get("/api/inventory/alerts")
async def get_alerts():
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM items WHERE current_stock <= warning_threshold ORDER BY current_stock ASC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]

if __name__ == "__main__":
    import uvicorn
    import webbrowser
    import threading

    def open_browser():
        time.sleep(2)
        webbrowser.open("http://127.0.0.1:8002")

    threading.Thread(target=open_browser, daemon=True).start()
    uvicorn.run("inventory_bani:app", host="0.0.0.0", port=8002, reload=True)
