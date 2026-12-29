
import csv
import io
import json
import logging
import math
import os
import sqlite3
import time
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import boto3
import pymysql
from flask import Flask, Response, request, jsonify, g, send_from_directory

application = Flask(__name__)

# The folder that holds this file and the web pages
FOLDER = os.path.dirname(os.path.abspath(__file__))

# Save one line for each request in the file app.log (next to this file)
LOG_FILE = os.path.join(FOLDER, "app.log")

logger = logging.getLogger("savings")
logger.setLevel(logging.INFO)
logger.addHandler(logging.FileHandler(LOG_FILE, encoding="utf-8"))


# Write logs using Nepal Standard Time (24-hour format)
def write_log(**details):
    now = datetime.now(ZoneInfo("Asia/Kathmandu")).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    logger.info(json.dumps({"time": now, **details}))


# Settings come from environment variables, so no password is in the code
DB_HOST = os.environ.get("DB_HOST")   # set on AWS; empty on your laptop
S3_BUCKET = os.environ.get("S3_BUCKET")


def run_sql(sql, values=()):
    # Uses MySQL (RDS) on AWS, or a small SQLite file on your laptop
    if DB_HOST:
        ca = os.environ.get("DB_SSL_CA")
        connection = pymysql.connect(
            host=DB_HOST,
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASS"],
            database=os.environ["DB_NAME"],
            cursorclass=pymysql.cursors.DictCursor,
            ssl={"ca": ca} if ca else None,   # encrypts the connection
            connect_timeout=10,
        )
        sql = sql.replace("?", "%s")
    else:
        connection = sqlite3.connect(os.path.join(FOLDER, "local.db"))
        connection.row_factory = sqlite3.Row

    try:
        cursor = connection.cursor()
        cursor.execute(sql, values)
        rows = [dict(row) for row in cursor.fetchall()]
        connection.commit()
        return rows, cursor.rowcount
    finally:
        connection.close()


def create_tables():
    run_sql("""CREATE TABLE IF NOT EXISTS entries (
        id VARCHAR(32) PRIMARY KEY,
        type VARCHAR(10) NOT NULL,
        title VARCHAR(100) NOT NULL,
        amount DECIMAL(12,2) NOT NULL,
        date VARCHAR(10) NOT NULL,
        category VARCHAR(30) NOT NULL)""")

    run_sql("""CREATE TABLE IF NOT EXISTS settings (
        name VARCHAR(20) PRIMARY KEY,
        amount DECIMAL(12,2) NOT NULL)""")


def all_entries():
    rows, _ = run_sql("SELECT * FROM entries ORDER BY date DESC")
    for row in rows:
        row["amount"] = float(row["amount"])
    return rows


def get_goal():
    rows, _ = run_sql(
        "SELECT amount FROM settings WHERE name = ?", ("goal",)
    )
    return float(rows[0]["amount"]) if rows else None


create_tables()


@application.before_request
def start_timer():
    g.start = time.perf_counter()


@application.after_request
def log_request(response):
    # Skip the dashboard's own requests
    if request.path != "/logs" and request.method != "OPTIONS":
        ms = round((time.perf_counter() - g.start) * 1000, 2)
        write_log(
            method=request.method,
            path=request.path,
            status=response.status_code,
            ms=ms
        )
    return response


@application.route("/")
def home():
    # Shows the website
    return send_from_directory(FOLDER, "index.html")


@application.route("/dashboard")
def dashboard():
    # Shows the log dashboard page
    return send_from_directory(FOLDER, "logs.html")


@application.route("/status")
def status():
    return jsonify(status="Expense service is running")


def is_money(value):
    # True only for a normal number above zero
    return (
        type(value) in (int, float)
        and math.isfinite(value)
        and 0 < value <= 10_000_000
    )


def to_date(text):
    # Turns "2026-12-27" into a date, or None if it is not a real date
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def error(text):
    write_log(warning=text)
    return jsonify(error=text), 400


def read_entry():
    # Reads and checks one entry sent by the web page
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return None

    title = data.get("title")

    if not (
        data.get("type") in ("expense", "saving")
        and isinstance(title, str)
        and 0 < len(title.strip()) <= 100
        and is_money(data.get("amount"))
        and isinstance(data.get("category"), str)
        and 0 < len(data["category"]) <= 30
        and to_date(data.get("date"))
    ):
        return None

    return (
        data["type"],
        title.strip(),
        data["amount"],
        to_date(data["date"]).isoformat(),
        data["category"]
    )


BAD_ENTRY = "Enter a type, description, amount above 0, date and category"


# CREATE
@application.route("/entries", methods=["POST"])
def add_entry():
    entry = read_entry()

    if entry is None:
        return error(BAD_ENTRY)

    entry_id = uuid.uuid4().hex

    run_sql(
        "INSERT INTO entries (id, type, title, amount, date, category) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (entry_id, *entry)
    )

    return jsonify(id=entry_id), 201


# UPDATE
@application.route("/entries/<entry_id>", methods=["PUT"])
def edit_entry(entry_id):
    entry = read_entry()

    if entry is None:
        return error(BAD_ENTRY)

    found, _ = run_sql(
        "SELECT id FROM entries WHERE id = ?", (entry_id,)
    )

    if not found:
        return jsonify(error="Entry not found"), 404

    run_sql(
        "UPDATE entries SET type = ?, title = ?, amount = ?, "
        "date = ?, category = ? WHERE id = ?",
        (*entry, entry_id)
    )

    return jsonify(id=entry_id)


# DELETE one entry
@application.route("/entries/<entry_id>", methods=["DELETE"])
def delete_entry(entry_id):
    _, count = run_sql(
        "DELETE FROM entries WHERE id = ?", (entry_id,)
    )

    if count == 0:
        return jsonify(error="Entry not found"), 404

    return jsonify(deleted=entry_id)


# DELETE everything
@application.route("/entries", methods=["DELETE"])
def clear_entries():
    run_sql("DELETE FROM entries")
    run_sql("DELETE FROM settings")
    return jsonify(cleared=True)


@application.route("/goal", methods=["PUT"])
def set_goal():
    data = request.get_json(silent=True)
    goal = data.get("goal") if isinstance(data, dict) else None

    if not is_money(goal):
        return error("Savings goal must be a number above 0")

    run_sql(
        "REPLACE INTO settings (name, amount) VALUES (?, ?)",
        ("goal", goal)
    )

    return jsonify(goal=goal)


def write_entries(writer, entries):
    writer.writerow(["date", "type", "description", "category", "amount"])

    for item in entries:
        row = [
            item["date"],
            item["type"],
            item["title"],
            item["category"],
            item["amount"]
        ]

        # A leading apostrophe stops Excel running a cell as a formula
        writer.writerow([
            "'" + v if isinstance(v, str)
            and v.startswith(("=", "+", "-", "@"))
            else v
            for v in row
        ])


# Saves a copy of all entries as a CSV file in S3
@application.route("/backup", methods=["POST"])
def backup():
    if not S3_BUCKET:
        return error("Backup works only on AWS, where S3_BUCKET is set")

    text = io.StringIO()
    writer = csv.writer(text)

    write_entries(writer, all_entries())

    key = f"exports/entries-{datetime.now():%Y%m%d-%H%M%S}.csv"

    boto3.client("s3").put_object(
        Bucket=S3_BUCKET,
        Key=key,
        Body=text.getvalue().encode("utf-8-sig"),
        ContentType="text/csv"
    )

    return jsonify(saved=key)


def period_dates(period, chosen):
    # First and last day of the week (Sunday to Saturday) or month
    if period == "week":
        start = chosen - timedelta(days=(chosen.weekday() + 1) % 7)
        return start, start + timedelta(days=6)

    start = chosen.replace(day=1)
    next_month = (start + timedelta(days=32)).replace(day=1)
    return start, next_month - timedelta(days=1)


# Downloads the chosen week or month as a CSV report
@application.route("/report")
def report():
    period = request.args.get("period")
    chosen = to_date(request.args.get("date"))

    if period not in ("week", "month"):
        return error("Choose week or month")

    if chosen is None:
        return error("Choose a valid date")

    start, end = period_dates(period, chosen)
    shown = [
        item for item in all_entries()
        if start <= to_date(item["date"]) <= end
    ]

    if not DB_HOST:
        return error("Report download works only on AWS, where Lambda is set up")

    # The Lambda function builds the CSV file
    response = boto3.client("lambda").invoke(
        FunctionName="savings-journal-report",
        Payload=json.dumps({
            "start": start.isoformat(),
            "end": end.isoformat(),
            "entries": shown
        })
    )

    if "FunctionError" in response:
        return error("The report function failed")

    text = json.load(response["Payload"])["csv"]
    name = f"savings-report-{start}-to-{end}.csv"

    return Response(
        text.encode("utf-8-sig"),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={name}"}
    )


# READ
@application.route("/summary")
def summary():
    # 1. Read the inputs
    period = request.args.get("period")          # "week" or "month"
    chosen = to_date(request.args.get("date"))   # any day inside that week or month

    # 2. Check the inputs
    if period not in ("week", "month"):
        return error("Choose week or month")

    if chosen is None:
        return error("Choose a valid date")

    entries = all_entries()
    goal = get_goal()

    # 3. Find the first and last day of the chosen period
    start, end = period_dates(period, chosen)

    # 4. Keep the entries from that period and add them up
    shown = [
        item for item in entries
        if start <= to_date(item["date"]) <= end
    ]

    total_expenses = sum(
        i["amount"] for i in shown if i["type"] == "expense"
    )

    total_savings = sum(
        i["amount"] for i in shown if i["type"] == "saving"
    )

    by_category = {}

    for item in shown:
        if item["type"] == "expense":
            name = item["category"]
            by_category[name] = (
                by_category.get(name, 0) + item["amount"]
            )

    # The goal counts all savings, not only this week or month
    all_savings = sum(
        i["amount"] for i in entries if i["type"] == "saving"
    )

    # 5. Send back the outputs
    return jsonify(
        start=start.isoformat(),
        end=end.isoformat(),
        entries=shown,
        total_expenses=round(total_expenses, 2),
        total_savings=round(total_savings, 2),
        by_category=by_category,
        all_savings=round(all_savings, 2),
        goal=goal,
        goal_percent=round(all_savings / goal * 100, 1) if goal else 0,
    )


@application.route("/logs")
def logs():
    # Sends the log summary to the dashboard
    entries = []

    with open(LOG_FILE, encoding="utf-8", errors="replace") as file:
        for line in file:
            # Ignore any older lines that are not in the new format
            if line.startswith("{"):
                entries.append(json.loads(line))

    requests_made = [e for e in entries if "status" in e]
    successful = [e for e in requests_made if e["status"] < 400]

    return jsonify(
        total_requests=len(requests_made),
        successful=len(successful),
        failed=len(requests_made) - len(successful),
        warnings=sum("warning" in e for e in entries),
        latest=[json.dumps(e) for e in entries[::-1]],  # all, newest first
    )


if __name__ == "__main__":
    application.run(debug=True)
