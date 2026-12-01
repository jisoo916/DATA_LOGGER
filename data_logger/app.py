"""
app.py
Aplikasi utama: REST API + Dashboard Web untuk Data Pipeline & Data Integrity
System pada Data Logger PLTB Skala Mikro - PT Lentera Bumi Nusantara (Ciheras).

Alur data:
  Sensor/Simulator/CSV/Upload --> Validasi --> Deteksi Anomali
    --> Simpan ke DB --> Hitung Integrity Hash per batch
  Dashboard --> GET /api/readings, /api/stats, dst --> tampilkan data bersih

Autentikasi:
  - Dashboard web (manusia)  -> session login lewat halaman /login custom
  - API (dipakai script)     -> HTTP Basic Auth (simulator.py, file_importer.py, dst)

Cara jalanin:
    pip install -r requirements.txt
    python app.py
Lalu buka http://localhost:5000  (dashboard web, akan diarahkan ke /login dulu)
"""

from flask import (
    Flask, request, jsonify, Response, render_template,
    session, redirect, url_for
)
from datetime import datetime
from functools import wraps
import uuid
import csv
import io
import os

import models
import validator
import integrity
import anomaly

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "ganti-secret-key-ini-sebelum-dipakai-beneran")
models.init_db()

# --- Kredensial -- GANTI sebelum dipakai beneran di LBN! ---
# Bisa di-override lewat environment variable saat menjalankan server:
#   set DASHBOARD_USERNAME=namalo   (Windows CMD)
#   set DASHBOARD_PASSWORD=passwordlo
APP_USERNAME = os.environ.get("DASHBOARD_USERNAME", "admin")
APP_PASSWORD = os.environ.get("DASHBOARD_PASSWORD", "lbn-ciheras-2026")


def check_auth(username, password):
    return username == APP_USERNAME and password == APP_PASSWORD


def basic_auth_challenge():
    return Response(
        "Akses ditolak. Sertakan username & password yang benar (Basic Auth).\n",
        401,
        {"WWW-Authenticate": 'Basic realm="Data Logger Pipeline LBN"'}
    )


@app.before_request
def require_login():
    """
    - Endpoint /api/* -> boleh diakses kalau SUDAH login lewat session (dashboard
      browser yang login lewat form) ATAU pakai HTTP Basic Auth (script seperti
      simulator.py, file_importer.py, serial_importer.py).
    - File static (chart.umd.js, dst) dan halaman /login -> bebas akses.
    - Selain itu (dashboard web) -> wajib sudah login lewat session.
    """
    if request.path.startswith("/api"):
        if session.get("logged_in"):
            return
        auth = request.authorization
        if not auth or not check_auth(auth.username, auth.password):
            return basic_auth_challenge()
        return

    if request.path.startswith("/static") or request.path == "/login":
        return

    if not session.get("logged_in"):
        return redirect(url_for("login_page"))


# ============================== AUTH PAGES ==============================

@app.route("/login", methods=["GET", "POST"])
def login_page():
    error = None
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        if check_auth(username, password):
            session["logged_in"] = True
            session["username"] = username
            return redirect(url_for("dashboard"))
        error = "Username atau password salah."
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login_page"))


# ============================== DASHBOARD ==============================

@app.route("/")
def dashboard():
    return render_template("dashboard.html", username=session.get("username", ""))


@app.route("/api")
def api_info():
    return jsonify({
        "message": "Data Logger Pipeline & Integrity System - LBN Ciheras",
        "endpoints": [
            "POST /api/ingest",
            "POST /api/upload",
            "GET /api/readings",
            "GET /api/readings/valid",
            "GET /api/readings/invalid",
            "GET /api/anomalies",
            "GET /api/stats",
            "GET /api/stats/daily",
            "GET /api/export/csv",
            "GET /api/batches",
            "GET /api/batch/<batch_id>/verify",
        ]
    })


# ============================== CORE PIPELINE ==============================

def process_ingest_batch(data):
    """
    Logic inti pipeline: validasi -> deteksi anomali -> simpan -> hitung hash.
    Dipakai bersama oleh /api/ingest (JSON) dan /api/upload (file CSV dari web),
    supaya kedua jalur masuk data itu diproses dengan cara yang PERSIS SAMA.
    """
    batch_id = str(uuid.uuid4())
    results = []
    stored_readings = []

    for item in data:
        try:
            sensor_id = item["sensor_id"]
            timestamp_str = item["timestamp"]
            voltage = float(item["voltage"])
            current = float(item["current"])
            power = float(item.get("power", voltage * current))
        except (KeyError, ValueError, TypeError) as e:
            results.append({"error": f"Format data tidak valid: {e}", "raw": item})
            continue

        current_timestamp = datetime.fromisoformat(timestamp_str)

        recent = models.get_recent_readings_for_anomaly_check(sensor_id, n=10)
        last_reading_any = models.get_last_reading(sensor_id)
        last_timestamp = None
        if last_reading_any:
            last_timestamp = datetime.fromisoformat(last_reading_any["timestamp"])

        is_duplicate = validator.check_duplicate(recent, sensor_id, timestamp_str)

        is_valid, notes = validator.validate_reading(
            voltage, current, power,
            last_reading_timestamp=last_timestamp,
            current_timestamp=current_timestamp
        )
        if is_duplicate:
            is_valid = False
            notes = (notes + "; " if notes != "OK" else "") + "Duplikat data (sensor_id + timestamp sama)"

        is_anomaly = False
        anomaly_reason = "Tidak dicek (data invalid)"
        if is_valid:
            is_anomaly, anomaly_reason = anomaly.detect_anomaly(power, recent)

        reading_id = models.insert_reading(
            sensor_id, timestamp_str, voltage, current, power,
            is_valid=1 if is_valid else 0,
            validation_notes=notes,
            is_anomaly=1 if is_anomaly else 0,
            anomaly_notes=anomaly_reason,
            batch_id=batch_id
        )

        reading_record = {
            "id": reading_id,
            "sensor_id": sensor_id,
            "timestamp": timestamp_str,
            "voltage": voltage,
            "current": current,
            "power": power,
            "is_valid": is_valid,
            "validation_notes": notes,
            "is_anomaly": is_anomaly,
            "anomaly_reason": anomaly_reason
        }
        stored_readings.append(reading_record)
        results.append(reading_record)

    if stored_readings:
        batch_hash = integrity.compute_batch_hash(stored_readings)
        models.save_batch_integrity(batch_id, len(stored_readings), batch_hash)

    return {
        "batch_id": batch_id,
        "processed": len(results),
        "results": results
    }


@app.route("/api/ingest", methods=["POST"])
def ingest():
    """
    Terima data sensor (satu atau banyak sekaligus dalam bentuk list JSON) lalu
    diproses lewat pipeline (validasi, anomali, simpan, hash integritas).

    Contoh body JSON:
    [
      {"sensor_id": "TURBIN-01", "timestamp": "2026-08-11T08:00:00", "voltage": 220.5, "current": 3.2}
    ]
    """
    data = request.get_json()

    if not data:
        return jsonify({"error": "Body JSON kosong atau tidak valid"}), 400

    if isinstance(data, dict):
        data = [data]

    result = process_ingest_batch(data)
    return jsonify(result), 201


@app.route("/api/upload", methods=["POST"])
def upload_csv():
    """
    Upload file CSV lewat web (form-data, field name 'file'). Diproses lewat
    pipeline yang SAMA PERSIS dengan /api/ingest. Hanya mendukung CSV --
    untuk file .parquet, gunakan file_importer.py di terminal.
    """
    if "file" not in request.files:
        return jsonify({"error": "Tidak ada file yang diunggah"}), 400

    file = request.files["file"]
    if file.filename == "":
        return jsonify({"error": "Nama file kosong"}), 400

    if not file.filename.lower().endswith(".csv"):
        return jsonify({
            "error": "Hanya file .csv yang didukung lewat upload web. "
                     "Untuk file .parquet, gunakan file_importer.py di terminal."
        }), 400

    try:
        stream = io.StringIO(file.stream.read().decode("utf-8"))
    except UnicodeDecodeError:
        return jsonify({"error": "File tidak bisa dibaca sebagai teks UTF-8"}), 400

    reader = csv.DictReader(stream)
    readings = []
    skipped = 0

    for row in reader:
        try:
            reading = {
                "sensor_id": row["sensor_id"].strip(),
                "timestamp": row["timestamp"].strip(),
                "voltage": float(row["voltage"]),
                "current": float(row["current"]),
            }
            if row.get("power", "").strip():
                reading["power"] = float(row["power"])
            readings.append(reading)
        except (KeyError, ValueError, AttributeError):
            skipped += 1

    if not readings:
        return jsonify({"error": "Tidak ada baris valid yang bisa dibaca dari file ini. "
                                  "Pastikan ada kolom sensor_id, timestamp, voltage, current."}), 400

    result = process_ingest_batch(readings)
    result["skipped_rows"] = skipped
    return jsonify(result), 201


# ============================== QUERY DATA ==============================

@app.route("/api/readings", methods=["GET"])
def get_all_readings():
    limit = int(request.args.get("limit", 100))
    sensor_id = request.args.get("sensor_id")
    return jsonify(models.get_readings(limit=limit, sensor_id=sensor_id))


@app.route("/api/readings/valid", methods=["GET"])
def get_valid_readings():
    limit = int(request.args.get("limit", 100))
    sensor_id = request.args.get("sensor_id")
    return jsonify(models.get_readings(limit=limit, only_valid=True, sensor_id=sensor_id))


@app.route("/api/readings/invalid", methods=["GET"])
def get_invalid_readings():
    limit = int(request.args.get("limit", 100))
    sensor_id = request.args.get("sensor_id")
    return jsonify(models.get_readings(limit=limit, only_valid=False, sensor_id=sensor_id))


@app.route("/api/anomalies", methods=["GET"])
def get_anomalies():
    all_readings = models.get_readings(limit=500)
    anomalies = [r for r in all_readings if r["is_anomaly"] == 1]
    return jsonify(anomalies)


@app.route("/api/stats", methods=["GET"])
def stats():
    return jsonify(models.get_stats())


@app.route("/api/stats/daily", methods=["GET"])
def daily_stats():
    sensor_id = request.args.get("sensor_id")
    return jsonify(models.get_daily_stats(sensor_id=sensor_id))


@app.route("/api/export/csv", methods=["GET"])
def export_csv():
    sensor_id = request.args.get("sensor_id")
    readings = models.get_all_valid_readings_for_export(sensor_id=sensor_id)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "sensor_id", "timestamp", "voltage", "current",
                      "power", "is_anomaly", "batch_id"])

    for r in readings:
        writer.writerow([r["id"], r["sensor_id"], r["timestamp"], r["voltage"],
                          r["current"], r["power"], r["is_anomaly"], r["batch_id"]])

    filename = f"data_logger_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


# ============================== INTEGRITY VERIFICATION ==============================

def _reading_to_hash_dict(row):
    """
    Rekonstruksi ulang bentuk dict PERSIS SAMA seperti saat hash pertama kali
    dihitung di process_ingest_batch() -- termasuk konversi is_valid/is_anomaly
    dari integer (tersimpan di DB) balik ke boolean (bentuk aslinya saat hash
    dihitung), dan pemetaan nama kolom anomaly_notes -> anomaly_reason.
    """
    return {
        "id": row["id"],
        "sensor_id": row["sensor_id"],
        "timestamp": row["timestamp"],
        "voltage": row["voltage"],
        "current": row["current"],
        "power": row["power"],
        "is_valid": bool(row["is_valid"]),
        "validation_notes": row["validation_notes"],
        "is_anomaly": bool(row["is_anomaly"]),
        "anomaly_reason": row["anomaly_notes"],
    }


@app.route("/api/batches", methods=["GET"])
def list_batches():
    """Daftar batch terbaru -- dipakai dropdown di fitur verifikasi integritas."""
    limit = int(request.args.get("limit", 20))
    return jsonify(models.list_batches(limit=limit))


@app.route("/api/batch/<batch_id>/verify", methods=["GET"])
def verify_batch_endpoint(batch_id):
    """
    Verifikasi integritas satu batch data: hitung ulang hash dari data yang
    SAAT INI ada di database, lalu bandingkan dengan hash yang tersimpan saat
    data itu pertama kali masuk. Kalau beda, artinya data sudah berubah sejak
    tersimpan (indikasi corruption atau modifikasi tidak sah).
    """
    stored = models.get_batch_integrity(batch_id)
    if not stored:
        return jsonify({"error": "batch_id tidak ditemukan"}), 404

    rows = models.get_readings_by_batch(batch_id)
    reconstructed = [_reading_to_hash_dict(r) for r in rows]
    is_match, current_hash = integrity.verify_batch(reconstructed, stored["batch_hash"])

    return jsonify({
        "batch_id": batch_id,
        "record_count": stored["record_count"],
        "stored_hash": stored["batch_hash"],
        "current_hash": current_hash,
        "integrity_verified": is_match,
        "created_at": stored["created_at"],
    })


if __name__ == "__main__":
    app.run(debug=True, port=5000)