import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
import sqlite3
from datetime import datetime, timedelta
import warnings
warnings.filterwarnings('ignore')

DB_PATH = "database.db"

def get_transactions_df():
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query("""
        SELECT medicine_id, medicine_name, type, quantity, date
        FROM transactions
        WHERE type = 'dispensed'
        ORDER BY date
    """, conn)
    conn.close()
    return df

def prepare_features(df_med):
    df_med = df_med.copy()
    df_med['date'] = pd.to_datetime(df_med['date'])

    daily = df_med.groupby('date')['quantity'].sum().reset_index()
    daily = daily.sort_values('date').reset_index(drop=True)

    if len(daily) < 10:
        return None, None

    daily['day_of_week']  = daily['date'].dt.dayofweek
    daily['day_of_month'] = daily['date'].dt.day
    daily['month']        = daily['date'].dt.month
    daily['day_index']    = (daily['date'] - daily['date'].min()).dt.days
    daily['rolling_7d']   = daily['quantity'].rolling(7,  min_periods=1).mean()
    daily['rolling_14d']  = daily['quantity'].rolling(14, min_periods=1).mean()
    daily['lag_1']        = daily['quantity'].shift(1).fillna(daily['quantity'].mean())
    daily['lag_7']        = daily['quantity'].shift(7).fillna(daily['quantity'].mean())

    features = ['day_of_week','day_of_month','month','day_index',
                'rolling_7d','rolling_14d','lag_1','lag_7']

    X = daily[features].values
    y = daily['quantity'].values
    return X, y

def predict_demand(medicine_id, medicine_name, days_ahead=30):
    df     = get_transactions_df()
    df_med = df[df['medicine_id'] == medicine_id]

    if len(df_med) < 10:
        avg = df_med['quantity'].mean() if len(df_med) > 0 else 5
        return {
            "medicine_id": medicine_id,
            "medicine_name": medicine_name,
            "predicted_daily_avg": round(float(avg), 1),
            "predicted_30d_total": round(float(avg * days_ahead), 0),
            "confidence": "low",
            "method": "average",
            "daily_predictions": [round(float(avg), 1)] * days_ahead
        }

    X, y = prepare_features(df_med)
    if X is None:
        avg = float(df_med['quantity'].mean())
        return {
            "medicine_id": medicine_id,
            "medicine_name": medicine_name,
            "predicted_daily_avg": round(avg, 1),
            "predicted_30d_total": round(avg * days_ahead, 0),
            "confidence": "low",
            "method": "average",
            "daily_predictions": [round(avg, 1)] * days_ahead
        }

    model = RandomForestRegressor(n_estimators=100, random_state=42)
    model.fit(X, y)

    last_date  = pd.to_datetime(df_med['date'].max())
    rolling_7d  = float(np.mean(y[-7:]))
    rolling_14d = float(np.mean(y[-14:]))
    lag_1 = float(y[-1])
    lag_7 = float(y[-7]) if len(y) >= 7 else float(np.mean(y))

    future_preds = []
    for i in range(1, days_ahead + 1):
        future_date = last_date + timedelta(days=i)
        feat = np.array([[
            future_date.dayofweek,
            future_date.day,
            future_date.month,
            len(y) + i,
            rolling_7d,
            rolling_14d,
            lag_1,
            lag_7
        ]])
        pred = float(model.predict(feat)[0])
        pred = max(0, round(pred, 1))
        future_preds.append(pred)

        rolling_7d  = float(np.mean(future_preds[-7:]))
        rolling_14d = float(np.mean(future_preds[-14:])) if len(future_preds) >= 14 else rolling_14d
        lag_7 = lag_1 if i == 7 else lag_7
        lag_1 = pred

    avg_pred   = float(np.mean(future_preds))
    total_pred = float(np.sum(future_preds))
    confidence = "high" if len(df_med) > 60 else "medium" if len(df_med) > 20 else "low"

    return {
        "medicine_id": medicine_id,
        "medicine_name": medicine_name,
        "predicted_daily_avg": round(avg_pred, 1),
        "predicted_30d_total": round(total_pred, 0),
        "confidence": confidence,
        "method": "random_forest",
        "daily_predictions": future_preds
    }

def get_all_predictions():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur  = conn.cursor()
    cur.execute("SELECT id, name, quantity, min_stock FROM medicines")
    medicines = cur.fetchall()
    conn.close()

    results = []
    for med in medicines:
        pred = predict_demand(med["id"], med["name"])
        pred["current_stock"] = med["quantity"]
        pred["min_stock"]     = med["min_stock"]

        if pred["predicted_daily_avg"] > 0:
            days_until_stockout = round(med["quantity"] / pred["predicted_daily_avg"])
        else:
            days_until_stockout = 999

        pred["days_until_stockout"]   = days_until_stockout
        pred["reorder_recommended"]   = days_until_stockout < 14 or med["quantity"] < med["min_stock"]
        results.append(pred)

    return results

def get_historical_consumption(medicine_id, days=30):
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query("""
        SELECT date, SUM(quantity) as qty
        FROM transactions
        WHERE medicine_id = ? AND type = 'dispensed'
        AND date >= date('now', ?)
        GROUP BY date
        ORDER BY date
    """, conn, params=(medicine_id, f'-{days} days'))
    conn.close()
    return df.to_dict(orient='records')