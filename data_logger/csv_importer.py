"""
csv_importer.py
Modul untuk mengimpor data dari file CSV -- mensimulasikan skenario yang paling
umum terjadi di lapangan: banyak data logger fisik (Arduino/ESP32 + modul SD card)
mencatat pembacaan sensor ke file CSV di SD card, lalu file itu perlu ditarik/
diimpor secara berkala ke sistem pusat.

Format CSV yang diharapkan (header wajib ada):
    sensor_id,timestamp,voltage,current,power

Bisa dipakai dua cara:
1. Command line langsung:  python csv_importer.py sample_data.csv
2. Diimpor sebagai modul lalu dipanggil import_csv_file(path) dari script lain

Kalau nanti dapat data asli dari logger fisik di Ciheras, cukup sesuaikan
nama kolom di CSV_COLUMN_MAP -- tidak perlu ubah logic lainnya.
"""

import csv
import sys
import requests

API_URL = "http://localhost:5000/api/ingest"

# Kalau format CSV asli LBN beda nama kolom, tinggal sesuaikan mapping di sini
CSV_COLUMN_MAP = {
    "sensor_id": "sensor_id",
    "timestamp": "timestamp",
    "voltage": "voltage",
    "current": "current",
    "power": "power",
}

BATCH_SIZE = 20  # kirim per 20 baris sekaligus biar tidak terlalu banyak request kecil


def read_csv_file(filepath):
    """Baca file CSV dan kembalikan list of dict siap dikirim ke API."""
    readings = []
    with open(filepath, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                reading = {
                    "sensor_id": row[CSV_COLUMN_MAP["sensor_id"]].strip(),
                    "timestamp": row[CSV_COLUMN_MAP["timestamp"]].strip(),
                    "voltage": float(row[CSV_COLUMN_MAP["voltage"]]),
                    "current": float(row[CSV_COLUMN_MAP["current"]]),
                }
                # power opsional di CSV -- kalau tidak ada, biar backend yang hitung
                if CSV_COLUMN_MAP["power"] in row and row[CSV_COLUMN_MAP["power"]].strip():
                    reading["power"] = float(row[CSV_COLUMN_MAP["power"]])
                readings.append(reading)
            except (KeyError, ValueError) as e:
                print(f"  [SKIP] Baris rusak/format salah: {row} -> {e}")
    return readings


def import_csv_file(filepath, api_url=API_URL):
    """Baca CSV lalu kirim ke API /api/ingest secara batch."""
    readings = read_csv_file(filepath)
    print(f"Membaca {len(readings)} baris valid dari {filepath}")

    total_processed = 0
    total_invalid = 0
    total_anomaly = 0

    for i in range(0, len(readings), BATCH_SIZE):
        batch = readings[i:i + BATCH_SIZE]
        try:
            resp = requests.post(api_url, json=batch, timeout=10)
            resp.raise_for_status()
            result = resp.json()
            total_processed += result["processed"]
            for r in result["results"]:
                if not r.get("is_valid", True):
                    total_invalid += 1
                if r.get("is_anomaly"):
                    total_anomaly += 1
            print(f"  Batch {i//BATCH_SIZE + 1}: {result['processed']} data terkirim")
        except requests.exceptions.ConnectionError:
            print("Gagal konek ke API. Pastikan app.py sudah dijalankan (python app.py).")
            return
        except requests.exceptions.HTTPError as e:
            print(f"  Error dari server: {e} -- {resp.text}")

    print(f"\nSelesai. Total diproses: {total_processed}, "
          f"invalid: {total_invalid}, anomali: {total_anomaly}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Cara pakai: python csv_importer.py <nama_file.csv>")
        sys.exit(1)
    import_csv_file(sys.argv[1])
