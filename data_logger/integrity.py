"""
integrity.py
Modul integrity check menggunakan hashing (SHA-256) untuk memastikan data
sensor yang tersimpan tidak berubah/corrupt sejak awal masuk ke sistem.
Konsepnya mirip praktik digital forensics: hash sebagai "sidik jari" data.
"""

import hashlib
import json


def compute_reading_hash(sensor_id, timestamp, voltage, current, power):
    """Hash untuk satu baris data (dipakai sebagai fingerprint individual)."""
    payload = f"{sensor_id}|{timestamp}|{voltage}|{current}|{power}"
    return hashlib.sha256(payload.encode()).hexdigest()


def compute_batch_hash(readings):
    """
    Hash untuk satu batch data (kumpulan pembacaan sensor yang masuk bersamaan).
    Berguna untuk verifikasi bahwa satu batch data tidak dimodifikasi setelah disimpan.
    """
    serialized = json.dumps(readings, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode()).hexdigest()


def verify_batch(readings, stored_hash):
    """Bandingkan hash batch data saat ini dengan hash yang tersimpan di DB."""
    current_hash = compute_batch_hash(readings)
    return current_hash == stored_hash, current_hash
