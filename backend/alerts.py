import sqlite3
from datetime import datetime, timedelta

DB_PATH = "database.db"

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def generate_alerts():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("DELETE FROM alerts WHERE resolved = 0")

    cur.execute("SELECT * FROM medicines")
    medicines = cur.fetchall()

    today = datetime.today()
    new_alerts = []

    for med in medicines:
        if med["quantity"] == 0:
            new_alerts.append({
                "medicine_id": med["id"],
                "medicine_name": med["name"],
                "alert_type": "out_of_stock",
                "message": f"{med['name']} is completely OUT OF STOCK! Immediate reorder required.",
                "severity": "critical"
            })
        elif med["quantity"] < med["min_stock"]:
            pct = round((med["quantity"] / med["min_stock"]) * 100)
            new_alerts.append({
                "medicine_id": med["id"],
                "medicine_name": med["name"],
                "alert_type": "low_stock",
                "message": f"{med['name']} is low — {med['quantity']} {med['unit']} remaining ({pct}% of minimum stock).",
                "severity": "warning" if pct > 40 else "critical"
            })

        if med["expiry_date"]:
            expiry = datetime.strptime(med["expiry_date"], "%Y-%m-%d")
            days_to_expiry = (expiry - today).days

            if days_to_expiry < 0:
                new_alerts.append({
                    "medicine_id": med["id"],
                    "medicine_name": med["name"],
                    "alert_type": "expired",
                    "message": f"{med['name']} EXPIRED {abs(days_to_expiry)} days ago! Remove from stock immediately.",
                    "severity": "critical"
                })
            elif days_to_expiry <= 7:
                new_alerts.append({
                    "medicine_id": med["id"],
                    "medicine_name": med["name"],
                    "alert_type": "expiring_soon",
                    "message": f"{med['name']} expires in {days_to_expiry} day(s). Urgent!",
                    "severity": "critical"
                })
            elif days_to_expiry <= 30:
                new_alerts.append({
                    "medicine_id": med["id"],
                    "medicine_name": med["name"],
                    "alert_type": "expiring_soon",
                    "message": f"{med['name']} expires in {days_to_expiry} days on {med['expiry_date']}.",
                    "severity": "warning"
                })
            elif days_to_expiry <= 60:
                new_alerts.append({
                    "medicine_id": med["id"],
                    "medicine_name": med["name"],
                    "alert_type": "expiring_notice",
                    "message": f"{med['name']} expires in {days_to_expiry} days — plan ahead.",
                    "severity": "info"
                })

    for alert in new_alerts:
        cur.execute("""
            INSERT INTO alerts (medicine_id, medicine_name, alert_type, message, severity)
            VALUES (?, ?, ?, ?, ?)
        """, (alert["medicine_id"], alert["medicine_name"],
              alert["alert_type"], alert["message"], alert["severity"]))

    conn.commit()
    conn.close()
    return len(new_alerts)

def get_alerts(resolved=False):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT * FROM alerts WHERE resolved = ?
        ORDER BY
            CASE severity WHEN 'critical' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END,
            created_at DESC
    """, (1 if resolved else 0,))
    alerts = [dict(row) for row in cur.fetchall()]
    conn.close()
    return alerts

def resolve_alert(alert_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE alerts SET resolved = 1 WHERE id = ?", (alert_id,))
    conn.commit()
    conn.close()