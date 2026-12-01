"""
serial_importer.py
Untuk skenario data logger yang terhubung LANGSUNG ke laptop lewat kabel USB
(umum untuk setup Arduino/ESP32 custom) -- bukan yang nyimpen ke SD card
(itu pakai file_importer.py) dan bukan juga yang sudah online/WiFi ke server
(itu bisa langsung request langsung ke /api/ingest dari device-nya).

CARA KERJA:
Alat Arduino/ESP32 biasanya nge-print data ke Serial Monitor dalam format
teks per baris, misalnya:
    TURBIN-01,220.5,3.2
    TURBIN-01,221.0,3.1
Script ini "mendengarkan" port USB itu, parsing tiap baris yang masuk,
lalu mengirimkannya ke API /api/ingest -- sama seperti data dari CSV/simulator.

SEBELUM DIPAKAI, WAJIB DISESUAIKAN:
1. SERIAL_PORT -- lihat di Device Manager (Windows) alat itu terdaftar
   sebagai COM berapa (misal "COM3", "COM5", dst).
2. BAUD_RATE -- harus sama persis dengan yang di-set pada kode Arduino/ESP32
   (nilai umum: 9600 atau 115200).
3. parse_line() -- SESUAIKAN dengan format asli yang keluar dari alat.
   Kemungkinan besar formatnya beda dari asumsi awal di bawah ini, jadi
   jalankan dulu mode "TEST BACA MENTAH" (lihat di bagian bawah file ini)
   untuk melihat seperti apa data mentah yang dikirim alat, baru sesuaikan
   parsing-nya.

Install dulu library yang dibutuhkan:
    pip install pyserial

Cara pakai:
    python serial_importer.py          -> mode normal, kirim data ke API
    python serial_importer.py --test   -> mode test, cuma nampilin data mentah
                                           dari alat tanpa dikirim ke API dulu
                                           (PAKAI INI DULU sebelum mode normal!)
"""

import sys
import time
from datetime import datetime

import requests

try:
    import serial
except ImportError:
    print("Library 'pyserial' belum terinstall. Jalankan dulu:")
    print("    pip install pyserial")
    sys.exit(1)

# ================== KONFIGURASI -- WAJIB DISESUAIKAN ==================
SERIAL_PORT = "COM3"       # ganti sesuai port yang terdeteksi di laptop lo
BAUD_RATE = 9600           # samakan dengan setting di kode Arduino/ESP32
SENSOR_ID_DEFAULT = "TURBIN-01"  # dipakai kalau baris data tidak menyertakan sensor_id
# ========================================================================

API_URL = "http://localhost:5000/api/ingest"
API_USERNAME = "admin"
API_PASSWORD = "lbn-ciheras-2026"

BATCH_SIZE = 10           # kirim ke API tiap terkumpul sekian baris
BATCH_TIMEOUT_SEC = 10    # atau kirim tiap sekian detik, mana yang duluan tercapai


def parse_line(raw_line):
    """
    Ubah satu baris teks mentah dari serial jadi dict siap dikirim ke API.
    SESUAIKAN fungsi ini dengan format asli yang keluar dari alat LBN.

    Asumsi format default (SILAKAN DIGANTI setelah lihat data asli):
        "TURBIN-01,220.5,3.2"   -> sensor_id, voltage, current
    """
    parts = raw_line.strip().split(",")

    if len(parts) == 3:
        # format: sensor_id,voltage,current
        sensor_id, voltage_str, current_str = parts
    elif len(parts) == 2:
        # format tanpa sensor_id: voltage,current -- pakai default
        sensor_id = SENSOR_ID_DEFAULT
        voltage_str, current_str = parts
    else:
        raise ValueError(f"Format baris tidak dikenali: '{raw_line}'")

    voltage = float(voltage_str.strip())
    current = float(current_str.strip())

    return {
        "sensor_id": sensor_id.strip(),
        "timestamp": datetime.now().isoformat(),
        "voltage": voltage,
        "current": current,
    }


def send_batch(batch):
    if not batch:
        return
    try:
        resp = requests.post(API_URL, json=batch, auth=(API_USERNAME, API_PASSWORD), timeout=10)
        resp.raise_for_status()
        result = resp.json()
        print(f"  -> Terkirim {result['processed']} data ke server.")
    except requests.exceptions.ConnectionError:
        print("  -> GAGAL: tidak bisa konek ke server. Pastikan app.py sedang berjalan.")
    except requests.exceptions.HTTPError as e:
        print(f"  -> GAGAL: {e} -- {resp.text}")


def run_test_mode():
    """Mode test: cuma nampilin data mentah dari serial port, tidak dikirim ke API."""
    print(f"[MODE TEST] Membuka {SERIAL_PORT} @ {BAUD_RATE} baud...")
    print("Menampilkan data mentah yang masuk. Tekan Ctrl+C untuk berhenti.\n")
    try:
        with serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=2) as ser:
            while True:
                line = ser.readline().decode("utf-8", errors="replace").strip()
                if line:
                    print(f"RAW: {line!r}")
                    try:
                        parsed = parse_line(line)
                        print(f"  -> Berhasil di-parse: {parsed}")
                    except ValueError as e:
                        print(f"  -> Gagal di-parse ({e}). Sesuaikan fungsi parse_line().")
    except serial.SerialException as e:
        print(f"Tidak bisa membuka {SERIAL_PORT}: {e}")
        print("Cek nama port yang benar di Device Manager (Windows), lalu ubah SERIAL_PORT di atas.")
    except KeyboardInterrupt:
        print("\nDihentikan oleh user.")


def run_normal_mode():
    """Mode normal: baca serial, kumpulkan batch, kirim berkala ke API."""
    print(f"Membuka {SERIAL_PORT} @ {BAUD_RATE} baud...")
    print("Mendengarkan data dari alat. Tekan Ctrl+C untuk berhenti.\n")

    batch = []
    last_send_time = time.time()

    try:
        with serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=2) as ser:
            while True:
                line = ser.readline().decode("utf-8", errors="replace").strip()

                if line:
                    try:
                        reading = parse_line(line)
                        batch.append(reading)
                        print(f"Diterima: {reading}")
                    except ValueError as e:
                        print(f"[SKIP] {e}")

                should_send = (
                    len(batch) >= BATCH_SIZE or
                    (batch and time.time() - last_send_time >= BATCH_TIMEOUT_SEC)
                )
                if should_send:
                    send_batch(batch)
                    batch = []
                    last_send_time = time.time()

    except serial.SerialException as e:
        print(f"Tidak bisa membuka {SERIAL_PORT}: {e}")
        print("Cek nama port yang benar di Device Manager (Windows), lalu ubah SERIAL_PORT di atas.")
    except KeyboardInterrupt:
        print("\nMenghentikan... mengirim sisa data di buffer.")
        send_batch(batch)
        print("Selesai.")


if __name__ == "__main__":
    if "--test" in sys.argv:
        run_test_mode()
    else:
        run_normal_mode()