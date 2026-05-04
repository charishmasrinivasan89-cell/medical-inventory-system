import sqlite3
from datetime import datetime, timedelta
import random

DB_PATH = "database.db"

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS medicines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            min_stock INTEGER NOT NULL DEFAULT 50,
            unit TEXT DEFAULT 'units',
            price_per_unit REAL DEFAULT 0.0,
            supplier TEXT,
            expiry_date TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            medicine_id INTEGER NOT NULL,
            medicine_name TEXT NOT NULL,
            type TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            date TEXT DEFAULT CURRENT_TIMESTAMP,
            notes TEXT,
            FOREIGN KEY(medicine_id) REFERENCES medicines(id)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            medicine_id INTEGER,
            medicine_name TEXT,
            alert_type TEXT NOT NULL,
            message TEXT NOT NULL,
            severity TEXT DEFAULT 'warning',
            resolved INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()

    cur.execute("SELECT COUNT(*) FROM medicines")
    count = cur.fetchone()[0]
    if count == 0:
        seed_data(cur, conn)

    conn.close()

def seed_data(cur, conn):
    today = datetime.today()

    medicines = [
        ("Paracetamol 500mg",    "Analgesic",       850, 100, "strips",   2.50,  "MediSupply Co", (today + timedelta(days=180)).strftime("%Y-%m-%d")),
        ("Amoxicillin 250mg",    "Antibiotic",       40,  60, "capsules", 8.00,  "PharmaCare",    (today + timedelta(days=12)).strftime("%Y-%m-%d")),
        ("Ibuprofen 400mg",      "Anti-inflam.",    320,  80, "tablets",  3.50,  "MediSupply Co", (today + timedelta(days=240)).strftime("%Y-%m-%d")),
        ("Metformin 500mg",      "Antidiabetic",     25,  70, "tablets",  5.00,  "DiabeCare Ltd", (today + timedelta(days=365)).strftime("%Y-%m-%d")),
        ("Atorvastatin 10mg",    "Cholesterol",     200,  50, "tablets", 12.00,  "HeartMed",      (today + timedelta(days=300)).strftime("%Y-%m-%d")),
        ("Omeprazole 20mg",      "Antacid",          15,  60, "capsules", 6.50,  "GastroCare",    (today + timedelta(days=8)).strftime("%Y-%m-%d")),
        ("Cetirizine 10mg",      "Antihistamine",   500,  40, "tablets",  1.50,  "AllergyMed",    (today + timedelta(days=400)).strftime("%Y-%m-%d")),
        ("Azithromycin 500mg",   "Antibiotic",       90,  50, "tablets", 15.00,  "PharmaCare",    (today + timedelta(days=120)).strftime("%Y-%m-%d")),
        ("Insulin Glargine",     "Antidiabetic",     35,  40, "vials",  180.00,  "DiabeCare Ltd", (today + timedelta(days=60)).strftime("%Y-%m-%d")),
        ("Salbutamol Inhaler",   "Bronchodilator",    8,  30, "inhalers",45.00,  "RespiCare",     (today + timedelta(days=500)).strftime("%Y-%m-%d")),
    ]

    for m in medicines:
        cur.execute("""
            INSERT INTO medicines (name, category, quantity, min_stock, unit, price_per_unit, supplier, expiry_date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, m)

    conn.commit()

    cur.execute("SELECT id, name FROM medicines")
    meds = cur.fetchall()

    base_date = today - timedelta(days=90)
    for med in meds:
        for i in range(90):
            day = base_date + timedelta(days=i)
            usage = max(0, int(random.gauss(10, 4)))
            if usage > 0:
                cur.execute("""
                    INSERT INTO transactions (medicine_id, medicine_name, type, quantity, date)
                    VALUES (?, ?, 'dispensed', ?, ?)
                """, (med["id"], med["name"], usage, day.strftime("%Y-%m-%d")))

        for week in range(0, 90, 18):
            restock_day = base_date + timedelta(days=week)
            restock_qty = random.randint(50, 200)
            cur.execute("""
                INSERT INTO transactions (medicine_id, medicine_name, type, quantity, date)
                VALUES (?, ?, 'restocked', ?, ?)
            """, (med["id"], med["name"], restock_qty, restock_day.strftime("%Y-%m-%d")))

    conn.commit()