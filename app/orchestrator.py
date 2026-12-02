import json
import re
import time
import pathlib
from dotenv import load_dotenv

load_dotenv()

from . import db, policy, rag, prices, optimizer, verifier, shopping, llm

LOG = pathlib.Path(__file__).resolve().parent.parent / "logs"
LOG.mkdir(exist_ok=True)
MAX_RETRY = 2


def audit(event: str, data: dict, actor: str = 'pengguna_utama'):
    """FR-13: Mencatat audit ke SQLite (audit_logs) sekaligus file logs/audit.jsonl."""
    db.record_audit(event, data, actor=actor)
    with open(LOG / "audit.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": round(time.time(), 2), "event": event, **data}, ensure_ascii=False) + "\n")


def read_audit(limit: int = 25):
    return db.get_audit_logs(limit)


def extract_from_text(teks: str, req):
    t = (teks or "").lower()
    porsi = req.porsi
    anggaran = req.anggaran
    hari = req.hari
    tmax = req.tmax
    alergi = {a.lower().strip() for a in req.alergi if a.strip()}
    prefer_protein = []
    mode_hemat = False
    mode_tinggi_protein = False

    m_rb = re.search(r"(\d+)\s*(?:ribu|rb|k)\b", t)
    m_rp = re.search(r"(?:rp\.?\s*)(\d[\d\.]{4,})", t)
    if m_rb:
        anggaran = int(m_rb.group(1)) * 1000
    elif m_rp:
        anggaran = int(m_rp.group(1).replace(".", ""))

    m_hari = re.search(r"([3-7])\s*hari", t)
    if m_hari:
        hari = int(m_hari.group(1))
    elif "seminggu" in t:
        hari = 7

    m_porsi = re.search(r"([1-6])\s*(?:orang|porsi|org)", t)
    if m_porsi:
        porsi = int(m_porsi.group(1))

    m_menit = re.search(r"(\d{2})\s*(?:menit|mnt)", t)
    if m_menit:
        tmax = max(15, min(60, int(m_menit.group(1))))
    elif any(k in t for k in ["cepat", "simpel", "praktis", "kilat", "singkat"]):
        tmax = min(tmax, 25)

    for kata in ["udang", "telur", "ikan", "kacang"]:
        if re.search(rf"(?:alergi|tanpa|bebas|tidak\s+makan|ga\s+makan|gak\s+makan|anti|jangan\s+pakai)\s+{kata}", t):
            alergi.add(kata)

    for prot in ["ayam", "tempe", "tahu", "ikan", "telur", "sapi", "udang", "nabati"]:
        if prot in t and prot not in alergi:
            if not re.search(rf"(?:alergi|tanpa|bebas|tidak\s+makan|ga\s+makan|gak\s+makan|anti|jangan\s+pakai)\s+{prot}", t):
                prefer_protein.append(prot)

    if any(k in t for k in ["hemat", "murah", "irit", "ekonomis", "anak kos"]):
        mode_hemat = True
    if any(k in t for k in ["tinggi protein", "protein tinggi", "gym", "otot", "sehat"]):
        mode_tinggi_protein = True

    return porsi, anggaran, hari, sorted(alergi), tmax, prefer_protein, mode_hemat, mode_tinggi_protein


def _is_qa_heuristic(teks: str) -> bool:
    t = (teks or "").lower().strip()
    qa_triggers = [
        "kenapa", "mengapa", "apa itu", "gimana", "bagaimana", "tips",
        "pengganti", "substitusi", "rekomendasi resep", "cari resep",
        "bolehkah", "berapa kalori", "berapa protein", "halo", "hai", "terima kasih"
    ]
    plan_triggers = [
        "buat", "bikin", "rencana", "jadwal", "menu", "anggaran", "budget",
        "ribu", "rb", "hari", "porsi", "orang", "alergi", "tanpa", "ganti", "ubah"
    ]
    if any(k in t for k in qa_triggers) and not any(k in t for k in ["anggaran", "budget", "ribu", "rb", "hari", "buatkan", "buat menu", "bikin menu", "jadwal"]):
        return True
    if not any(k in t for k in plan_triggers) and len(t) > 0:
        return True
    return False


def _format_meal(r: dict) -> dict:
    return {
        "recipe_id": r.get("recipe_id", ""),
        "nama": r["nama"],
        "slot": r.get("slot", "makan_siang"),
        "biaya": r["biaya"],
        "menit": r["menit"],
        "kcal": r["kcal"],
        "protein": r["protein"],
        "protein_utama": r.get("protein_utama", "umum"),
        "bahan": r.get("bahan", []),
        "langkah": r.get("langkah", []),
        "alat_masak": r.get("alat_masak", ["wajan"]),
        "gambar": r.get("gambar", rag.DEFAULT_IMG.get(r.get("protein_utama", "ayam"), rag.DEFAULT_IMG["ayam"])),
        "sumber_resep": r.get("sumber_resep", "Koleksi SIMENU"),
        "harga": r.get("label_harga", "Panel Harga Bapanas / Pasar"),
        "swapped": bool(r.get("swapped", False)),
    }


def _format_schedule(schedule: list[dict]) -> list[dict]:
    out = []
    for day in schedule:
        out.append({
            "day_index": day["day_index"],
            "day_name": day["day_name"],
            "total_biaya": day["total_biaya"],
            "total_kcal": day["total_kcal"],
            "total_protein": day["total_protein"],
            "slots": {
                "sarapan": _format_meal(day["slots"]["sarapan"]),
                "makan_siang": _format_meal(day["slots"]["makan_siang"]),
                "makan_malam": _format_meal(day["slots"]["makan_malam"]),
            },
        })
    return out


def handle(req, llm_parsed: dict | None = None, user_id: str = 'user_default'):
    """Alur Agen 7 Tahap sesuai Gambar 2 Proposal (Kalender 3 Slot/Hari + SQLite Persistence)."""
    t0 = time.time()
    llm_info = llm.get_status(req.llm_provider)
    stages = []

    # Tahap 1: Observe & Policy Guardrail
    risk = policy.assess(req.teks)
    if risk["blocked"]:
        stages.append({"tahap": "1. Observe & Policy Guardrail", "status": "blocked", "detail": f"Diblokir ({risk['kategori']}): {risk['pesan']}"})
        audit("eskalasi_guardrail", {"kategori": risk["kategori"], "alasan": risk["pesan"]})
        return {
            "status": "escalate",
            "kategori": risk["kategori"],
            "pesan": risk["pesan"],
            "pipeline_stages": stages,
            "agent_trace": [f"{s['tahap']} — {s['detail']}" for s in stages],
            "llm_info": llm_info,
        }
    stages.append({"tahap": "1. Observe & Policy Guardrail", "status": "ok", "detail": "Lolos filter keselamatan (bebas medis klinis, diet ekstrem & prompt injection)"})

    # Tahap 2: NLU & Ekstraksi Batasan Terstruktur
    porsi, anggaran, hari, alergi, tmax, prefer_protein, mode_hemat, mode_tinggi_protein = extract_from_text(req.teks, req)
    if llm_parsed:
        if isinstance(llm_parsed.get("anggaran"), int) and llm_parsed["anggaran"] >= 50000:
            anggaran = llm_parsed["anggaran"]
        if isinstance(llm_parsed.get("hari"), int) and 3 <= llm_parsed["hari"] <= 7:
            hari = llm_parsed["hari"]
        if isinstance(llm_parsed.get("porsi"), int) and 1 <= llm_parsed["porsi"] <= 6:
            porsi = llm_parsed["porsi"]
        if isinstance(llm_parsed.get("tmax"), int) and 15 <= llm_parsed["tmax"] <= 60:
            tmax = llm_parsed["tmax"]
        alergi = sorted(set(alergi) | {str(a).lower() for a in (llm_parsed.get("alergi_tambah") or [])})
        prefer_protein = list(dict.fromkeys(
            prefer_protein + [str(p).lower() for p in (llm_parsed.get("prefer_protein") or []) if str(p).lower() not in alergi]
        ))
        mode_hemat = mode_hemat or bool(llm_parsed.get("mode_hemat"))
        mode_tinggi_protein = mode_tinggi_protein or bool(llm_parsed.get("mode_tinggi_protein"))

    if "simpel" in (req.tujuan or "").lower():
        tmax = min(tmax, 25)
    if "hemat" in (req.tujuan or "").lower():
        mode_hemat = True
    if "protein" in (req.tujuan or "").lower():
        mode_tinggi_protein = True

    stages.append({
        "tahap": "2. NLU & Ekstraksi Batasan",
        "status": "ok",
        "detail": f"{hari} hari x 3 slot ({hari*3} menu), {porsi} porsi, budget Rp{anggaran:,}, alergi={alergi or 'tidak ada'}, max {tmax} mnt, alat={req.alat_masak or 'lengkap'}",
    })

    # Simpan profil terbaru & pantry ke SQLite
    db.save_profile({
        "porsi": porsi, "anggaran": anggaran, "hari": hari, "alergi": alergi,
        "tmax": tmax, "toko": req.toko, "alat_masak": req.alat_masak or ["wajan", "panci", "ulekan"],
        "tujuan": req.tujuan,
    }, user_id=user_id)
    if req.pantry:
        db.set_pantry(req.pantry, user_id=user_id)

    # Tahap 3: RAG Retrieval & Price Tool Adapter
    raw_recipes = rag.load_recipes(user_id)
    recipes = prices.attach_costs(raw_recipes, porsi)
    rag_evidence = []
    if req.teks and req.teks.strip():
        retriever = rag.Retriever(raw_recipes)
        rag_evidence = retriever.search(req.teks, alergi=alergi, k=10)
        hit_scores = {h["nama"]: h["skor"] for h in rag_evidence}
        for r in recipes:
            boost = hit_scores.get(r["nama"], 0) * 12.0
            if r["protein_utama"] in prefer_protein:
                boost += 8.0
            if mode_hemat:
                boost += max(0.0, (25000 - r["biaya"]) / 2500.0)
            if mode_tinggi_protein and r["protein"] >= 26:
                boost += 6.0
            r["pref"] = r.get("pref", 2) + boost
    else:
        for r in recipes:
            if mode_hemat:
                r["pref"] = r.get("pref", 2) + max(0.0, (25000 - r["biaya"]) / 2500.0)
            if mode_tinggi_protein and r["protein"] >= 26:
                r["pref"] = r.get("pref", 2) + 6.0

    stages.append({
        "tahap": "3. RAG Engine & Price Tool",
        "status": "ok",
        "detail": f"Memuat {len(recipes)} resep dari SQLite & menghitung harga pasar bertimestamp ({porsi} porsi)",
    })

    # Tahap 4 & 5: ILP Solver (3 Slot/Hari) + Verifier Deterministik (Retry Loop)
    schedule, flat_menu, v = None, None, None
    for attempt in range(MAX_RETRY + 1):
        hasil = optimizer.solve_weekly_3slot(
            recipes, anggaran, hari, alergi, tmax,
            alat_masak=req.alat_masak,
            shuffle=bool(getattr(req, 'shuffle', False)),
            seed=getattr(req, 'seed', None),
            exclude_names=getattr(req, 'exclude_names', None),
        )
        if hasil["status"] == "infeasible":
            min_b = hasil["anggaran_minimum"]
            stages.append({
                "tahap": "4. ILP Solver (SciPy HiGHS)",
                "status": "warn",
                "detail": f"INFEASIBLE pada anggaran Rp{anggaran:,}. Batas minimum yang layak dihitung: Rp{min_b or 0:,}",
            })
            audit("infeasible", {"anggaran": anggaran, "min": min_b, "hari": hari})
            saran = (
                f"Anggaran Rp{anggaran:,} belum mencukupi untuk jadwal lengkap {hari} hari x 3 slot ({hari*3} kali masak, {porsi} porsi). "
                f"Anggaran minimum yang layak secara matematis adalah Rp{min_b:,}. Kamu bisa menaikkan anggaran atau mengurangi jumlah hari."
                if min_b
                else f"Kombinasi filter (alat masak, batas waktu ≤ {tmax} mnt & alergi) terlalu ketat untuk {hari} hari."
            )
            return {
                "status": "infeasible",
                "anggaran_minimum": min_b,
                "applied": {
                    "porsi": porsi, "anggaran": anggaran, "hari": hari,
                    "alergi": alergi, "tmax": tmax, "alat_masak": req.alat_masak,
                    "prefer_protein": prefer_protein,
                },
                "pesan": saran,
                "pipeline_stages": stages,
                "agent_trace": [f"{s['tahap']} — {s['detail']}" for s in stages],
                "llm_info": llm_info,
            }

        schedule = hasil["schedule"]
        flat_menu = hasil["menu"]
        v = verifier.check_weekly(schedule, anggaran, hari, alergi, tmax)
        if v["ok"]:
            stages.append({
                "tahap": "4. ILP Optimizer (3 Slot/Hari)",
                "status": "ok",
                "detail": f"Solusi optimal ditemukan (percobaan #{attempt+1}): {v['total_slot']} slot unik dengan total Rp{v['total']:,}",
            })
            stages.append({
                "tahap": "5. Verifier Deterministik",
                "status": "ok",
                "detail": f"LOLOS 100%: Biaya ≤ Rp{anggaran:,}, 0 alergen, {v['kcal_rata']} kkal/hari & {v['protein_rata']}g protein/hari",
            })
            break
        stages.append({"tahap": f"5. Verifier (#{attempt+1})", "status": "warn", "detail": "; ".join(v["errors"])})

    if not v or not v["ok"]:
        audit("verifier_gagal", {"errors": v["errors"] if v else ["unknown"]})
        return {
            "status": "escalate",
            "pesan": "Jadwal gagal verifikasi: " + "; ".join(v["errors"]),
            "pipeline_stages": stages,
            "agent_trace": [f"{s['tahap']} — {s['detail']}" for s in stages],
            "llm_info": llm_info,
        }

    # Tahap 6: LLM Grounded Explanation & Shopping Aggregation
    label = sorted({r["label_harga"] for r in flat_menu})
    konteks = f"Tujuan: {req.tujuan} | Alat: {', '.join(req.alat_masak) if req.alat_masak else 'lengkap'} | Catatan: {req.teks}"
    penjelasan = llm.explain(schedule, v, anggaran, label, user_note=konteks, preferred=req.llm_provider)
    shop_items = shopping.build(flat_menu, porsi, req.pantry)
    formatted_sched = _format_schedule(schedule)

    elapsed = round(time.time() - t0, 2)
    stages.append({
        "tahap": "6. LLM Grounding & Daftar Belanja",
        "status": "ok",
        "detail": f"Penjelasan oleh {llm_info['label']} + agregasi {len(shop_items)} bahan belanja",
    })

    # Tahap 7: Persistensi Database SQLite & Audit Log
    plan_id = db.save_meal_plan(
        {"hari": hari, "porsi": porsi, "anggaran": anggaran, "verifier": v, "penjelasan": penjelasan, "agent_trace": [f"{s['tahap']} — {s['detail']}" for s in stages]},
        formatted_sched,
        shop_items,
        user_id=user_id,
    )
    stages.append({
        "tahap": "7. Database SQLite & Audit Log",
        "status": "ok",
        "detail": f"Tersimpan permanen ke data/simenu.db (ID: {plan_id}) dalam {elapsed} detik",
    })
    audit("rencana_3slot_ok", {"plan_id": plan_id, "total": v["total"], "hari": hari, "slot": v["total_slot"], "porsi": porsi, "llm": llm_info["provider"], "sec": elapsed})

    return {
        "status": "ok",
        "intent": "plan",
        "plan_id": plan_id,
        "applied": {
            "porsi": porsi, "anggaran": anggaran, "hari": hari,
            "alergi": alergi, "tmax": tmax, "alat_masak": req.alat_masak,
            "prefer_protein": prefer_protein, "toko": req.toko,
        },
        "schedule": formatted_sched,
        "verifier": v,
        "rag_evidence": rag_evidence[:4],
        "penjelasan": penjelasan,
        "daftar_belanja": shop_items,
        "pengingat": "Selalu periksa label kemasan bahan makanan untuk memastikan bebas alergen (RB-02).",
        "pipeline_stages": stages,
        "agent_trace": [f"{s['tahap']} — {s['detail']}" for s in stages],
        "llm_info": llm_info,
        "latency_sec": elapsed,
    }


def swap_slot(req, user_id: str = 'user_default'):
    """FR-07 / UC-02: Tukar 1 slot spesifik (misal Selasa - Makan Siang) tetap patuh budget, alergen, alat & gizi."""
    t0 = time.time()
    schedule = [dict(d) for d in req.current_schedule]
    if not schedule or req.day_index >= len(schedule):
        return {"status": "infeasible", "pesan": "Jadwal aktif tidak ditemukan untuk ditukar."}

    target_day = schedule[req.day_index]
    old_meal = target_day["slots"].get(req.slot)
    if not old_meal:
        return {"status": "infeasible", "pesan": "Slot makan tidak valid."}

    alergi_set = {a.lower().strip() for a in req.alergi}
    owned_tools = {t.lower().strip() for t in (req.alat_masak or []) if t.strip()}

    # Kumpulkan nama resep lain yang sedang dipakai agar tidak duplikat
    used_names = set()
    other_cost = 0
    for d_idx, day in enumerate(schedule):
        for sk in ("sarapan", "makan_siang", "makan_malam"):
            m = day["slots"].get(sk)
            if not m:
                continue
            if d_idx == req.day_index and sk == req.slot:
                continue
            used_names.add(m["nama"])
            other_cost += m["biaya"]

    sisa_budget = req.anggaran - other_cost
    recipes = prices.attach_costs(rag.load_recipes(user_id), req.porsi)

    kandidat = []
    for r in recipes:
        if r["nama"] == old_meal["nama"] or r["nama"] in used_names:
            continue
        if req.slot == "sarapan" and "sarapan" not in r.get("slot_cocok", []):
            continue
        if req.slot != "sarapan" and not ({"makan_siang", "makan_malam"} & set(r.get("slot_cocok", []))):
            continue
        if set(r.get("alergen", [])) & alergi_set:
            continue
        if r["menit"] > req.tmax:
            continue
        if not optimizer._tool_compatible(r.get("alat_masak", ["wajan"]), owned_tools, r["menit"]):
            continue
        if r["biaya"] > sisa_budget:
            continue
        kandidat.append(r)

    if not kandidat:
        return {"status": "infeasible", "pesan": f"Tidak ada pengganti lain untuk slot {req.slot.replace('_', ' ')} yang muat dalam sisa anggaran."}

    # Prioritaskan protein berbeda dari menu lama dan pref tinggi
    kandidat.sort(key=lambda r: (r["protein_utama"] != old_meal["protein_utama"], r.get("pref", 2), -abs(r["biaya"] - old_meal["biaya"])), reverse=True)
    new_meal = _format_meal(kandidat[0])
    new_meal["slot"] = req.slot
    new_meal["swapped"] = True

    # Pastikan tiap item di schedule punya label_harga agar verifier lolos
    for day in schedule:
        for sk in ("sarapan", "makan_siang", "makan_malam"):
            m = day["slots"][sk]
            m.setdefault("label_harga", m.get("harga", "Panel Harga Bapanas / Pasar"))

    new_meal["label_harga"] = new_meal["harga"]
    target_day["slots"][req.slot] = new_meal
    target_day["total_biaya"] = sum(target_day["slots"][sk]["biaya"] for sk in ("sarapan", "makan_siang", "makan_malam"))
    target_day["total_kcal"] = sum(target_day["slots"][sk]["kcal"] for sk in ("sarapan", "makan_siang", "makan_malam"))
    target_day["total_protein"] = sum(target_day["slots"][sk]["protein"] for sk in ("sarapan", "makan_siang", "makan_malam"))

    v = verifier.check_weekly(schedule, req.anggaran, len(schedule), req.alergi, req.tmax)
    if not v["ok"]:
        return {"status": "escalate", "pesan": "Menu pengganti gagal verifikasi: " + "; ".join(v["errors"])}

    flat_menu = [day["slots"][sk] for day in schedule for sk in ("sarapan", "makan_siang", "makan_malam")]
    shop_items = shopping.build(flat_menu, req.porsi, req.pantry)
    elapsed = round(time.time() - t0, 2)
    db.save_meal_plan(
        {"hari": len(schedule), "porsi": req.porsi, "anggaran": req.anggaran, "verifier": v,
         "penjelasan": f"Menu {target_day['day_name']} ({req.slot.replace('_', ' ')}) telah ditukar menjadi {new_meal['nama']}. Total estimasi Rp{v['total']:,}.".replace(",", ".")},
        schedule, shop_items, user_id=user_id,
    )
    audit("swap_slot_ok", {"hari": target_day["day_name"], "slot": req.slot, "lama": old_meal["nama"], "baru": new_meal["nama"], "total": v["total"], "sec": elapsed}, actor=user_id)

    return {
        "status": "ok",
        "swapped_info": {"day_name": target_day["day_name"], "slot": req.slot, "old": old_meal["nama"], "new": new_meal["nama"]},
        "schedule": schedule,
        "verifier": v,
        "daftar_belanja": shop_items,
        "pengingat": "Selalu periksa label kemasan bahan makanan untuk memastikan bebas alergen (RB-02).",
        "latency_sec": elapsed,
    }


def chat(req, user_id: str = 'user_default'):
    t0 = time.time()
    llm_info = llm.get_status(req.llm_provider)
    db.save_message("user", req.pesan, session_id=user_id)

    risk = policy.assess(req.pesan)
    if risk["blocked"]:
        stages = [{"tahap": "1. Policy Guardrail", "status": "blocked", "detail": f"Diblokir ({risk['kategori']})"}]
        audit("eskalasi_chat", {"kategori": risk["kategori"], "pesan": req.pesan[:80]})
        db.save_message("bot", risk["pesan"], [stages[0]["detail"]], session_id=user_id)
        return {
            "status": "escalate",
            "intent": "blocked",
            "pesan": risk["pesan"],
            "pipeline_stages": stages,
            "agent_trace": [f"{stages[0]['tahap']} — {stages[0]['detail']}"],
            "llm_info": llm_info,
        }

    cur_state = {"porsi": req.porsi, "anggaran": req.anggaran, "hari": req.hari, "alergi": req.alergi, "tmax": req.tmax, "alat_masak": req.alat_masak}
    parsed = llm.parse_intent_and_constraints(req.pesan, cur_state, preferred=req.llm_provider)
    intent = parsed.get("intent") if parsed else ("qa" if _is_qa_heuristic(req.pesan) else "plan")

    if intent == "qa":
        raw_recipes = rag.load_recipes(user_id)
        retriever = rag.Retriever(raw_recipes)
        evidence = retriever.search(req.pesan, alergi=req.alergi, k=5)
        jawaban = llm.answer_qa(req.pesan, evidence, active_schedule=req.active_schedule, preferred=req.llm_provider)
        elapsed = round(time.time() - t0, 2)
        stages = [
            {"tahap": "1. Policy Guardrail", "status": "ok", "detail": "Aman (tidak ada pelanggaran keselamatan)"},
            {"tahap": "2. Klasifikasi Intent", "status": "ok", "detail": f"Tanya-Jawab Resep & Gizi via {llm_info['label']}"},
            {"tahap": "3. RAG Retrieval", "status": "ok", "detail": f"{len(evidence)} resep relevan ditemukan (bebas alergi {req.alergi or 'tidak ada'})"},
            {"tahap": "4. Grounded Response", "status": "ok", "detail": f"Dijawab berdasarkan basis data dalam {elapsed} detik"},
        ]
        trace = [f"{s['tahap']} — {s['detail']}" for s in stages]
        audit("chat_qa", {"q": req.pesan[:80], "llm": llm_info["provider"], "sec": elapsed})
        db.save_message("bot", jawaban, trace, session_id=user_id)
        return {
            "status": "qa",
            "intent": "qa",
            "penjelasan": jawaban,
            "rag_evidence": evidence[:3],
            "pipeline_stages": stages,
            "agent_trace": trace,
            "llm_info": llm_info,
            "latency_sec": elapsed,
        }

    req.teks = req.pesan
    res = handle(req, llm_parsed=parsed, user_id=user_id)
    db.save_message("bot", res.get("penjelasan") or res.get("pesan") or "Jadwal diperbarui.", res.get("agent_trace", []), session_id=user_id)
    return res
