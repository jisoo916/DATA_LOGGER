# Data Pipeline & Data Integrity System — Data Logger PLTB Skala Mikro
### Kerja Praktik — PT Lentera Bumi Nusantara (Ciheras University)
Yunizar Alfan Rizki — 2303040115 — Teknik Informatika UMP

## Tentang Proyek Ini
Sistem ini menangani sisi **backend / data engineering** dari data logger sensor
kelistrikan turbin angin skala mikro: bagaimana data dari sensor **diakuisisi**,
**divalidasi**, **dicek integritasnya**, dan **dianalisis (deteksi anomali)**
sebelum dikonsumsi oleh dashboard monitoring (dikerjakan terpisah oleh rekan tim).

## Arsitektur / Alur Data

```
Sensor / Simulator
       |
       v
POST /api/ingest  --------->  [1] Validasi (validator.py)
                                    - range check voltage/current
                                    - konsistensi power = V x I
                                    - gap detection (data hilang/telat)
                                    - duplicate check
                               |
                               v
                              [2] Deteksi Anomali (anomaly.py)
                                    - moving average + z-score
                               |
                               v
                              [3] Simpan ke Database (models.py)
                               |
                               v
                              [4] Hitung Hash Integritas Batch (integrity.py)
       |
       v
Dashboard (GET /api/readings, /api/stats, dst) <--- dikonsumsi tim dashboard
```

## Struktur File

| File | Fungsi |
|---|---|
| `app.py` | Entry point Flask, semua endpoint REST API |
| `models.py` | Setup & query database SQLite |
| `validator.py` | Aturan validasi data (range, konsistensi, gap, duplikat) |
| `integrity.py` | Hashing SHA-256 untuk cek integritas per batch data |
| `anomaly.py` | Deteksi anomali berbasis moving average & z-score |
| `simulator.py` | Generator data dummy untuk testing pipeline sebelum ada hardware asli |
| `file_importer.py` | Import data dari file CSV **atau Parquet** (skenario logger fisik yang nyimpen ke SD card, atau format yang konsisten dengan data angin LBN) |
| `sample_data.csv` / `sample_data.parquet` | Contoh file untuk testing `file_importer.py` |

## Cara Menjalankan

```bash
pip install -r requirements.txt

# Terminal 1: jalankan server
python app.py

# Terminal 2: jalankan simulator (generate & kirim data dummy)
python simulator.py
```

Lalu cek hasilnya di browser / curl:
- `GET  http://localhost:5000/api/stats` — ringkasan jumlah data valid/invalid/anomali
- `GET  http://localhost:5000/api/readings` — semua data
- `GET  http://localhost:5000/api/readings/valid` — hanya data yang lolos validasi
- `GET  http://localhost:5000/api/readings/invalid` — data yang gagal validasi + alasannya
- `GET  http://localhost:5000/api/anomalies` — data yang terdeteksi anomali
- `GET  http://localhost:5000/api/stats/daily` — ringkasan rata-rata/min/max power per hari per sensor
- `GET  http://localhost:5000/api/export/csv` — download semua data valid dalam format CSV

## Import Data dari CSV atau Parquet (skenario paling mungkin di lapangan)

Kebanyakan data logger fisik (Arduino/ESP32 + modul SD card) mencatat data ke file
CSV di SD card. Kalau nanti dapat file seperti itu dari LBN:

```bash
python file_importer.py sample_data.csv
python file_importer.py sample_data.parquet
```

File importer otomatis mendeteksi format dari ekstensi file. Parquet didukung
karena itu format yang dipakai LBN untuk data angin mereka (lihat repo
[wra-lbn](https://github.com/Lentera-Bumi-Nusantara/wra-lbn)) — kalau nanti
diminta format yang konsisten, tinggal export data ke parquet juga.

Format kolom yang dibutuhkan (baik CSV maupun Parquet), atau sesuaikan
`COLUMN_MAP` di `file_importer.py` kalau nama kolom LBN berbeda:

```
sensor_id,timestamp,voltage,current,power
TURBIN-01,2026-08-11T08:00:00,210.5,3.1,652.55
```

Kolom `power` opsional — kalau tidak ada, backend otomatis menghitungnya
dari voltage x current.

## Endpoint API

### `POST /api/ingest`
Menerima satu atau banyak pembacaan sensor sekaligus (list JSON).

```json
[
  {
    "sensor_id": "TURBIN-01",
    "timestamp": "2026-08-11T08:00:00",
    "voltage": 220.5,
    "current": 3.2,
    "power": 705.6
  }
]
```

### `GET /api/readings?limit=100&sensor_id=TURBIN-01`
List data, bisa difilter per sensor.

### `GET /api/stats`
Ringkasan: total data, jumlah valid/invalid, jumlah anomali, jumlah sensor aktif.

## TODO Sebelum & Selama di Lapangan (Ciheras)

1. **Konfirmasi ke pembimbing lapangan LBN**: format data logger yang sudah ada
   sekarang (serial? CSV? MQTT?), spesifikasi sensor (rentang voltage/current
   yang sebenarnya dipakai), dan modul Data Logger yang sudah tersedia di LBN
   — supaya `validator.py` bisa disesuaikan angka batasnya (saat ini masih
   asumsi 0–400V, 0–50A, HARUS diverifikasi di lapangan).
2. Ganti sumber data di `simulator.py` dengan pembacaan sensor asli
   (endpoint `/api/ingest` di `app.py` tidak perlu diubah — cukup ganti
   siapa yang mengirim datanya).
3. Kalau ada waktu lebih: tambah endpoint ekspor data (CSV) untuk dipakai
   tim dashboard, dan autentikasi sederhana (API key) untuk endpoint ingest.

## Catatan untuk Laporan KP
Modul-modul di proyek ini langsung memetakan ke BAB III (Pelaksanaan Proyek)
laporan KP:
- **Hasil Tahapan Pelaksanaan** → jelaskan tiap modul (validator, integrity,
  anomaly) beserta contoh data yang berhasil ditangani (screenshot response
  `/api/readings/invalid` dan `/api/anomalies` bisa jadi bukti visual).
- **Kendala Pelaksanaan** → catat di sini kalau ternyata spesifikasi sensor
  asli beda dari asumsi awal, atau kendala akses hardware di lapangan.
