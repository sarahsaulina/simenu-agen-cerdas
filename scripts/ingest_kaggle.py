"""
Pipeline Ingestion Dataset Kaggle -> SIMENU (Pertemuan 10, Subbab 5.4 Proposal)
Mengonversi Indonesian_Food_Recipes.csv (Kaggle) menjadi data/recipes.json terstandarisasi.
Cara jalankan dari folder root:
    python scripts/ingest_kaggle.py Indonesian_Food_Recipes.csv.zip
"""
import json
import pathlib
import re
import sys
import zipfile
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRICES = json.loads((ROOT / "data" / "prices.json").read_text(encoding="utf-8"))

NUTRI_MAP = {
    "ayam": (495, 30), "tempe": (460, 22), "tahu": (435, 21),
    "ikan": (485, 31), "telur": (475, 21), "sapi": (545, 33), "udang": (490, 30),
}


def clean_title(t):
    t = re.sub(r"#\S+", "", str(t))
    t = re.sub(r"[^\w\s\-\+\(\)&/]", "", t)
    return re.sub(r"\s+", " ", t).strip()[:55]


def parse_steps(s):
    lines = [re.sub(r"^\d+[\)\.\s]+", "", line).strip() for line in str(s).split("\n") if line.strip()]
    lines = [l for l in lines if len(l) > 5 and not l.lower().startswith("langkah")]
    return lines[:6] if lines else ["Siapkan bahan.", "Masak hingga matang dan sajikan."]


def map_ingredients(ing_text, category):
    t = str(ing_text).lower()
    bahan = []
    if category == "ayam":
        bahan.append({"nama": "ayam potong", "qty": 450, "unit": "g"})
    elif category == "tempe":
        bahan.append({"nama": "tempe", "qty": 450, "unit": "g"})
    elif category == "tahu":
        bahan.append({"nama": "tahu", "qty": 450, "unit": "g"})
    elif category == "telur":
        bahan.append({"nama": "telur ayam", "qty": 5, "unit": "butir"})
    elif category == "ikan":
        nama_ikan = "ikan tongkol" if "tongkol" in t else ("ikan kembung" if "kembung" in t else "ikan nila")
        bahan.append({"nama": nama_ikan, "qty": 450, "unit": "g"})
    elif category == "udang":
        bahan.append({"nama": "udang", "qty": 350, "unit": "g"})
    elif category == "sapi":
        bahan.append({"nama": "daging sapi", "qty": 300, "unit": "g"})

    rules = [
        ("bayam", "bayam", 2, "ikat"), ("kangkung", "kangkung", 2, "ikat"),
        ("buncis", "buncis", 200, "g"), ("wortel", "wortel", 200, "g"),
        ("kol", "kol", 200, "g"), ("kacang panjang", "kacang panjang", 200, "g"),
        ("labu siam", "labu siam", 250, "g"), ("tomat", "tomat", 100, "g"),
        ("kecap", "kecap manis", 30, "ml"), ("santan", "santan instan", 65, "ml"),
        ("tepung", "tepung bumbu", 100, "g"), ("bawang merah", "bawang merah", 50, "g"),
        ("bawang putih", "bawang putih", 30, "g"), ("cabe", "cabai merah", 50, "g"),
    ]
    seen = {b["nama"] for b in bahan}
    for kw, std_name, qty, unit in rules:
        if kw in t and std_name not in seen:
            bahan.append({"nama": std_name, "qty": qty, "unit": unit})
            seen.add(std_name)
        if len(bahan) >= 6:
            break
    bahan.append({"nama": "beras", "qty": 300, "unit": "g"})
    bahan.append({"nama": "minyak & bumbu", "qty": 2, "unit": "paket"})
    return bahan


def detect_allergens(ing_text, category):
    t = str(ing_text).lower()
    alg = set()
    if category == "udang" or any(k in t for k in ["udang", "ebi", "terasi"]):
        alg.add("udang")
    if category == "telur" or "telur" in t or "telor" in t:
        alg.add("telur")
    if category == "ikan" or any(k in t for k in ["ikan", "tongkol", "tuna", "teri"]):
        alg.add("ikan")
    if "kacang tanah" in t:
        alg.add("kacang")
    return sorted(alg)


def run_ingestion(source_path: str):
    p = pathlib.Path(source_path)
    if p.suffix == ".zip":
        with zipfile.ZipFile(p) as z:
            csv_name = [n for n in z.namelist() if n.endswith(".csv")][0]
            with z.open(csv_name) as f:
                df = pd.read_csv(f)
    else:
        df = pd.read_csv(p)

    banned = ["by ", "recook", "ala ", "bumbu ulek", "frozen", "magic com", "puff", "dimsum", "siomay", "sempol", "sate telur gulung", "khas batam"]
    targets = {"ayam": 10, "tempe": 9, "tahu": 9, "ikan": 8, "telur": 8, "sapi": 4, "udang": 4}
    curated, used = [], set()

    for cat, quota in targets.items():
        sub = df[(df["Category"] == cat) & (df["Total Ingredients"].between(5, 16)) & (df["Total Steps"].between(3, 8))]
        sub = sub.sort_values("Loves", ascending=False)
        cnt = 0
        for _, row in sub.iterrows():
            title = clean_title(row["Title"])
            tl = title.lower()
            if len(title) < 6 or len(title) > 42 or tl in used or any(b in tl for b in banned):
                continue
            alergen = detect_allergens(row["Ingredients"], cat)
            if cat in ("ayam", "tempe", "tahu") and alergen:
                continue
            bahan = map_ingredients(row["Ingredients"], cat)
            cost = sum((b["qty"] / PRICES[b["nama"]]["per"]) * PRICES[b["nama"]]["harga"] for b in bahan)
            steps = parse_steps(row["Steps"])
            menit = min(45, max(15, 10 + len(steps) * 5))
            if cnt < 3:
                menit = min(menit, 25)
            base_kcal, base_prot = NUTRI_MAP[cat]
            curated.append({
                "nama": title,
                "cost": int(round(cost)),
                "pref": 3 if row["Loves"] >= 80 else 2,
                "alergen": alergen,
                "menit": menit,
                "kcal": int(base_kcal + (len(bahan) - 4) * 12),
                "protein": int(base_prot + (1 if len(bahan) > 5 else 0)),
                "protein_utama": cat,
                "bahan": bahan,
                "langkah": steps,
                "sumber_resep": "Kaggle: Indonesian_Food_Recipes",
                "loves": int(row["Loves"]),
            })
            used.add(tl)
            cnt += 1
            if cnt >= quota:
                break

    out_path = ROOT / "data" / "recipes.json"
    out_path.write_text(json.dumps(curated, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Berhasil mengkurasi {len(curated)} resep Kaggle -> {out_path}")


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else "Indonesian_Food_Recipes.csv.zip"
    run_ingestion(src)
