"""
file_importer.py (dulu csv_importer.py, sekarang mendukung CSV & Parquet)

Modul untuk mengimpor data dari file CSV ATAU Parquet -- mensimulasikan skenario
paling umum di lapangan: data logger fisik menyimpan data ke SD card, lalu
diambil manual secara berkala (persis seperti cara LBN mengelola data angin
mereka, lihat repo wra-lbn: "Data is retrieved from the datalogger internal
storage manually").

Kenapa mendukung dua format:
- CSV  -> universal, gampang dibuka manual, biasanya format asli dari alat/SD card
- Parquet -> format yang dipakai LBN untuk data angin mereka (lebih efisien,
             tipe data sudah tersimpan rapi per kolom). Kalau LBN nanti minta
             format yang konsisten dengan data angin mereka, tinggal export
             ke parquet juga.

Format kolom yang diharapkan (baik di CSV maupun Parquet):
    sensor_id, timestamp, voltage, current, power (power opsional)

Cara pakai:
    python file_importer.py sample_data.csv
    python file_importer.py data_agustus.parquet
"""

import sys
import requests
import pandas as pd

API_URL = "http://localhost:5000/api/ingest"

# Harus sama dengan APP_USERNAME/APP_PASSWORD di app.py (atau environment variable-nya)
API_USERNAME = "admin"
API_PASSWORD = "lbn-ciheras-2026"

# Sesuaikan mapping ini kalau nama kolom dari LBN berbeda
COLUMN_MAP = {
    "sensor_id": "sensor_id",
    "timestamp": "timestamp",
    "voltage": "voltage",
    "current": "current",
    "power": "power",
}

BATCH_SIZE = 20


def read_data_file(filepath):
    """
    Baca file CSV atau Parquet berdasarkan ekstensinya, kembalikan sebagai
    pandas DataFrame yang sudah diseragamkan nama kolomnya.
    """
    if filepath.lower().endswith(".parquet"):
        df = pd.read_parquet(filepath)
    elif filepath.lower().endswith(".csv"):
        df = pd.read_csv(filepath)
    else:
        raise ValueError("Format file tidak didukung. Gunakan .csv atau .parquet")

    # Buang kolom index bawaan kalau ada (kasus umum saat export dari pandas)
    if "Unnamed: 0" in df.columns:
        df = df.drop(columns=["Unnamed: 0"])

    required = [COLUMN_MAP["sensor_id"], COLUMN_MAP["timestamp"],
                COLUMN_MAP["voltage"], COLUMN_MAP["current"]]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(
            f"Kolom wajib tidak ditemukan: {missing}. "
            f"Kolom yang ada di file: {list(df.columns)}. "
            f"Sesuaikan COLUMN_MAP di file_importer.py kalau nama kolomnya beda."
        )

    return df


def dataframe_to_readings(df):
    """Ubah DataFrame jadi list of dict siap dikirim ke API."""
    readings = []
    has_power = COLUMN_MAP["power"] in df.columns

    for _, row in df.iterrows():
        try:
            reading = {
                "sensor_id": str(row[COLUMN_MAP["sensor_id"]]).strip(),
                "timestamp": pd.Timestamp(row[COLUMN_MAP["timestamp"]]).isoformat(),
                "voltage": float(row[COLUMN_MAP["voltage"]]),
                "current": float(row[COLUMN_MAP["current"]]),
            }
            if has_power and pd.notna(row[COLUMN_MAP["power"]]):
                reading["power"] = float(row[COLUMN_MAP["power"]])
            readings.append(reading)
        except (ValueError, KeyError) as e:
            print(f"  [SKIP] Baris rusak/format salah: {dict(row)} -> {e}")

    return readings


def import_data_file(filepath, api_url=API_URL):
    """Baca file (CSV/Parquet) lalu kirim ke API /api/ingest secara batch."""
    df = read_data_file(filepath)
    readings = dataframe_to_readings(df)
    print(f"Membaca {len(readings)} baris valid dari {filepath} "
          f"(format: {'Parquet' if filepath.endswith('.parquet') else 'CSV'})")

    total_processed = 0
    total_invalid = 0
    total_anomaly = 0

    for i in range(0, len(readings), BATCH_SIZE):
        batch = readings[i:i + BATCH_SIZE]
        try:
            resp = requests.post(api_url, json=batch, auth=(API_USERNAME, API_PASSWORD), timeout=10)
            resp.raise_for_status()
            result = resp.json()
            total_processed += result["processed"]
            for r in result["results"]:
                if not r.get("is_valid", True):
                    total_invalid += 1
                if r.get("is_anomaly"):
                    total_anomaly += 1
            print(f"  Batch {i // BATCH_SIZE + 1}: {result['processed']} data terkirim")
        except requests.exceptions.ConnectionError:
            print("Gagal konek ke API. Pastikan app.py sudah dijalankan (python app.py).")
            return
        except requests.exceptions.HTTPError as e:
            print(f"  Error dari server: {e} -- {resp.text}")

    print(f"\nSelesai. Total diproses: {total_processed}, "
          f"invalid: {total_invalid}, anomali: {total_anomaly}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Cara pakai: python file_importer.py <nama_file.csv | nama_file.parquet>")
        sys.exit(1)
    import_data_file(sys.argv[1])
