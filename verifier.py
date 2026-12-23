"""Verifier Deterministik terpisah dari LLM (FR-11, NFR-05, NFR-06, NFR-08)."""


def check_weekly(schedule: list[dict], budget: int, hari: int, alergi: list[str], tmax: int):
    err = []
    alergi_set = {a.lower().strip() for a in alergi}
    all_meals = []
    for day in schedule:
        for sk in ("sarapan", "makan_siang", "makan_malam"):
            m = day["slots"].get(sk)
            if m:
                all_meals.append(m)

    expected_meals = hari * 3
    total = sum(r["biaya"] for r in all_meals)

    if len(schedule) != hari or len(all_meals) != expected_meals:
        err.append(f"jumlah slot ({len(all_meals)}) tidak sesuai {hari} hari x 3 slot")
    if total > budget:
        err.append(f"total biaya Rp{total:,} melebihi anggaran Rp{budget:,}")
    if any(set(r.get("alergen", [])) & alergi_set for r in all_meals):
        err.append("ditemukan alergen terlarang pada jadwal")
    if any(r["menit"] > tmax for r in all_meals):
        err.append(f"ada menu melebihi batas waktu masak {tmax} menit")

    d_cnt = max(len(schedule), 1)
    daily_kcal = sum(r["kcal"] for r in all_meals) / d_cnt
    daily_prot = sum(r["protein"] for r in all_meals) / d_cnt

    if not (1100 <= daily_kcal <= 2150):
        err.append(f"energi harian rata-rata ({round(daily_kcal)} kkal) di luar rentang sehat 1100–2150 kkal")
    if daily_prot < 55:
        err.append(f"protein harian rata-rata ({round(daily_prot, 1)}g) kurang dari 55g/hari")
    if any(not r.get("label_harga") for r in all_meals):
        err.append("ada harga tanpa label sumber (melanggar RB-01)")

    return {
        "ok": not err,
        "errors": err,
        "total": total,
        "total_slot": len(all_meals),
        "kcal_rata": round(daily_kcal),         # kkal per hari per porsi (3 slot)
        "protein_rata": round(daily_prot, 1),   # gram protein per hari per porsi (3 slot)
        "kcal_per_slot": round(daily_kcal / 3),
        "protein_per_slot": round(daily_prot / 3, 1),
    }
