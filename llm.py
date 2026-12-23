"""
Adapter Multi-AI & Vision SIMENU (Auto-Detect Model Groq + Gemini + Ollama Lokal).
Otomatis membaca daftar model aktif di akun Groq agar tidak pernah kena error 404 model_not_found.
"""
import os
import re
import time
import json
import urllib.request
import urllib.error
from dotenv import load_dotenv

load_dotenv(override=True)

HEADERS_UA = {
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) SIMENU/3.3",
}

_GROQ_MODELS_CACHE = {"ts": 0.0, "models": []}
_NON_CHAT_KEYWORDS = (
    "whisper", "tts", "playai", "orpheus", "guard", "embed", "moderation", "audio", "speech"
)
_VISION_KEYWORDS = (
    "vision", "-vl", "vl-", "maverick", "scout", "llama-4", "llama4", "pixtral", "gemma-3", "multimodal", "omni", "4o", "flash"
)
_TEXT_PRIORITY = (
    "llama-3.3-70b", "llama-4", "qwen", "gpt-oss", "kimi", "llama-3.1-8b", "gemma"
)


def get_status(preferred: str | None = None) -> dict:
    prov = (preferred or os.getenv("LLM_PROVIDER", "")).strip().lower()
    if not prov:
        if os.getenv("GROQ_API_KEY", "").strip():
            prov = "groq"
        elif os.getenv("GEMINI_API_KEY", "").strip():
            prov = "gemini"
        elif os.getenv("OLLAMA_MODEL", "").strip():
            prov = "ollama"
        else:
            prov = "fallback"

    if prov == "groq" and os.getenv("GROQ_API_KEY", "").strip():
        model = os.getenv("GROQ_MODEL", "auto").strip() or "auto"
        return {"provider": "groq", "model": model, "label": "Groq AI (Aktif)", "vision_ready": True}
    if prov == "gemini" and os.getenv("GEMINI_API_KEY", "").strip():
        model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
        return {"provider": "gemini", "model": model, "label": f"Gemini AI ({model})", "vision_ready": True}
    if prov == "ollama" and os.getenv("OLLAMA_MODEL", "").strip():
        model = os.getenv("OLLAMA_MODEL", "qwen2.5vl:3b").strip()
        return {"provider": "ollama", "model": model, "label": f"Ollama Lokal ({model})", "vision_ready": True}
    return {
        "provider": "fallback",
        "model": "lokal",
        "label": "Mode Offline (Isi .env untuk AI)",
        "vision_ready": False,
    }


def list_available_providers() -> list[dict]:
    return [
        {"id": "groq", "nama": "Groq AI (Gratis)", "aktif": bool(os.getenv("GROQ_API_KEY", "").strip()), "vision": True},
        {"id": "gemini", "nama": "Gemini AI (Google)", "aktif": bool(os.getenv("GEMINI_API_KEY", "").strip()), "vision": True},
        {"id": "ollama", "nama": "Ollama Lokal (Tanpa Limit)", "aktif": bool(os.getenv("OLLAMA_MODEL", "").strip()), "vision": True},
    ]



def _format_rupiah_text(text: str) -> str:
    """Memastikan angka Rupiah dari LLM selalu rapi bertitik ribuan (Rp437157 -> Rp437.157)."""
    if not text:
        return text
    def _repl(m):
        prefix = m.group(1)
        num = int(m.group(2))
        return f"{prefix}{num:,}".replace(",", ".")
    return re.sub(r"(Rp\.?\s?)(\d{4,})(?!\.\d)", _repl, text)

def _extract_json(raw: str | None) -> dict | None:
    if not raw:
        return None
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned.strip())
    try:
        return json.loads(cleaned)
    except Exception:
        s, e = cleaned.find("{"), cleaned.rfind("}") + 1
        if s >= 0 and e > s:
            try:
                return json.loads(cleaned[s:e])
            except Exception:
                return None
    return None


def _http_json(url: str, payload: dict | None = None, extra_headers: dict | None = None, timeout: int = 8) -> dict:
    headers = {**HEADERS_UA, **(extra_headers or {})}
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    method = "POST" if payload is not None else "GET"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _fetch_groq_models(key: str) -> list[str]:
    now = time.time()
    if _GROQ_MODELS_CACHE["models"] and (now - _GROQ_MODELS_CACHE["ts"] < 600):
        return _GROQ_MODELS_CACHE["models"]
    try:
        res = _http_json(
            "https://api.groq.com/openai/v1/models",
            payload=None,
            extra_headers={"Authorization": f"Bearer {key}"},
            timeout=15,
        )
        ids = [m["id"] for m in res.get("data", []) if isinstance(m, dict) and m.get("id")]
        chat_ids = [m for m in ids if not any(bad in m.lower() for bad in _NON_CHAT_KEYWORDS)]
        _GROQ_MODELS_CACHE["ts"] = now
        _GROQ_MODELS_CACHE["models"] = chat_ids
        return chat_ids
    except Exception:
        return []


def _pick_groq_candidates(key: str, for_vision: bool) -> list[str]:
    available = _fetch_groq_models(key)
    candidates = []

    env_m = os.getenv("GROQ_VISION_MODEL" if for_vision else "GROQ_MODEL", "").strip()
    if env_m:
        candidates.append(env_m)

    if available:
        if for_vision:
            for kw in _VISION_KEYWORDS:
                for m in available:
                    if kw in m.lower() and m not in candidates:
                        candidates.append(m)
            for kw in _TEXT_PRIORITY:
                for m in available:
                    if kw in m.lower() and m not in candidates:
                        candidates.append(m)
        else:
            for kw in _TEXT_PRIORITY:
                for m in available:
                    if kw in m.lower() and m not in candidates:
                        candidates.append(m)
        for m in available:
            if m not in candidates:
                candidates.append(m)
    else:
        defaults = (
            (
                "meta-llama/llama-4-scout-17b-16e-instruct",
                "meta-llama/llama-4-maverick-17b-128e-instruct",
            )
            if for_vision
            else (
                "llama-3.3-70b-versatile",
                "meta-llama/llama-4-scout-17b-16e-instruct",
                "llama-3.1-8b-instant",
            )
        )
        for m in defaults:
            if m not in candidates:
                candidates.append(m)

    return candidates[:6]


def _call_groq(system_prompt: str, user_text: str, image_data_url: str | None = None,
               temperature: float = 0.2, max_tokens: int = 1500, json_mode: bool = False) -> tuple[str | None, str | None]:
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        return None, "GROQ_API_KEY belum diisi di file .env."

    candidates = _pick_groq_candidates(key, for_vision=bool(image_data_url))
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})

    if image_data_url:
        messages.append({
            "role": "user",
            "content": [
                {"type": "text", "text": user_text},
                {"type": "image_url", "image_url": {"url": image_data_url}},
            ],
        })
    else:
        messages.append({"role": "user", "content": user_text})

    last_err = "Tidak ada model Groq yang berhasil merespons."
    vision_unsupported_count = 0

    for model in candidates:
        modes = [True, False] if json_mode else [False]
        for use_json in modes:
            payload = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
            if use_json:
                payload["response_format"] = {"type": "json_object"}
            try:
                res = _http_json(
                    "https://api.groq.com/openai/v1/chat/completions",
                    payload=payload,
                    extra_headers={"Authorization": f"Bearer {key}"},
                    timeout=45,
                )
                txt = res["choices"][0]["message"]["content"].strip()
                if txt:
                    return txt, None
            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8", errors="ignore")[:300]
                last_err = f"Groq HTTP {e.code} ({model}): {err_body}"
                if e.code in (401, 403):
                    return None, "GROQ_API_KEY tidak valid. Cek ulang kunci dari console.groq.com/keys."
                if e.code in (404, 429):
                    break
                if e.code == 400:
                    low = err_body.lower()
                    if any(k in low for k in ("image", "vision", "multimodal", "content", "type")):
                        vision_unsupported_count += 1
                        break
                    if use_json:
                        continue
                    break
                break
            except Exception as e:
                last_err = f"Groq koneksi error ({model}): {e}"
                break

    if image_data_url and vision_unsupported_count > 0:
        avail = _GROQ_MODELS_CACHE.get("models", [])
        return (
            None,
            "Saat ini akun Groq kamu belum memiliki model Vision (gambar) yang aktif "
            f"(model tersedia: {', '.join(avail[:5])}). "
            "Chat AI tetap berjalan normal di Groq, atau pakai Ollama lokal (qwen2.5vl:3b) untuk scan foto tanpa limit.",
        )
    return None, last_err


def _call_ollama(system_prompt: str, user_text: str, clean_b64: str | None = None,
                 temperature: float = 0.2, json_mode: bool = False) -> tuple[str | None, str | None]:
    base = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    model = os.getenv("OLLAMA_MODEL", "qwen2.5vl:3b").strip()
    if clean_b64 and os.getenv("OLLAMA_VISION_MODEL", "").strip():
        model = os.getenv("OLLAMA_VISION_MODEL").strip()

    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    user_msg = {"role": "user", "content": user_text}
    if clean_b64:
        user_msg["images"] = [clean_b64]
    messages.append(user_msg)

    payload = {"model": model, "stream": False, "options": {"temperature": temperature}, "messages": messages}
    if json_mode:
        payload["format"] = "json"
    try:
        res = _http_json(f"{base}/api/chat", payload=payload, timeout=90)
        txt = res.get("message", {}).get("content", "").strip()
        return (txt, None) if txt else (None, "Ollama mengembalikan respons kosong.")
    except Exception as e:
        return None, f"Gagal terhubung ke Ollama ({base}, model {model}). Detail: {e}"


def _call_gemini(system_prompt: str, user_text: str, clean_b64: str | None = None,
                 mime_type: str = "image/jpeg", temperature: float = 0.2, max_tokens: int = 2048,
                 json_mode: bool = False) -> tuple[str | None, str | None]:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        return None, "GEMINI_API_KEY belum diisi di file .env."

    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    parts = [{"text": user_text}]
    if clean_b64:
        parts.append({"inline_data": {"mime_type": mime_type or "image/jpeg", "data": clean_b64}})

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    cfg = {"temperature": temperature, "maxOutputTokens": max_tokens}
    if json_mode:
        cfg["responseMimeType"] = "application/json"
    if "2.5-flash" in model:
        cfg["thinkingConfig"] = {"thinkingBudget": 0}

    body = {"contents": [{"parts": parts}], "generationConfig": cfg}
    if system_prompt:
        body["system_instruction"] = {"parts": [{"text": system_prompt}]}

    try:
        res = _http_json(url, payload=body, timeout=40)
        cands = res.get("candidates", [])
        if cands:
            out_parts = cands[0].get("content", {}).get("parts", [])
            txt = "".join(p.get("text", "") for p in out_parts if not p.get("thought")).strip()
            if txt:
                return txt, None
        return None, f"Respons kosong dari Gemini ({model})."
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="ignore")[:300]
        if e.code == 403:
            return None, "Project Gemini API ini tidak mendapat kuota gratis (HTTP 403)."
        if e.code == 429:
            return None, "Kuota gratis Gemini sedang penuh (HTTP 429)."
        return None, f"Gemini HTTP {e.code}: {err_body}"
    except Exception as e:
        return None, f"Gemini koneksi error: {e}"


def _invoke_ai(system_prompt: str, user_text: str, image_b64: str | None = None,
               mime_type: str = "image/jpeg", temperature: float = 0.2, max_tokens: int = 1600,
               json_mode: bool = False, preferred: str | None = None) -> tuple[str | None, str | None]:
    st = get_status(preferred)
    prov = st["provider"]
    if prov == "fallback":
        return None, "Belum ada API key AI yang aktif di file .env."

    clean_b64 = image_b64.split(",")[-1].strip() if image_b64 else None
    data_url = f"data:{mime_type or 'image/jpeg'};base64,{clean_b64}" if clean_b64 else None

    if prov == "groq":
        return _call_groq(system_prompt, user_text, data_url, temperature, max_tokens, json_mode)
    if prov == "ollama":
        return _call_ollama(system_prompt, user_text, clean_b64, temperature, json_mode)
    if prov == "gemini":
        return _call_gemini(system_prompt, user_text, clean_b64, mime_type, temperature, max_tokens, json_mode)
    return None, "Provider AI tidak dikenali."


def call_llm(system_prompt: str, user_prompt: str, temperature: float = 0.3, preferred: str | None = None) -> str | None:
    txt, _ = _invoke_ai(system_prompt, user_prompt, temperature=temperature, max_tokens=1024, json_mode=False, preferred=preferred)
    return txt


def parse_intent_and_constraints(pesan: str, current_state: dict, preferred: str | None = None) -> dict | None:
    sys_prompt = (
        "Kamu adalah asisten NLU untuk aplikasi jadwal makan SIMENU. "
        "Kembalikan HANYA 1 objek JSON valid. Format: "
        '{"intent": "plan" atau "qa", "anggaran": int atau null, "hari": int 3-7 atau null, '
        '"porsi": int 1-6 atau null, "tmax": int 15-60 atau null, '
        '"alergi_tambah": list dari ["udang","telur","ikan","kacang"], '
        '"prefer_protein": list dari ["ayam","tempe","tahu","ikan","telur","sapi","udang","nabati"], '
        '"mode_hemat": bool, "mode_tinggi_protein": bool}. '
        "Pilih intent='plan' jika user ingin membuat/mengubah jadwal menu, budget, hari, porsi, atau alergi. "
        "Pilih intent='qa' jika user hanya bertanya seputar resep, pengganti bahan, tips masak, atau gizi."
    )
    raw, _ = _invoke_ai(
        sys_prompt,
        f"Profil: {json.dumps(current_state, ensure_ascii=False)}\nPesan: {pesan}",
        temperature=0.0, max_tokens=512, json_mode=True, preferred=preferred,
    )
    return _extract_json(raw)


def answer_qa(pesan: str, rag_evidence: list, active_schedule: list | None = None, preferred: str | None = None) -> str:
    sys_prompt = (
        "Kamu adalah SIMENU, asisten dapur yang ramah dan simpel untuk keluarga Indonesia. "
        "Jawab dalam bahasa Indonesia santai, singkat (2-3 kalimat), dan mudah dipahami tanpa istilah teknis. "
        "Gunakan fakta resep & harga dari data yang diberikan, jangan mengarang harga. Tulis nominal Rupiah dengan titik ribuan (contoh: Rp25.000)."
    )
    ctx = {"resep_terkait": rag_evidence[:5], "jadwal_aktif": (active_schedule or [])[:3]}
    ans = call_llm(sys_prompt, f"DATA:\n{json.dumps(ctx, ensure_ascii=False)}\n\nPertanyaan: {pesan}", temperature=0.4, preferred=preferred)
    if ans:
        return _format_rupiah_text(ans)

    if rag_evidence:
        top = ", ".join(f"{r['nama']} (Rp{r.get('cost', 15000):,}, {r['menit']} mnt)" for r in rag_evidence[:3])
        return f"Pilihan menu yang cocok dari koleksi SIMENU: {top}. Klik resepnya di tab Koleksi Resep untuk lihat cara masaknya ya!"
    return "Aku bisa bantu atur jadwal makan, cari pengganti bahan hemat, atau hitung belanjaan. Coba ketik kebutuhanmu di sini!"


def _template(schedule, verifier_res, budget, label_harga):
    hari = len(schedule)
    sisa = max(0, budget - verifier_res["total"])
    contoh = ", ".join(day["slots"]["makan_siang"]["nama"] for day in schedule[:3])
    return (
        f"Jadwal {hari} hari (Sarapan, Siang, Malam) sudah siap! Contoh menu: {contoh}. "
        f"Total estimasi Rp{verifier_res['total']:,} dari budget Rp{budget:,} (sisa hemat Rp{sisa:,})."
    )


def explain(schedule, verifier_res, budget, label_harga, user_note: str = "", preferred: str | None = None) -> str:
    fallback = _template(schedule, verifier_res, budget, label_harga)
    sys_prompt = (
        "Kamu adalah SIMENU, asisten dapur rumah tangga yang ramah. "
        "Tulis 2 kalimat singkat dan santai dalam bahasa Indonesia tentang jadwal makan ini "
        "(tanpa istilah teknis seperti ILP/Solver/Verifier). Tulis nominal Rupiah dengan titik ribuan seperti Rp350.000 dan gunakan angka persis dari JSON."
    )
    payload = {
        "total_biaya": verifier_res["total"],
        "anggaran": budget,
        "hemat": max(0, budget - verifier_res["total"]),
        "kalori_harian": verifier_res["kcal_rata"],
        "protein_harian": verifier_res["protein_rata"],
        "contoh_menu": [d["slots"]["makan_siang"]["nama"] for d in schedule[:3]],
    }
    ans = call_llm(sys_prompt, json.dumps(payload, ensure_ascii=False), temperature=0.35, preferred=preferred)
    return _format_rupiah_text(ans) if ans else _format_rupiah_text(fallback)


def _normalize_tools(raw_tools: list | None) -> list[str]:
    valid_tools = ["wajan", "panci", "rice_cooker", "ulekan", "blender", "oven_bakaran", "kukusan"]
    alias_map = {
        "oven": "oven_bakaran",
        "oven_bakaran": "oven_bakaran",
        "bakaran": "oven_bakaran",
        "pemanggang": "oven_bakaran",
        "rice cooker": "rice_cooker",
        "rice_cooker": "rice_cooker",
        "magic com": "rice_cooker",
        "magiccom": "rice_cooker",
        "wajan": "wajan",
        "teflon": "wajan",
        "penggorengan": "wajan",
        "panci": "panci",
        "ulekan": "ulekan",
        "cobek": "ulekan",
        "blender": "blender",
        "kukusan": "kukusan",
        "dandang": "kukusan",
    }
    out = []
    for item in (raw_tools or []):
        key = str(item or "").strip().lower()
        mapped = alias_map.get(key)
        if not mapped:
            for k, v in alias_map.items():
                if k in key:
                    mapped = v
                    break
        if mapped and mapped in valid_tools and mapped not in out:
            out.append(mapped)
    return out


def _guess_tools_from_filename(filename: str) -> list[str]:
    low = (filename or "").lower()
    checks = [
        ("oven_bakaran", ("oven", "bakar", "panggang", "airfryer", "grill")),
        ("wajan", ("wajan", "teflon", "goreng", "pan")),
        ("panci", ("panci", "pot", "rebus", "sup")),
        ("rice_cooker", ("rice", "magic", "penanak")),
        ("blender", ("blender", "juicer", "chopper")),
        ("ulekan", ("ulek", "cobek")),
        ("kukusan", ("kukus", "steamer", "dandang")),
    ]
    found = [tid for tid, kws in checks if any(kw in low for kw in kws)]
    return found


def detect_kitchen_tools(image_b64: str, mime_type: str = "image/jpeg", filename: str = "", preferred: str | None = None) -> dict:
    prompt = (
        "Lihat foto peralatan dapur ini dengan teliti. Kenali alat masak yang terlihat "
        "(misalnya oven, wajan, panci, rice cooker, blender, ulekan, kukusan). "
        "Kembalikan HANYA 1 objek JSON valid dengan format: "
        '{"alat_terdeteksi": list dari ["wajan","panci","rice_cooker","ulekan","blender","oven_bakaran","kukusan"], '
        '"ringkasan": "1 kalimat santai bahasa Indonesia menyebutkan alat yang terlihat di foto"}.'
    )
    st = get_status(preferred)
    raw, err = _invoke_ai("", prompt, image_b64=image_b64, mime_type=mime_type, temperature=0.1, max_tokens=600, json_mode=True, preferred=preferred)
    parsed = _extract_json(raw)
    if parsed:
        tools = _normalize_tools(parsed.get("alat_terdeteksi"))
        if not tools and parsed.get("ringkasan"):
            tools = _normalize_tools([parsed.get("ringkasan")])
        return {
            "status": "ok",
            "mode": st["label"],
            "alat_terdeteksi": tools or ["wajan", "panci"],
            "ringkasan": parsed.get("ringkasan", "Alat dapur berhasil dikenali dari foto!"),
        }

    # Fallback aman saat offline / API key belum aktif / model vision tidak tersedia
    guessed = _guess_tools_from_filename(filename) or ["wajan", "panci", "ulekan"]
    hint = (err or "mode cepat lokal").strip()
    return {
        "status": "ok",
        "mode": f"{st['label']} (Fallback Cepat)",
        "fallback": True,
        "alat_terdeteksi": guessed,
        "ringkasan": (
            f"Menandai alat awal: {', '.join(t.replace('_', ' ') for t in guessed)}. "
            f"Silakan sesuaikan chip alat di bawah ({hint})."
        ),
    }


def _normalize_ingredients(raw_bahan) -> list[dict]:
    out = []
    for b in (raw_bahan or []):
        if isinstance(b, dict) and b.get("nama"):
            try:
                qty = float(b.get("qty", 1))
                qty = int(qty) if qty.is_integer() else round(qty, 1)
            except Exception:
                qty = 1
            out.append({
                "nama": str(b.get("nama")).strip()[:60],
                "qty": qty,
                "unit": str(b.get("unit") or "secukupnya").strip()[:20],
            })
        elif isinstance(b, str) and b.strip():
            out.append({"nama": b.strip()[:60], "qty": 1, "unit": "secukupnya"})
    return out


_NON_FOOD_HINTS = (
    "bukan makanan", "tidak ada makanan", "tidak terdeteksi", "not food", "no food",
    "non-food", "non food", "wajah", "selfie", "manusia", "orang", "ruangan",
    "meja kosong", "kamar", "laptop", "handphone", "ponsel", "dokumen", "kertas",
    "hewan peliharaan", "kucing", "anjing", "alat dapur kosong",
)


def _parse_bool_flag(val, default: bool = True) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ("false", "0", "no", "tidak", "bukan", "none", "null"):
            return False
        if low in ("true", "1", "yes", "ya", "benar"):
            return True
    return default


def generate_recipe_from_photo(image_b64: str, mime_type: str = "image/jpeg", filename: str = "") -> dict:
    prompt = (
        "Kamu adalah asisten Vision & koki pintar Indonesia di aplikasi SIMENU. "
        "LANGKAH 1 (WAJIB, SANGAT KETAT): Periksa terlebih dahulu apakah foto ini BENAR-BENAR menampilkan makanan, masakan, minuman, atau bahan masakan yang bisa diolah "
        "(seperti nasi, lauk, sayur, buah, daging, ikan, telur, tempe, tahu, kue, roti, mie, bumbu dapur). "
        "Jika foto BUKAN makanan atau bahan masakan (misalnya foto orang/wajah/selfie, tangan, ruangan, plafon, kursi, meja kosong, elektronik, dokumen, kendaraan, hewan, alat masak kosong, atau foto buram/gelap sehingga tidak terlihat makanan), "
        "DILARANG KERAS mengarang resep! Kembalikan HANYA JSON ini: "
        '{"is_food": false, "objek_terlihat": "sebutkan singkat objek utama pada gambar dalam bahasa Indonesia", '
        '"alasan": "Tidak ada makanan atau bahan masakan yang terdeteksi dari foto ini."}. '
        "LANGKAH 2: HANYA jika foto benar-benar berisi makanan atau bahan masakan yang terlihat jelas (is_food = true), "
        "amati dengan SANGAT TELITI dan buatkan resep rumahan Indonesia yang SESUAI PERSIS dengan makanan di foto untuk 2 porsi. "
        "JANGAN menebak ayam jika yang terlihat di foto adalah tempe, tahu, telur, ikan, atau sayur! "
        "Kembalikan HANYA 1 objek JSON valid dengan format persis ini: "
        '{"is_food": true, "objek_terlihat": "nama singkat makanan di foto", '
        '"nama": "Nama Masakan sesuai foto (maks 45 huruf)", '
        '"slot_cocok": ["sarapan"] atau ["makan_siang", "makan_malam"], '
        '"protein_utama": salah satu dari ["ayam","tempe","tahu","ikan","telur","sapi","udang","nabati"], '
        '"menit": angka 5-60, "kcal": angka 150-750, "protein": angka 8-45, "cost": angka estimasi rupiah 2 porsi yang realistis (misal tempe goreng Rp8000-12000), '
        '"alergen": list dari ["udang","telur","ikan","kacang"] (kosong [] jika tidak ada), '
        '"alat_masak": list dari ["wajan","panci","ulekan","rice_cooker","blender","oven_bakaran","kukusan"], '
        '"bahan": [{"nama": "nama bahan asli sesuai foto", "qty": angka, "unit": "g/ml/butir/ikat/siung/sdm"}], '
        '"langkah": ["Langkah 1 singkat", "Langkah 2 singkat", "Langkah 3 singkat", "Langkah 4 singkat"]}.'
    )
    st = get_status()
    raw, err = _invoke_ai("", prompt, image_b64=image_b64, mime_type=mime_type, temperature=0.1, max_tokens=1600, json_mode=True)
    d = _extract_json(raw)

    if d:
        is_food = _parse_bool_flag(d.get("is_food"), default=True)
        nama_raw = str(d.get("nama") or "").strip()
        objek_terlihat = str(d.get("objek_terlihat") or "").strip()
        alasan = str(d.get("alasan") or "").strip()
        nama_low = nama_raw.lower()

        if (not is_food) or (not nama_raw) or any(h in nama_low for h in _NON_FOOD_HINTS):
            detail_obj = f" (Objek utama pada gambar adalah {objek_terlihat})." if objek_terlihat else ""
            pesan = (
                alasan
                if (alasan and objek_terlihat and objek_terlihat.lower() in alasan.lower())
                else f"Tidak ada makanan atau bahan masakan yang terdeteksi dari foto ini.{detail_obj} Silakan arahkan kamera ke makanan/bahan masakan yang jelas lalu coba lagi."
            )
            return {
                "status": "not_food",
                "is_food": False,
                "mode": st["label"],
                "objek_terlihat": objek_terlihat,
                "pesan": pesan,
                "recipe": None,
            }

        bahan_norm = _normalize_ingredients(d.get("bahan"))
        if not bahan_norm:
            detail_obj = f" (Objek utama pada gambar adalah {objek_terlihat})." if objek_terlihat else ""
            return {
                "status": "not_food",
                "is_food": False,
                "mode": st["label"],
                "objek_terlihat": objek_terlihat,
                "pesan": f"Tidak ada makanan atau bahan masakan yang terdeteksi dari foto ini.{detail_obj} Silakan foto makanan/bahan masakan lebih jelas lalu coba lagi.",
                "recipe": None,
            }

        valid_prot = {"ayam", "tempe", "tahu", "ikan", "telur", "sapi", "udang", "nabati"}
        prot = str(d.get("protein_utama", "nabati")).lower()
        if prot not in valid_prot:
            prot = "nabati"
        kcal_val = d.get("kcal", d.get("kkal", 350))
        return {
            "status": "ok",
            "is_food": True,
            "mode": st["label"],
            "objek_terlihat": objek_terlihat or nama_raw[:55],
            "recipe": {
                "nama": nama_raw[:55],
                "slot_cocok": d.get("slot_cocok") or ["makan_siang", "makan_malam"],
                "protein_utama": prot,
                "menit": max(5, min(90, int(d.get("menit", 20)))),
                "kcal": max(120, min(900, int(kcal_val))),
                "protein": max(5, min(80, int(d.get("protein", 18)))),
                "cost": max(4000, min(150000, int(d.get("cost", 12000)))),
                "alergen": [a for a in (d.get("alergen") or []) if a in ("udang", "telur", "ikan", "kacang")],
                "alat_masak": _normalize_tools(d.get("alat_masak")) or ["wajan"],
                "bahan": bahan_norm,
                "langkah": d.get("langkah") or ["Siapkan bahan.", "Masak hingga matang dan sajikan."],
            },
        }

    # Jika AI Vision gagal/offline, JANGAN mengarang resep makanan palsu
    return {
        "status": "error",
        "is_food": False,
        "mode": st["label"],
        "fallback": True,
        "pesan": err or "AI Vision belum berhasil mengenali foto ini. Pastikan koneksi/API AI Vision aktif dan foto menampilkan makanan yang jelas, lalu coba lagi.",
        "recipe": None,
    }
