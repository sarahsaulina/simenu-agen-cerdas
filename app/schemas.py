from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=50)
    email: str = Field(..., min_length=5, max_length=100)
    password: str = Field(..., min_length=6, max_length=100)


class LoginRequest(BaseModel):
    identifier: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=1, max_length=100)


class GuestRequest(BaseModel):
    username: str = Field("Tamu SIMENU", max_length=40)


class PlanRequest(BaseModel):
    porsi: int = Field(2, ge=1, le=6)
    anggaran: int = Field(350000, ge=0)
    hari: int = Field(7, ge=3, le=7)
    alergi: list[str] = []
    tmax: int = Field(40, ge=15, le=90)
    teks: str = ""
    pantry: dict[str, float] = {}
    alat_masak: list[str] = []
    tujuan: str = "Siapkan makanan untuk seminggu"
    toko: str = "Pasar & Minimarket"
    llm_provider: str | None = None
    shuffle: bool = False
    seed: int | None = None
    exclude_names: list[str] = []


class ProfileUpdateRequest(BaseModel):
    username: str = Field("Keluarga SIMENU", min_length=1, max_length=50)
    porsi: int = Field(2, ge=1, le=6)
    anggaran: int = Field(350000, ge=100000, le=5000000)
    hari: int = Field(7, ge=3, le=7)
    alergi: list[str] = []
    tmax: int = Field(40, ge=15, le=90)
    toko: str = "Pasar & Minimarket"
    alat_masak: list[str] = ["wajan", "panci", "ulekan"]
    tujuan: str = "Siapkan makanan untuk seminggu"


class ChatRequest(PlanRequest):
    pesan: str = Field(..., min_length=1)
    active_schedule: list[dict] = []


class SwapSlotRequest(PlanRequest):
    day_index: int = Field(..., ge=0, le=6)
    slot: str = Field(..., pattern="^(sarapan|makan_siang|makan_malam)$")
    current_schedule: list[dict] = []


class DetectToolsRequest(BaseModel):
    image_base64: str = Field(..., min_length=20)
    mime_type: str = "image/jpeg"
    filename: str = ""
    llm_provider: str | None = None


class RecipeFromPhotoRequest(BaseModel):
    image_base64: str = Field(..., min_length=20)
    mime_type: str = "image/jpeg"
    filename: str = ""


class ShoppingCheckRequest(BaseModel):
    checked: bool


class PantryUpdateRequest(BaseModel):
    pantry: dict[str, float] = {}


class RecipeCreate(BaseModel):
    nama: str = Field(..., min_length=3, max_length=60)
    slot_cocok: list[str] = ["makan_siang", "makan_malam"]
    protein_utama: str = "ayam"
    menit: int = Field(25, ge=5, le=120)
    kcal: int = Field(450, ge=120, le=950)
    protein: int = Field(24, ge=5, le=80)
    cost: int = Field(16000, ge=4000, le=150000)
    alergen: list[str] = []
    alat_masak: list[str] = ["wajan"]
    bahan: list[dict] = []
    gambar: str = ""
    langkah: list[str] = ["Siapkan seluruh bahan dan bumbu.", "Masak hingga matang dan sajikan hangat."]


class RecipeUpdate(BaseModel):
    nama: str | None = Field(None, min_length=3, max_length=60)
    slot_cocok: list[str] | None = None
    protein_utama: str | None = None
    menit: int | None = Field(None, ge=5, le=120)
    kcal: int | None = Field(None, ge=120, le=950)
    protein: int | None = Field(None, ge=5, le=80)
    cost: int | None = Field(None, ge=4000, le=150000)
    alergen: list[str] | None = None
    alat_masak: list[str] | None = None
    bahan: list[dict] | None = None
    gambar: str | None = None
    langkah: list[str] | None = None
