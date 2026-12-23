import pathlib
from fastapi import FastAPI, Query, Header, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from .schemas import (
    RegisterRequest, LoginRequest, GuestRequest,
    PlanRequest, ProfileUpdateRequest, ChatRequest, SwapSlotRequest, DetectToolsRequest,
    RecipeFromPhotoRequest, ShoppingCheckRequest, PantryUpdateRequest, RecipeCreate, RecipeUpdate,
)
from . import db, orchestrator, rag, prices, llm

FRONTEND_DIR = pathlib.Path(__file__).resolve().parent.parent / "frontend"

app = FastAPI(
    title="SIMENU – Perencana Menu Mingguan & Belanja Pintar AI",
    description="Agen Cerdas Perencana Menu Mingguan 3 Slot/Hari Berbasis Multi-LLM, RAG, ILP Solver, Verifier, Auth 3 Sesi, dan SQLite (Kelompok 6 F5A5)",
    version="3.8.0",
)

@app.middleware("http")
async def no_cache_html(request: Request, call_next):
    response = await call_next(request)
    p = request.url.path
    if p == "/" or p.endswith(".html"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response



def _extract_token(x_session_token: str | None, authorization: str | None) -> str | None:
    if x_session_token and x_session_token.strip():
        return x_session_token.strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def _current_user_id(x_session_token: str | None, authorization: str | None) -> str:
    tok = _extract_token(x_session_token, authorization)
    u = db.get_user_by_token(tok)
    return u["user_id"] if u else "user_default"


# ==================== AUTENTIKASI 3 SESI (DAFTAR, LOGIN, TANPA DAFTAR) ====================

@app.post("/api/v1/auth/register")
def auth_register(
    req: RegisterRequest,
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    tok = _extract_token(x_session_token, authorization)
    cur_u = db.get_user_by_token(tok)
    upgrade_uid = cur_u["user_id"] if (cur_u and cur_u.get("is_guest")) else None
    res, err = db.register_user(req.username, req.email, req.password, upgrade_from_user_id=upgrade_uid)
    if err:
        raise HTTPException(status_code=400, detail=err)
    orchestrator.audit("registrasi_akun", {"username": res["user"]["username"], "upgrade_tamu": bool(upgrade_uid)}, actor=res["user"]["user_id"])
    return {"status": "ok", **res}


@app.post("/api/v1/auth/login")
def auth_login(req: LoginRequest):
    res, err = db.login_user(req.identifier, req.password)
    if err:
        raise HTTPException(status_code=401, detail=err)
    orchestrator.audit("login_akun", {"username": res["user"]["username"]}, actor=res["user"]["user_id"])
    return {"status": "ok", **res}


@app.post("/api/v1/auth/guest")
def auth_guest(req: GuestRequest = GuestRequest()):
    res = db.create_guest_session(req.username)
    orchestrator.audit("masuk_tanpa_daftar", {"username": res["user"]["username"]}, actor=res["user"]["user_id"])
    return {"status": "ok", **res}


@app.get("/api/v1/auth/me")
def auth_me(
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    tok = _extract_token(x_session_token, authorization)
    u = db.get_user_by_token(tok)
    if not u:
        return {"authenticated": False, "user": None}
    uid = u["user_id"]
    return {
        "authenticated": True,
        "user": u,
        "profile": db.get_profile(uid),
        "pantry": db.get_pantry(uid),
    }


@app.post("/api/v1/auth/logout")
def auth_logout(
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    tok = _extract_token(x_session_token, authorization)
    u = db.get_user_by_token(tok)
    if u:
        orchestrator.audit("logout", {"username": u["username"]}, actor=u["user_id"])
    db.logout_token(tok)
    return {"status": "ok"}


# ==================== ENDPOINT UTAMA SIMENU ====================

@app.get("/api/v1/health")
def health(provider: str | None = None):
    return {
        "status": "ok",
        "total_resep": len(rag.load_recipes()),
        "llm": llm.get_status(provider),
        "database": db.get_db_stats(),
    }


@app.get("/api/v1/profile")
def get_profile(
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    uid = _current_user_id(x_session_token, authorization)
    return {"profile": db.get_profile(uid), "pantry": db.get_pantry(uid)}


@app.put("/api/v1/profile")
def update_profile(
    req: ProfileUpdateRequest,
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    uid = _current_user_id(x_session_token, authorization)
    db.save_profile(req.model_dump() if hasattr(req, "model_dump") else req.__dict__, user_id=uid)
    orchestrator.audit("profil_diperbarui", {"username": req.username, "anggaran": req.anggaran, "hari": req.hari}, actor=uid)
    return {"status": "ok", "profile": db.get_profile(uid)}


@app.put("/api/v1/pantry")
def update_pantry(
    req: PantryUpdateRequest,
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    uid = _current_user_id(x_session_token, authorization)
    db.set_pantry(req.pantry, user_id=uid)
    orchestrator.audit("pantry_diperbarui", {"items": list(req.pantry.keys())}, actor=uid)
    return {"status": "ok", "pantry": db.get_pantry(uid)}


@app.get("/api/v1/plan/latest")
def get_latest_plan(
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    uid = _current_user_id(x_session_token, authorization)
    latest = db.get_latest_meal_plan(uid)
    if not latest:
        return {"found": False}
    return {"found": True, **latest}


@app.post("/api/v1/plan")
def plan(
    req: PlanRequest,
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    uid = _current_user_id(x_session_token, authorization)
    return orchestrator.handle(req, user_id=uid)


@app.post("/api/v1/plan/swap")
def swap(
    req: SwapSlotRequest,
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    uid = _current_user_id(x_session_token, authorization)
    return orchestrator.swap_slot(req, user_id=uid)


@app.post("/api/v1/chat")
def chat(
    req: ChatRequest,
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    uid = _current_user_id(x_session_token, authorization)
    return orchestrator.chat(req, user_id=uid)


@app.get("/api/v1/messages")
def get_chat_history(
    limit: int = 15,
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    uid = _current_user_id(x_session_token, authorization)
    return {"messages": db.get_messages(limit, session_id=uid)}


@app.post("/api/v1/detect-tools")
def detect_tools(
    req: DetectToolsRequest,
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    uid = _current_user_id(x_session_token, authorization)
    res = llm.detect_kitchen_tools(req.image_base64, req.mime_type, req.filename)
    orchestrator.audit("scan_alat_dapur", {"mode": res["mode"], "alat": res["alat_terdeteksi"]}, actor=uid)
    return res


@app.post("/api/v1/recipes/from-photo")
def recipe_from_photo(
    req: RecipeFromPhotoRequest,
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    uid = _current_user_id(x_session_token, authorization)
    res = llm.generate_recipe_from_photo(req.image_base64, req.mime_type, req.filename)
    orchestrator.audit("scan_foto_resep", {"mode": res.get("mode", "-"), "status": res.get("status", "ok"), "nama": (res.get("recipe") or {}).get("nama", "-")}, actor=uid)
    return res


@app.patch("/api/v1/shopping-list/items/{item_id}")
def check_shopping_item(item_id: int, req: ShoppingCheckRequest):
    db.toggle_shopping_item(item_id, req.checked)
    return {"status": "ok", "item_id": item_id, "checked": req.checked}


@app.get("/api/v1/search")
def search_recipes(
    q: str = Query(..., min_length=1),
    alergi: str = "",
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    uid = _current_user_id(x_session_token, authorization)
    alergi_list = [a.strip() for a in alergi.split(",") if a.strip()]
    retriever = rag.Retriever(rag.load_recipes(uid))
    return {"query": q, "hasil": retriever.search(q, alergi=alergi_list, k=8)}


@app.get("/api/v1/recipes")
def get_recipes(
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    uid = _current_user_id(x_session_token, authorization)
    data = rag.load_recipes(uid)
    return {"total": len(data), "recipes": data}


@app.post("/api/v1/recipes")
def add_user_recipe(
    item: RecipeCreate,
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    uid = _current_user_id(x_session_token, authorization)
    saved = rag.save_user_recipe({
        "nama": item.nama,
        "slot_cocok": item.slot_cocok,
        "cost": item.cost,
        "pref": 3,
        "alergen": [a.lower().strip() for a in item.alergen],
        "menit": item.menit,
        "kcal": item.kcal,
        "protein": item.protein,
        "protein_utama": item.protein_utama.lower().strip(),
        "alat_masak": item.alat_masak,
        "bahan": item.bahan,
        "gambar": item.gambar,
        "langkah": item.langkah,
    }, user_id=uid)
    orchestrator.audit("resep_pribadi_ditambah", {"nama": saved["nama"], "id": saved["recipe_id"]}, actor=uid)
    return {"status": "ok", "recipe": saved}


@app.put("/api/v1/recipes/{recipe_id}")
def edit_recipe(
    recipe_id: str,
    item: RecipeUpdate,
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    uid = _current_user_id(x_session_token, authorization)
    payload = item.model_dump(exclude_none=True) if hasattr(item, "model_dump") else {k: v for k, v in item.__dict__.items() if v is not None}
    updated = db.update_recipe(recipe_id, payload, user_id=uid)
    if not updated:
        raise HTTPException(status_code=404, detail="Resep tidak ditemukan.")
    orchestrator.audit("resep_diedit", {"id": updated["recipe_id"], "nama": updated["nama"]}, actor=uid)
    return {"status": "ok", "recipe": updated}


@app.delete("/api/v1/recipes/{recipe_id}")
def remove_recipe(
    recipe_id: str,
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    uid = _current_user_id(x_session_token, authorization)
    ok, msg = db.delete_recipe(recipe_id, user_id=uid)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    orchestrator.audit("resep_dihapus", {"id": recipe_id}, actor=uid)
    return {"status": "ok", "pesan": msg}


@app.post("/api/v1/favorites/{recipe_id}")
def toggle_fav(
    recipe_id: str,
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    uid = _current_user_id(x_session_token, authorization)
    is_fav = db.toggle_favorite(recipe_id, user_id=uid)
    return {"status": "ok", "recipe_id": recipe_id, "is_favorite": is_fav}


@app.get("/api/v1/prices")
def get_prices(item: str | None = None):
    return {"prices": prices.list_prices(item)}


@app.get("/api/v1/audit")
def get_audit(limit: int = 25):
    return {"logs": orchestrator.read_audit(limit)}


@app.get("/api/v1/db/stats")
def db_stats():
    return db.get_db_stats()


app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
