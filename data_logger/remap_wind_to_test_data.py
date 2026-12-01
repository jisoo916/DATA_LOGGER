"""
remap_wind_to_test_data.py
Script SEKALI PAKAI untuk keperluan testing pipeline pakai data lapangan asli.

Baca file data angin mentah dari LBN (LBN_2026_03.csv, hasil download dari
lenterabumi.com/potensi-angin atau repo wra-lbn -- kolomnya: time, wspd_10m,
wspd_15m, wdir_15m), lalu:
1. Downsample (ambil 1 baris tiap 300 baris asli, supaya jumlah data tetap
   manageable buat testing -- dari ~1 juta baris jadi ~3400 baris)
2. Remap ke skema yang dipakai sistem ini (sensor_id, timestamp, voltage,
   current) -- CATATAN: voltage/current di sini cuma pinjam nilai kecepatan
   angin (wspd_15m, wspd_10m), BUKAN representasi elektrikal asli. Tujuannya
   murni buat stress-test infrastruktur pipeline (parsing file besar, gap
   detection pakai timestamp asli yang beneran ada gap-nya di lapangan,
   integrity hash) -- bukan buat menguji validasi rentang voltage/current
   yang sesungguhnya.

Cara pakai:
    python remap_wind_to_test_data.py LBN_2026_03.csv

Akan menghasilkan file baru: LBN_2026_03_sample.csv (siap dipakai dengan
file_importer.py).
"""

import sys
import pandas as pd


def main():
    if len(sys.argv) < 2:
        print("Cara pakai: python remap_wind_to_test_data.py <nama_file_mentah.csv>")
        sys.exit(1)

    input_path = sys.argv[1]
    output_path = input_path.rsplit(".", 1)[0] + "_sample.csv"

    print(f"Membaca {input_path} ...")
    df = pd.read_csv(input_path)
    print(f"Total baris asli: {len(df)}")

    df["time"] = pd.to_datetime(df["time"])

    # Downsample: ambil tiap baris ke-300 (kira-kira tiap 5 menit)
    sampled = df.iloc[::300].copy()
    print(f"Baris setelah downsample: {len(sampled)}")

    out = pd.DataFrame({
        "sensor_id": "ANEMOMETER-15M",
        "timestamp": sampled["time"].dt.strftime("%Y-%m-%dT%H:%M:%S"),
        "voltage": sampled["wspd_15m"],
        "current": sampled["wspd_10m"].clip(lower=0.1),
    })

    out.to_csv(output_path, index=False)
    print(f"Selesai. File tersimpan: {output_path}")
    print(f"Total baris siap diimpor: {len(out)}")


if __name__ == "__main__":
    main()