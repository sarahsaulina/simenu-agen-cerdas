import math
import random
import numpy as np
from scipy.optimize import milp, LinearConstraint, Bounds

HARI_LIST = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]


def _tool_compatible(recipe_tools: list[str], owned_tools: set[str], menit: int) -> bool:
    if not owned_tools:
        return True
    req = set(recipe_tools or ["wajan"])
    if owned_tools == {"rice_cooker"}:
        return "oven_bakaran" not in req and "blender" not in req and menit <= 30
    effective = set(owned_tools)
    if "blender" in effective:
        effective.add("ulekan")
    if "ulekan" in effective:
        effective.add("blender")
    if "rice_cooker" in effective:
        effective.add("panci")
    return req.issubset(effective)


def _arrange_calendar(sarapan_sel: list[dict], utama_sel: list[dict], hari: int, rng: random.Random | None = None) -> list[dict]:
    sarapan_list = list(sarapan_sel)
    ordered = sorted(utama_sel, key=lambda r: (r["kcal"], r["protein"]), reverse=True)
    if rng:
        rng.shuffle(sarapan_list)
        rng.shuffle(ordered)

    siang_pool, malam_pool = [], []
    for idx, r in enumerate(ordered):
        if idx % 2 == 0 and len(siang_pool) < hari:
            siang_pool.append(r)
        elif len(malam_pool) < hari:
            malam_pool.append(r)
        else:
            siang_pool.append(r)

    if rng:
        rng.shuffle(siang_pool)
        rng.shuffle(malam_pool)

    schedule = []
    used_malam = list(malam_pool)
    for d in range(hari):
        s_meal = dict(sarapan_list[d])
        s_meal["slot"] = "sarapan"
        l_meal = dict(siang_pool[d])
        l_meal["slot"] = "makan_siang"

        pick_idx = 0
        for idx, cand in enumerate(used_malam):
            if cand["protein_utama"] != l_meal["protein_utama"] and cand["protein_utama"] != s_meal["protein_utama"]:
                pick_idx = idx
                break
        d_meal = dict(used_malam.pop(pick_idx))
        d_meal["slot"] = "makan_malam"

        schedule.append({
            "day_index": d,
            "day_name": HARI_LIST[d % 7],
            "total_biaya": s_meal["biaya"] + l_meal["biaya"] + d_meal["biaya"],
            "total_kcal": s_meal["kcal"] + l_meal["kcal"] + d_meal["kcal"],
            "total_protein": s_meal["protein"] + l_meal["protein"] + d_meal["protein"],
            "slots": {
                "sarapan": s_meal,
                "makan_siang": l_meal,
                "makan_malam": d_meal,
            },
        })
    return schedule


def solve_weekly_3slot(recipes, budget, hari=7, alergi=(), tmax=40, alat_masak=None,
                       shuffle: bool = False, seed: int | None = None, exclude_names: list[str] | None = None):
    """
    Solver ILP untuk kalender 3 slot/hari (Sarapan, Makan Siang, Makan Malam).
    Jika shuffle=True (tombol Acak Jadwal), memberikan variasi acak pada skor preferensi
    dan penalti ringan pada menu sebelumnya agar jadwal benar-benar segar sambil tetap
    mematuhi 100% batasan keras (anggaran, alergi, gizi, waktu masak, variasi).
    """
    alergi_set = {a.lower().strip() for a in alergi}
    owned_tools = {t.lower().strip() for t in (alat_masak or []) if t.strip()}
    prev_set = {nm.lower().strip() for nm in (exclude_names or []) if nm}

    sarapan_pool = [r for r in recipes if "sarapan" in r.get("slot_cocok", [])]
    utama_pool = [r for r in recipes if "makan_siang" in r.get("slot_cocok", []) or "makan_malam" in r.get("slot_cocok", [])]

    ns, nu = len(sarapan_pool), len(utama_pool)
    n = ns + nu
    if ns < hari or nu < 2 * hari:
        return {"status": "infeasible", "anggaran_minimum": None}

    all_pool = sarapan_pool + utama_pool
    cost = np.array([r["biaya"] for r in all_pool], float)
    pref = np.array([r.get("pref", 2) for r in all_pool], float)
    kcal = np.array([r["kcal"] for r in all_pool], float)
    prot = np.array([r["protein"] for r in all_pool], float)

    ub_strict = np.array([
        0.0 if (
            set(r.get("alergen", [])) & alergi_set
            or r["menit"] > tmax
            or not _tool_compatible(r.get("alat_masak", ["wajan"]), owned_tools, r["menit"])
        ) else 1.0
        for r in all_pool
    ])

    if int(ub_strict[:ns].sum()) >= hari and int(ub_strict[ns:].sum()) >= 2 * hari:
        ub = ub_strict
    else:
        ub = np.array([
            0.0 if (set(r.get("alergen", [])) & alergi_set or r["menit"] > tmax) else 1.0
            for r in all_pool
        ])
        for i, r in enumerate(all_pool):
            if _tool_compatible(r.get("alat_masak", ["wajan"]), owned_tools, r["menit"]):
                pref[i] += 15.0
            elif owned_tools and (set(r.get("alat_masak", [])) & owned_tools):
                pref[i] += 7.0

    if int(ub[:ns].sum()) < hari or int(ub[ns:].sum()) < 2 * hari:
        return {"status": "infeasible", "anggaran_minimum": None}

    # Mode Acak Jadwal: variasi skor preferensi secara acak + kurangi skor menu sebelumnya
    py_rng = None
    if shuffle:
        np_rng = np.random.default_rng(seed)
        py_rng = random.Random(seed)
        pref = pref + np_rng.uniform(-4.0, 14.0, size=n)
        if prev_set:
            for i, r in enumerate(all_pool):
                if r["nama"].lower().strip() in prev_set:
                    pref[i] -= 8.5

    is_sarapan = np.array([1.0 if i < ns else 0.0 for i in range(n)])
    is_utama = np.array([0.0 if i < ns else 1.0 for i in range(n)])

    same_name_rows = []
    name_to_idxs = {}
    for i, r in enumerate(all_pool):
        name_to_idxs.setdefault(r["nama"], []).append(i)
    for idxs in name_to_idxs.values():
        if len(idxs) > 1:
            row = np.zeros(n)
            for idx in idxs:
                row[idx] = 1.0
            same_name_rows.append(row)

    def run(c_vec, limit, relax_variety=False):
        A, lo, hi = [], [], []
        A.append(is_sarapan); lo.append(hari); hi.append(hari)
        A.append(is_utama);   lo.append(2 * hari); hi.append(2 * hari)
        A.append(cost);       lo.append(-np.inf); hi.append(limit)
        A.append(kcal);       lo.append(1100 * hari); hi.append(2100 * hari)
        A.append(prot);       lo.append(55 * hari);   hi.append(np.inf)
        for row in same_name_rows:
            A.append(row); lo.append(-np.inf); hi.append(1.0)

        max_utama_prot = math.ceil((2 * hari) / 2.2) if relax_variety else math.ceil((2 * hari) / 3.0)
        max_sarapan_prot = math.ceil(hari / 2.0) if relax_variety else math.ceil(hari / 2.5)
        for g in {r["protein_utama"] for r in utama_pool}:
            A.append(np.array([1.0 if (i >= ns and all_pool[i]["protein_utama"] == g) else 0.0 for i in range(n)]))
            lo.append(-np.inf); hi.append(max_utama_prot)
        for g in {r["protein_utama"] for r in sarapan_pool}:
            A.append(np.array([1.0 if (i < ns and all_pool[i]["protein_utama"] == g) else 0.0 for i in range(n)]))
            lo.append(-np.inf); hi.append(max_sarapan_prot)

        return milp(
            c_vec,
            constraints=LinearConstraint(np.array(A), lo, hi),
            integrality=np.ones(n),
            bounds=Bounds(np.zeros(n), ub),
        )

    c_obj = -pref * 120.0 + cost / 500.0
    res = run(c_obj, budget, relax_variety=False)
    if not res.success:
        res = run(c_obj, budget, relax_variety=True)

    if res.success:
        sel_s = [sarapan_pool[i] for i in range(ns) if round(res.x[i]) == 1]
        sel_u = [utama_pool[i - ns] for i in range(ns, n) if round(res.x[i]) == 1]
        schedule = _arrange_calendar(sel_s, sel_u, hari, rng=py_rng)
        flat_menu = [day["slots"][sk] for day in schedule for sk in ("sarapan", "makan_siang", "makan_malam")]
        return {"status": "optimal", "schedule": schedule, "menu": flat_menu}

    res_min = run(cost, np.inf, relax_variety=True)
    if res_min.success:
        min_cost = int(round(cost @ np.round(res_min.x)))
        return {"status": "infeasible", "anggaran_minimum": min_cost}
    return {"status": "infeasible", "anggaran_minimum": None}
