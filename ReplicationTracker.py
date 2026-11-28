"""
Replication load monitor.
 
For each table in a schema, compares today's row load (based on DateAdded)
against the mean / standard deviation of the previous 30 days and flags
anomalies using a z-score.
 
Flag logic (on |z|):
    OK     : within 1 standard deviation
    WATCH  : between 1 and 2 standard deviations
    ALERT  : more than 2 standard deviations (high OR low)
"""
 
import re
from datetime import date, timedelta
 
import pandas as pd
 
# ----------------------------- CONFIG ---------------------------------
SCHEMA = "your_schema"
TABLES = ["table_one", "table_two", "table_three"]
DATE_COLUMN = "DateAdded"
LOOKBACK_DAYS = 30
WATCH_Z = 1.0
ALERT_Z = 2.0
OUTPUT_CSV = None  # e.g. "replication_report.csv" to also save results
# -----------------------------------------------------------------------
 
 
def get_connection():
    """Return a DB-API connection. Replace with your own.
 
    Databricks example:
        from databricks import sql
        return sql.connect(server_hostname="...", http_path="...", access_token="...")
 
    SQL Server example:
        import pyodbc
        return pyodbc.connect("DRIVER={ODBC Driver 18 for SQL Server};SERVER=...;DATABASE=...;...")
    """
    raise NotImplementedError("Fill in get_connection() for your environment.")
 
 
def _safe_identifier(name: str) -> str:
    """Guard against SQL injection / typos in schema, table, and column names."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError(f"Invalid identifier: {name!r}")
    return name
 
 
def get_daily_counts(conn, schema: str, table: str, start: date, end: date) -> pd.Series:
    """Rows loaded per day for [start, end] inclusive, with missing days filled as 0."""
    schema, table, col = map(_safe_identifier, (schema, table, DATE_COLUMN))
    query = f"""
        SELECT CAST({col} AS DATE) AS load_date, COUNT(*) AS row_count
        FROM {schema}.{table}
        WHERE {col} >= '{start.isoformat()}'
          AND {col} <  '{(end + timedelta(days=1)).isoformat()}'
        GROUP BY CAST({col} AS DATE)
    """
    df = pd.read_sql(query, conn)
    df["load_date"] = pd.to_datetime(df["load_date"]).dt.date
    counts = df.set_index("load_date")["row_count"]
 
    # Days with no loads won't appear in GROUP BY, so fill them with 0.
    full_range = pd.date_range(start, end).date
    return counts.reindex(full_range, fill_value=0).astype(float)
 
 
def evaluate_table(conn, schema: str, table: str, today: date) -> dict:
    window_start = today - timedelta(days=LOOKBACK_DAYS)
    window_end = today - timedelta(days=1)  # baseline excludes today
 
    counts = get_daily_counts(conn, schema, table, window_start, today)
    baseline = counts.loc[window_start:window_end]
    today_load = counts.loc[today]
 
    mean = baseline.mean()
    std = baseline.std(ddof=1)  # sample standard deviation
 
    if std == 0 or pd.isna(std):
        # Flat history: any deviation is infinitely "unusual"
        z = 0.0 if today_load == mean else float("inf") * (1 if today_load > mean else -1)
    else:
        z = (today_load - mean) / std
 
    abs_z = abs(z)
    if abs_z > ALERT_Z:
        status = "ALERT"
    elif abs_z > WATCH_Z:
        status = "WATCH"
    else:
        status = "OK"
 
    return {
        "schema": schema,
        "table": table,
        "run_date": today,
        "todays_load": int(today_load),
        "mean_30d": round(mean, 2),
        "std_30d": round(std, 2) if pd.notna(std) else None,
        "z_score": round(z, 2) if z not in (float("inf"), float("-inf")) else z,
        "direction": "high" if z > 0 else "low" if z < 0 else "flat",
        "status": status,
        "alert": abs_z > ALERT_Z,
    }
 
 
def main():
    today = date.today()
    results = []
 
    conn = get_connection()
    try:
        for table in TABLES:
            try:
                results.append(evaluate_table(conn, SCHEMA, table, today))
            except Exception as exc:  # keep going if one table fails
                results.append({
                    "schema": SCHEMA, "table": table, "run_date": today,
                    "status": f"ERROR: {exc}", "alert": True,
                })
    finally:
        conn.close()
 
    report = pd.DataFrame(results)
    print(report.to_string(index=False))
 
    if OUTPUT_CSV:
        report.to_csv(OUTPUT_CSV, index=False)
 
    alerts = report[report["alert"]]
    if not alerts.empty:
        print(f"\n{len(alerts)} table(s) flagged: {', '.join(alerts['table'])}")
 
 
if __name__ == "__main__":
    main()
 
