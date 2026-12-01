"""
validator.py
Modul validasi data sensor kelistrikan (voltage, current, power) dari data logger.
Aturan validasi disesuaikan dengan karakteristik sistem PLTB skala mikro
(silakan sesuaikan angka batas MIN/MAX setelah dapat spesifikasi sensor asli dari LBN).
"""

# --- Batas nilai wajar (SESUAIKAN dengan spek sensor asli LBN saat orientasi) ---
VOLTAGE_MIN = 0.0
VOLTAGE_MAX = 400.0     # volt, asumsi sistem AC/DC turbin mikro
CURRENT_MIN = 0.0
CURRENT_MAX = 50.0      # ampere
POWER_TOLERANCE = 0.15  # toleransi selisih power = V x I terhadap nilai power yang dikirim (15%)


def validate_reading(voltage, current, power, last_reading_timestamp=None,
                      current_timestamp=None, max_gap_minutes=15):
    """
    Mengembalikan tuple (is_valid: bool, notes: str)
    Cek beberapa aturan sekaligus, notes berisi semua pelanggaran yang ditemukan.
    """
    issues = []

    # 1. Range check
    if not (VOLTAGE_MIN <= voltage <= VOLTAGE_MAX):
        issues.append(f"Voltage {voltage}V di luar rentang wajar ({VOLTAGE_MIN}-{VOLTAGE_MAX}V)")

    if not (CURRENT_MIN <= current <= CURRENT_MAX):
        issues.append(f"Current {current}A di luar rentang wajar ({CURRENT_MIN}-{CURRENT_MAX}A)")

    # 2. Konsistensi power = V x I
    expected_power = voltage * current
    if expected_power > 0:
        diff_ratio = abs(power - expected_power) / expected_power
        if diff_ratio > POWER_TOLERANCE:
            issues.append(
                f"Power {power}W tidak konsisten dengan V*I={expected_power:.2f}W "
                f"(selisih {diff_ratio*100:.1f}%)"
            )

    # 3. Gap detection (data hilang/telat)
    if last_reading_timestamp and current_timestamp:
        gap = (current_timestamp - last_reading_timestamp).total_seconds() / 60
        if gap > max_gap_minutes:
            issues.append(f"Gap {gap:.1f} menit sejak data terakhir (batas {max_gap_minutes} menit)")

    is_valid = len(issues) == 0
    notes = "; ".join(issues) if issues else "OK"
    return is_valid, notes


def check_duplicate(existing_readings, sensor_id, timestamp):
    """Cek apakah kombinasi sensor_id + timestamp sudah pernah masuk sebelumnya."""
    for r in existing_readings:
        if r["sensor_id"] == sensor_id and r["timestamp"] == timestamp:
            return True
    return False
