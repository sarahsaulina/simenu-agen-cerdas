from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from . import db

DEFAULT_IMG = {
    "ayam": "https://images.unsplash.com/photo-1604908176997-125f25cc6f3d?auto=format&fit=crop&w=600&q=80",
    "tempe": "https://images.unsplash.com/photo-1512058564366-18510be2db19?auto=format&fit=crop&w=600&q=80",
    "tahu": "https://images.unsplash.com/photo-1546069901-d5bfd2cbfb1f?auto=format&fit=crop&w=600&q=80",
    "ikan": "https://images.unsplash.com/photo-1519708227418-c8fd9a32b7a2?auto=format&fit=crop&w=600&q=80",
    "telur": "https://images.unsplash.com/photo-1525351484163-7529414344d8?auto=format&fit=crop&w=600&q=80",
    "sapi": "https://images.unsplash.com/photo-1544025162-d76694265947?auto=format&fit=crop&w=600&q=80",
    "udang": "https://images.unsplash.com/photo-1565680018434-b513d5e5fd47?auto=format&fit=crop&w=600&q=80",
    "nabati": "https://images.unsplash.com/photo-1517673132405-a56a62b18caf?auto=format&fit=crop&w=600&q=80",
}


def load_recipes(user_id: str = "user_default") -> list[dict]:
    return db.load_all_recipes(user_id)


def save_user_recipe(recipe: dict, user_id: str = "user_default") -> dict:
    recipe.setdefault("gambar", DEFAULT_IMG.get(recipe.get("protein_utama", "ayam"), DEFAULT_IMG["ayam"]))
    return db.insert_user_recipe(recipe, user_id)


class Retriever:
    """RAG Engine berbasis TF-IDF + Cosine Similarity + filter alergen keras (FR-05)."""
    def __init__(self, recipes):
        self.recipes = recipes
        docs = [
            f'{r["nama"]} {r["protein_utama"]} '
            + " ".join(r.get("slot_cocok", [])) + " "
            + " ".join(b["nama"] for b in r.get("bahan", [])) + " "
            + " ".join(r.get("alat_masak", []))
            for r in recipes
        ]
        self.vec = TfidfVectorizer()
        self.m = self.vec.fit_transform(docs)

    def search(self, query, alergi=(), k=12):
        alergi_set = {a.lower().strip() for a in alergi}
        s = cosine_similarity(self.vec.transform([query]), self.m)[0]
        hasil = []
        for i in s.argsort()[::-1]:
            r = self.recipes[i]
            if set(r.get("alergen", [])) & alergi_set:
                continue
            hasil.append({
                "recipe_id": r.get("recipe_id", ""),
                "nama": r["nama"],
                "slot_cocok": r.get("slot_cocok", ["makan_siang", "makan_malam"]),
                "protein_utama": r["protein_utama"],
                "menit": r["menit"],
                "kcal": r["kcal"],
                "protein": r["protein"],
                "cost": r.get("cost", 15000),
                "bahan": r.get("bahan", []),
                "langkah": r.get("langkah", []),
                "alat_masak": r.get("alat_masak", ["wajan"]),
                "gambar": r.get("gambar", DEFAULT_IMG.get(r["protein_utama"], DEFAULT_IMG["ayam"])),
                "sumber_resep": r.get("sumber_resep", "Koleksi SIMENU"),
                "is_user_recipe": bool(r.get("is_user_recipe", False)),
                "is_favorite": bool(r.get("is_favorite", False)),
                "skor": round(float(s[i]), 3),
            })
            if len(hasil) == k:
                break
        return hasil
