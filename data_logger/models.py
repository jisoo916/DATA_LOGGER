"""
models.py
Modul untuk setup database SQLite dan operasi dasar (CRUD) untuk data sensor logger.
Menyimpan data dari sensor kelistrikan (voltage, current, power) hasil monitoring
turbin angin skala mikro di PLTB LBN.
"""

import sqlite3
from datetime import datetime

DB_PATH = "data_logger.db"


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Buat tabel jika belum ada. Dipanggil sekali saat aplikasi start."""
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS sensor_readings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sensor_id TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            voltage REAL NOT NULL,
            current REAL NOT NULL,
            power REAL,
            is_valid INTEGER DEFAULT 1,
            validation_notes TEXT,
            is_anomaly INTEGER DEFAULT 0,
            anomaly_notes TEXT,
            batch_id TEXT,
            created_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS batch_integrity (
            batch_id TEXT PRIMARY KEY,
            record_count INTEGER,
            batch_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    conn.commit()
    conn.close()


def insert_reading(sensor_id, timestamp, voltage, current, power,
                    is_valid, validation_notes, is_anomaly, anomaly_notes, batch_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO sensor_readings
        (sensor_id, timestamp, voltage, current, power, is_valid,
         validation_notes, is_anomaly, anomaly_notes, batch_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (sensor_id, timestamp, voltage, current, power, is_valid,
          validation_notes, is_anomaly, anomaly_notes, batch_id, datetime.utcnow().isoformat()))
    conn.commit()
    reading_id = cur.lastrowid
    conn.close()
    return reading_id


def get_readings(limit=100, only_valid=None, sensor_id=None):
    conn = get_connection()
    cur = conn.cursor()

    query = "SELECT * FROM sensor_readings WHERE 1=1"
    params = []

    if only_valid is not None:
        query += " AND is_valid = ?"
        params.append(1 if only_valid else 0)

    if sensor_id:
        query += " AND sensor_id = ?"
        params.append(sensor_id)

    query += " ORDER BY timestamp DESC LIMIT ?"
    params.append(limit)

    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def get_last_reading(sensor_id):
    """
    Ambil SATU reading paling terakhir yang di-PROSES untuk sensor ini,
    TANPA memandang status valid/invalid. Dipakai khusus untuk gap detection --
    gap dihitung dari kapan data TERAKHIR MASUK (apapun statusnya), bukan dari
    kapan data VALID terakhir. Kalau pakai data valid terakhir, satu gap besar
    akan menyebabkan SEMUA data setelahnya ikut invalid terus-menerus (cascading),
    karena baseline pembanding tidak pernah ter-update.
    """
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT * FROM sensor_readings
        WHERE sensor_id = ?
        ORDER BY id DESC LIMIT 1
    """, (sensor_id,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None

def get_recent_readings_for_anomaly_check(sensor_id, n=10):
    """Ambil n data terakhir dari sensor tertentu, dipakai buat moving average."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT * FROM sensor_readings
        WHERE sensor_id = ? AND is_valid = 1
        ORDER BY timestamp DESC LIMIT ?
    """, (sensor_id, n))
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def save_batch_integrity(batch_id, record_count, batch_hash):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        INSERT OR REPLACE INTO batch_integrity (batch_id, record_count, batch_hash, created_at)
        VALUES (?, ?, ?, ?)
    """, (batch_id, record_count, batch_hash, datetime.utcnow().isoformat()))
    conn.commit()
    conn.close()


def get_daily_stats(sensor_id=None):
    """
    Agregasi statistik harian (per tanggal, per sensor) dari data yang VALID saja:
    rata-rata, minimum, maksimum power, dan jumlah data yang masuk hari itu.
    Berguna buat laporan/analisis tren produksi listrik turbin per hari.
    """
    conn = get_connection()
    cur = conn.cursor()

    query = """
        SELECT
            sensor_id,
            DATE(timestamp) as date,
            COUNT(*) as reading_count,
            ROUND(AVG(power), 2) as avg_power,
            ROUND(MIN(power), 2) as min_power,
            ROUND(MAX(power), 2) as max_power,
            SUM(is_anomaly) as anomaly_count
        FROM sensor_readings
        WHERE is_valid = 1
    """
    params = []

    if sensor_id:
        query += " AND sensor_id = ?"
        params.append(sensor_id)

    query += " GROUP BY sensor_id, DATE(timestamp) ORDER BY date DESC, sensor_id"

    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def get_all_valid_readings_for_export(sensor_id=None):
    """Ambil SEMUA data valid (tanpa limit) -- dipakai khusus untuk export CSV."""
    conn = get_connection()
    cur = conn.cursor()

    query = "SELECT * FROM sensor_readings WHERE is_valid = 1"
    params = []

    if sensor_id:
        query += " AND sensor_id = ?"
        params.append(sensor_id)

    query += " ORDER BY timestamp ASC"

    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def list_batches(limit=20):
    """Daftar batch terbaru -- dipakai buat dropdown pilihan verifikasi integritas di dashboard."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT batch_id, record_count, batch_hash, created_at
        FROM batch_integrity
        ORDER BY created_at DESC
        LIMIT ?
    """, (limit,))
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def get_batch_integrity(batch_id):
    """Ambil hash yang tersimpan untuk satu batch_id tertentu."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM batch_integrity WHERE batch_id = ?", (batch_id,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def get_readings_by_batch(batch_id):
    """Ambil semua reading milik satu batch, urut sesuai urutan dimasukkan (id ASC)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM sensor_readings WHERE batch_id = ? ORDER BY id ASC", (batch_id,))
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def get_stats():
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("SELECT COUNT(*) as total FROM sensor_readings")
    total = cur.fetchone()["total"]

    cur.execute("SELECT COUNT(*) as c FROM sensor_readings WHERE is_valid = 1")
    valid = cur.fetchone()["c"]

    cur.execute("SELECT COUNT(*) as c FROM sensor_readings WHERE is_valid = 0")
    invalid = cur.fetchone()["c"]

    cur.execute("SELECT COUNT(*) as c FROM sensor_readings WHERE is_anomaly = 1")
    anomaly = cur.fetchone()["c"]

    cur.execute("SELECT COUNT(DISTINCT sensor_id) as c FROM sensor_readings")
    sensors = cur.fetchone()["c"]

    conn.close()
    return {
        "total_readings": total,
        "valid_readings": valid,
        "invalid_readings": invalid,
        "anomalies_detected": anomaly,
        "active_sensors": sensors
    }
