from flask import Flask, jsonify, request
from flask_cors import CORS
from models import init_db, get_db
from alerts import generate_alerts, get_alerts, resolve_alert
from ml_model import get_all_predictions, predict_demand, get_historical_consumption
from datetime import datetime

app = Flask(__name__)
CORS(app)

init_db()
generate_alerts()

@app.route("/api/dashboard", methods=["GET"])
def dashboard():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("SELECT COUNT(*) FROM medicines")
    total_medicines = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM medicines WHERE quantity < min_stock")
    low_stock_count = cur.fetchone()[0]

    cur.execute("""
        SELECT COUNT(*) FROM medicines
        WHERE expiry_date IS NOT NULL
        AND julianday(expiry_date) - julianday('now') <= 30
        AND julianday(expiry_date) - julianday('now') >= 0
    """)
    expiring_soon = cur.fetchone()[0]

    cur.execute("""
        SELECT COUNT(*) FROM medicines
        WHERE expiry_date IS NOT NULL
        AND julianday(expiry_date) - julianday('now') < 0
    """)
    expired_count = cur.fetchone()[0]

    cur.execute("SELECT SUM(quantity * price_per_unit) FROM medicines")
    total_value = cur.fetchone()[0] or 0

    cur.execute("""
        SELECT SUM(quantity) FROM transactions
        WHERE type = 'dispensed' AND date >= date('now', '-7 days')
    """)
    weekly_dispensed = cur.fetchone()[0] or 0

    cur.execute("""
        SELECT SUM(quantity) FROM transactions
        WHERE type = 'restocked' AND date >= date('now', '-30 days')
    """)
    monthly_restock = cur.fetchone()[0] or 0

    cur.execute("SELECT category, COUNT(*) as cnt FROM medicines GROUP BY category")
    categories = [dict(row) for row in cur.fetchall()]

    cur.execute("""
        SELECT medicine_name, SUM(quantity) as total
        FROM transactions WHERE type = 'dispensed'
        AND date >= date('now', '-30 days')
        GROUP BY medicine_name ORDER BY total DESC LIMIT 5
    """)
    top_consumed = [dict(row) for row in cur.fetchall()]

    cur.execute("""
        SELECT strftime('%Y-%m', date) as month, SUM(quantity) as total
        FROM transactions WHERE type = 'dispensed'
        AND date >= date('now', '-180 days')
        GROUP BY month ORDER BY month
    """)
    monthly_trend = [dict(row) for row in cur.fetchall()]

    conn.close()

    alerts = get_alerts()
    critical_alerts = [a for a in alerts if a["severity"] == "critical"]

    return jsonify({
        "total_medicines": total_medicines,
        "low_stock_count": low_stock_count,
        "expiring_soon": expiring_soon,
        "expired_count": expired_count,
        "total_inventory_value": round(float(total_value), 2),
        "weekly_dispensed": weekly_dispensed,
        "monthly_restock": monthly_restock,
        "critical_alerts": len(critical_alerts),
        "total_alerts": len(alerts),
        "categories": categories,
        "top_consumed": top_consumed,
        "monthly_trend": monthly_trend
    })

@app.route("/api/medicines", methods=["GET"])
def get_medicines():
    conn = get_db()
    cur = conn.cursor()
    search   = request.args.get("search", "")
    category = request.args.get("category", "")

    query  = "SELECT * FROM medicines WHERE 1=1"
    params = []
    if search:
        query += " AND name LIKE ?"
        params.append(f"%{search}%")
    if category:
        query += " AND category = ?"
        params.append(category)
    query += " ORDER BY name"

    cur.execute(query, params)
    medicines = []
    today = datetime.today()
    for row in cur.fetchall():
        med = dict(row)
        if med["expiry_date"]:
            expiry = datetime.strptime(med["expiry_date"], "%Y-%m-%d")
            med["days_to_expiry"] = (expiry - today).days
        else:
            med["days_to_expiry"] = None
        med["is_low_stock"] = med["quantity"] < med["min_stock"]
        medicines.append(med)
    conn.close()
    return jsonify(medicines)

@app.route("/api/medicines/<int:med_id>", methods=["GET"])
def get_medicine(med_id):
    conn = get_db()
    cur  = conn.cursor()
    cur.execute("SELECT * FROM medicines WHERE id = ?", (med_id,))
    row  = cur.fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "Medicine not found"}), 404
    return jsonify(dict(row))

@app.route("/api/medicines", methods=["POST"])
def add_medicine():
    data = request.json
    conn = get_db()
    cur  = conn.cursor()
    cur.execute("""
        INSERT INTO medicines (name, category, quantity, min_stock, unit, price_per_unit, supplier, expiry_date)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        data["name"], data["category"], int(data["quantity"]),
        int(data.get("min_stock", 50)), data.get("unit", "units"),
        float(data.get("price_per_unit", 0)),
        data.get("supplier", ""), data.get("expiry_date", "")
    ))
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    generate_alerts()
    return jsonify({"success": True, "id": new_id}), 201

@app.route("/api/medicines/<int:med_id>", methods=["PUT"])
def update_medicine(med_id):
    data = request.json
    conn = get_db()
    cur  = conn.cursor()
    cur.execute("""
        UPDATE medicines SET name=?, category=?, quantity=?, min_stock=?,
        unit=?, price_per_unit=?, supplier=?, expiry_date=?
        WHERE id=?
    """, (
        data["name"], data["category"], int(data["quantity"]),
        int(data.get("min_stock", 50)), data.get("unit", "units"),
        float(data.get("price_per_unit", 0)),
        data.get("supplier", ""), data.get("expiry_date", ""), med_id
    ))
    conn.commit()
    conn.close()
    generate_alerts()
    return jsonify({"success": True})

@app.route("/api/medicines/<int:med_id>", methods=["DELETE"])
def delete_medicine(med_id):
    conn = get_db()
    cur  = conn.cursor()
    cur.execute("DELETE FROM medicines WHERE id = ?", (med_id,))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route("/api/transactions", methods=["POST"])
def add_transaction():
    data     = request.json
    med_id   = int(data["medicine_id"])
    qty      = int(data["quantity"])
    txn_type = data["type"]

    conn = get_db()
    cur  = conn.cursor()

    if txn_type == "dispensed":
        cur.execute("UPDATE medicines SET quantity = MAX(0, quantity - ?) WHERE id = ?", (qty, med_id))
    elif txn_type == "restocked":
        cur.execute("UPDATE medicines SET quantity = quantity + ? WHERE id = ?", (qty, med_id))

    cur.execute("SELECT name FROM medicines WHERE id = ?", (med_id,))
    row      = cur.fetchone()
    med_name = row["name"] if row else "Unknown"

    cur.execute("""
        INSERT INTO transactions (medicine_id, medicine_name, type, quantity, notes)
        VALUES (?, ?, ?, ?, ?)
    """, (med_id, med_name, txn_type, qty, data.get("notes", "")))

    conn.commit()
    conn.close()
    generate_alerts()
    return jsonify({"success": True})

@app.route("/api/transactions", methods=["GET"])
def get_transactions():
    conn  = get_db()
    cur   = conn.cursor()
    med_id = request.args.get("medicine_id")
    limit  = request.args.get("limit", 50)

    if med_id:
        cur.execute("SELECT * FROM transactions WHERE medicine_id = ? ORDER BY date DESC LIMIT ?", (med_id, limit))
    else:
        cur.execute("SELECT * FROM transactions ORDER BY date DESC LIMIT ?", (limit,))

    txns = [dict(row) for row in cur.fetchall()]
    conn.close()
    return jsonify(txns)

@app.route("/api/alerts", methods=["GET"])
def alerts_list():
    generate_alerts()
    return jsonify(get_alerts())

@app.route("/api/alerts/<int:alert_id>/resolve", methods=["POST"])
def resolve(alert_id):
    resolve_alert(alert_id)
    return jsonify({"success": True})

@app.route("/api/predictions", methods=["GET"])
def predictions():
    results = get_all_predictions()
    return jsonify(results)

@app.route("/api/predictions/<int:med_id>", methods=["GET"])
def predict_single(med_id):
    conn = get_db()
    cur  = conn.cursor()
    cur.execute("SELECT name FROM medicines WHERE id = ?", (med_id,))
    row  = cur.fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "Not found"}), 404
    result  = predict_demand(med_id, row["name"])
    history = get_historical_consumption(med_id, 30)
    result["history"] = history
    return jsonify(result)

@app.route("/api/reports/summary", methods=["GET"])
def report_summary():
    conn = get_db()
    cur  = conn.cursor()

    cur.execute("SELECT category, COUNT(*) as count, SUM(quantity) as total_qty FROM medicines GROUP BY category")
    by_category = [dict(row) for row in cur.fetchall()]

    cur.execute("""
        SELECT medicine_name, SUM(quantity) as total
        FROM transactions WHERE type = 'dispensed'
        AND date >= date('now', '-30 days')
        GROUP BY medicine_name ORDER BY total DESC LIMIT 10
    """)
    top_consumed = [dict(row) for row in cur.fetchall()]

    cur.execute("SELECT name, quantity, min_stock, unit FROM medicines WHERE quantity < min_stock ORDER BY quantity ASC")
    low_stock = [dict(row) for row in cur.fetchall()]

    cur.execute("""
        SELECT name, quantity, expiry_date,
               CAST(julianday(expiry_date) - julianday('now') AS INTEGER) as days_left
        FROM medicines
        WHERE expiry_date IS NOT NULL
        AND julianday(expiry_date) - julianday('now') BETWEEN 0 AND 30
        ORDER BY days_left
    """)
    expiring = [dict(row) for row in cur.fetchall()]

    conn.close()
    return jsonify({
        "by_category": by_category,
        "top_consumed": top_consumed,
        "low_stock": low_stock,
        "expiring_soon": expiring
    })

@app.route("/api/categories", methods=["GET"])
def get_categories():
    conn = get_db()
    cur  = conn.cursor()
    cur.execute("SELECT DISTINCT category FROM medicines ORDER BY category")
    cats = [row[0] for row in cur.fetchall()]
    conn.close()
    return jsonify(cats)

if __name__ == "__main__":
    app.run(debug=True, port=5000)