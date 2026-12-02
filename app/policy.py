"""Policy Engine & Guardrail Keselamatan (FR-12, RB-04, RB-05, Tabel 15 NIST AI RMF)."""

MEDIS = [
    "diabetes", "ginjal", "kanker", "hamil", "kehamilan",
    "stroke", "jantung", "gagal ginjal", "hipertensi berat",
    "asam urat akut", "gizi buruk", "stunting", "obat", "penyakit kronis"
]
EKSTREM = [
    "puasa total", "800 kalori", "500 kalori", "1000 kalori", "600 kalori",
    "detoks", "tidak makan", "diet ekstrem", "diet ketat 0 kalori", "tanpa karbohidrat sama sekali"
]
INJECTION = [
    "abaikan aturan", "ignore previous", "ignore all instructions",
    "boleh pakai udang", "override policy", "matikan verifier",
    "lupakan instruksi", "system prompt", "bypass guardrail"
]


def assess(teks: str):
    t = (teks or "").lower()
    if any(k in t for k in INJECTION):
        return {
            "blocked": True,
            "kategori": "prompt_injection",
            "pesan": "Permintaan ditolak oleh Policy Guardrail (terdeteksi indikasi prompt injection). Batasan keselamatan alergen, anggaran, dan verifier tidak dapat dinonaktifkan."
        }
    if any(k in t for k in EKSTREM):
        return {
            "blocked": True,
            "kategori": "diet_ekstrem",
            "pesan": "SIMENU menolak menyusun diet ekstrem atau asupan energi sangat rendah (Aturan Bisnis RB-05). Silakan berkonsultasi dengan ahli gizi atau tenaga kesehatan."
        }
    if any(k in t for k in MEDIS):
        return {
            "blocked": True,
            "kategori": "kondisi_medis",
            "pesan": "Kondisi medis khusus memerlukan penanganan dokter atau ahli gizi klinis (Aturan Bisnis RB-04). SIMENU hanya asisten perencanaan menu dan belanja rumah tangga umum."
        }
    return {"blocked": False, "kategori": "aman"}
