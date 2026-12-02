from . import db


def get_price(nama: str):
    prices = db.load_all_prices()
    return prices.get(nama.lower().strip())


def list_prices(item: str | None = None):
    prices = db.load_all_prices()
    if not item:
        return prices
    q = item.lower().strip()
    return {k: v for k, v in prices.items() if q in k}


def attach_costs(recipes: list, porsi: int = 2):
    """Menghitung biaya setiap resep dari tabel price_quotes dengan sumber & tanggal (RB-01, FR-09)."""
    prices = db.load_all_prices()
    out = []
    faktor = porsi / 2.0
    for r in recipes:
        r = dict(r)
        total, ok, sumber = 0.0, bool(r.get("bahan")), set()
        for b in r.get("bahan", []):
            p = prices.get(b["nama"].lower().strip())
            if not p:
                ok = False
                break
            total += (b["qty"] / p["per"]) * p["harga"]
            sumber.add(f'{p["sumber"]} ({p["tanggal"]})')
        if ok:
            r["biaya"] = round(total * faktor)
            r["label_harga"] = "; ".join(sorted(sumber))
            r["confidence_harga"] = 0.90
        else:
            r["biaya"] = round(r.get("cost", 15000) * faktor)
            r["label_harga"] = "perkiraan (data sampel)"
            r["confidence_harga"] = 0.55
        out.append(r)
    return out
