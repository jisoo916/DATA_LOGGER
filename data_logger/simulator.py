"""
simulator.py
Simulator data sensor turbin angin untuk testing pipeline SEBELUM punya akses
ke hardware sensor asli di LBN. Setelah dapat data real, ganti sumber data ini
dengan pembacaan serial/MQTT dari sensor sungguhan (tinggal ubah bagian
`generate_reading`, endpoint /api/ingest di app.py tidak perlu diubah).

Fitur simulasi:
- Variasi power mengikuti pola "kecepatan angin" harian (naik siang, turun malam)
- Sesekali generate data di luar rentang wajar (buat nguji validator)
- Sesekali generate data lompat waktu / gap (buat nguji gap detection)
- Sesekali generate duplikat (buat nguji duplicate check)
- Sesekali generate lonjakan power tak wajar (buat nguji anomaly detector)

Cara pakai:
    python simulator.py
(pastikan app.py sudah jalan duluan di terminal lain)
"""

import requests
import random
import time
from datetime import datetime, timedelta

API_URL = "http://localhost:5000/api/ingest"
SENSOR_IDS = ["TURBIN-01", "TURBIN-02"]

# Harus sama dengan APP_USERNAME/APP_PASSWORD di app.py (atau environment variable-nya)
API_USERNAME = "admin"
API_PASSWORD = "lbn-ciheras-2026"

current_time = datetime.now()
last_readings = {sid: None for sid in SENSOR_IDS}


def generate_reading(sensor_id, timestamp):
    """Generate satu pembacaan sensor yang realistis, dengan sesekali 'cacat' sengaja."""
    hour = timestamp.hour
    # simulasi pola angin: lebih kencang siang-sore
    base_voltage = 180 + 40 * max(0, (1 - abs(hour - 14) / 10))
    voltage = round(base_voltage + random.uniform(-5, 5), 2)
    current = round(random.uniform(1.5, 4.5), 2)
    power = round(voltage * current, 2)

    roll = random.random()

    # 5% kemungkinan data out-of-range (sensor error)
    if roll < 0.05:
        voltage = round(random.uniform(450, 600), 2)  # sengaja di luar batas wajar

    # 5% kemungkinan lonjakan power tak wajar TAPI tetap konsisten V*I
    # (jadi lolos validator, ketangkep di anomaly detector -- simulasi kondisi
    # nyata: turbin tiba-tiba generate output jauh di atas kebiasaan)
    elif roll < 0.10:
        spike_factor = random.uniform(2.5, 4)
        voltage = round(voltage * (spike_factor ** 0.5), 2)
        current = round(current * (spike_factor ** 0.5), 2)
        power = round(voltage * current, 2)

    return {
        "sensor_id": sensor_id,
        "timestamp": timestamp.isoformat(),
        "voltage": voltage,
        "current": current,
        "power": power
    }


def run_simulation(n_batches=20, delay_seconds=0.1, interval_minutes=5):
    global current_time
    print(f"Mengirim {n_batches} batch data ke {API_URL} ...")

    for i in range(n_batches):
        batch = []
        for sensor_id in SENSOR_IDS:
            ts = current_time

            # 5% kemungkinan bikin gap besar (skip beberapa interval)
            if random.random() < 0.05:
                ts = ts + timedelta(minutes=interval_minutes * random.randint(3, 6))

            reading = generate_reading(sensor_id, ts)
            batch.append(reading)

            # 5% kemungkinan kirim duplikat dari reading sebelumnya
            if last_readings[sensor_id] and random.random() < 0.05:
                batch.append(last_readings[sensor_id])

            last_readings[sensor_id] = reading

        try:
            resp = requests.post(API_URL, json=batch, auth=(API_USERNAME, API_PASSWORD), timeout=5)
            print(f"[Batch {i+1}/{n_batches}] status={resp.status_code} "
                  f"processed={resp.json().get('processed')}")
        except requests.exceptions.ConnectionError:
            print("Gagal konek ke API. Pastikan app.py sudah dijalankan (python app.py).")
            return

        current_time += timedelta(minutes=interval_minutes)
        time.sleep(delay_seconds)

    print("Simulasi selesai. Cek hasilnya di http://localhost:5000/api/stats")


if __name__ == "__main__":
    run_simulation()
