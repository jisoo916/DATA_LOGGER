"""
anomaly.py
Modul deteksi anomali sederhana berbasis moving average + standar deviasi.
Menandai pembacaan sensor yang menyimpang signifikan dari tren data terbaru
(indikasi sensor error, gangguan turbin, atau kondisi tidak biasa).
"""

import statistics


def detect_anomaly(current_power, recent_readings, std_threshold=2.0, min_samples=5):
    """
    current_power: nilai power dari pembacaan yang baru masuk
    recent_readings: list dict data terakhir (hasil query get_recent_readings_for_anomaly_check)
    std_threshold: berapa kali standar deviasi dianggap anomali (default 2 std dev)

    Return: (is_anomaly: bool, reason: str)
    """
    if len(recent_readings) < min_samples:
        return False, "Data historis belum cukup untuk deteksi anomali"

    recent_powers = [r["power"] for r in recent_readings if r["power"] is not None]

    if len(recent_powers) < min_samples:
        return False, "Data historis belum cukup untuk deteksi anomali"

    mean_power = statistics.mean(recent_powers)
    try:
        stdev_power = statistics.stdev(recent_powers)
    except statistics.StatisticsError:
        return False, "Variansi data tidak cukup untuk hitung standar deviasi"

    if stdev_power == 0:
        return False, "OK"

    z_score = abs(current_power - mean_power) / stdev_power

    if z_score > std_threshold:
        return True, (
            f"Power {current_power:.2f}W menyimpang {z_score:.2f} std-dev dari rata-rata "
            f"{mean_power:.2f}W (threshold {std_threshold})"
        )

    return False, "OK"
