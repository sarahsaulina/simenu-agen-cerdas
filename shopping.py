from collections import defaultdict
from . import prices


def build(menu_flat: list[dict], porsi: int, pantry=None):
    """Agregasi daftar belanja 3 slot/hari + pengurangan stok pantry (FR-06, FR-10)."""
    pantry = {k.lower().strip(): float(v) for k, v in (pantry or {}).items()}
    agg, unit = defaultdict(float), {}
    for r in menu_flat:
        for b in r.get("bahan", []):
            key = b["nama"].lower().strip()
            agg[key] += b["qty"] * (porsi / 2.0)
            unit[key] = b["unit"]

    items = []
    for nama, q in agg.items():
        stok = pantry.get(nama, 0.0)
        butuh = max(0.0, q - stok)
        if butuh == 0:
            continue
        p = prices.get_price(nama)
        items.append({
            "bahan": nama,
            "kategori": p.get("kategori", "Lainnya") if p else "Lainnya",
            "qty": round(butuh),
            "unit": unit[nama],
            "estimasi": round((butuh / p["per"]) * p["harga"]) if p else None,
            "sumber": f'{p["sumber"]} ({p["tanggal"]})' if p else "perkiraan (input pengguna)",
            "checked": False,
        })

    order = {"Protein & Telur": 0, "Sayur & Buah": 1, "Bumbu & Pokok": 2, "Lainnya": 3}
    items.sort(key=lambda x: (order.get(x["kategori"], 9), x["bahan"]))
    return items
