"""
Lapisan Basis Data Relasional SIMENU v3.8 (Subbab 5.3, Tabel 8 & Lampiran A Tabel 19 Proposal).
Mendukung 2 Mesin Basis Data secara otomatis:
  1. MySQL / MariaDB (XAMPP / Laragon / Cloud MySQL) — aktif bila DB_ENGINE=mysql di .env
  2. SQLite 3 (data/simenu.db) — otomatis aktif bila DB_ENGINE=sqlite atau server MySQL belum menyala.
"""
import hashlib
import hmac
import json
import os
import pathlib
import secrets
import sqlite3
import time
import uuid
from dotenv import load_dotenv

load_dotenv(override=True)

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "simenu.db"

try:
    import pymysql
    import pymysql.cursors
    HAS_PYMYSQL = True
except ImportError:
    HAS_PYMYSQL = False

_ACTIVE_ENGINE = "sqlite"
_ENGINE_NOTE = "SQLite 3 (Lokal)"


def _mysql_cfg() -> dict:
    return {
        "host": os.getenv("MYSQL_HOST", "127.0.0.1").strip() or "127.0.0.1",
        "port": int(os.getenv("MYSQL_PORT", "3306").strip() or "3306"),
        "user": os.getenv("MYSQL_USER", "root").strip() or "root",
        "password": os.getenv("MYSQL_PASSWORD", ""),
        "database": os.getenv("MYSQL_DATABASE", "simenu_db").strip() or "simenu_db",
    }


def _detect_engine() -> str:
    global _ACTIVE_ENGINE, _ENGINE_NOTE
    wanted = os.getenv("DB_ENGINE", "sqlite").strip().lower()
    if wanted == "mysql":
        if not HAS_PYMYSQL:
            _ACTIVE_ENGINE = "sqlite"
            _ENGINE_NOTE = "SQLite 3 (Fallback: pip install pymysql untuk MySQL)"
            print("[SIMENU DB] pymysql belum terinstal, beralih ke SQLite.")
            return _ACTIVE_ENGINE
        cfg = _mysql_cfg()
        try:
            boot = pymysql.connect(
                host=cfg["host"], port=cfg["port"], user=cfg["user"], password=cfg["password"],
                charset="utf8mb4", connect_timeout=4, autocommit=True,
            )
            with boot.cursor() as cur:
                cur.execute(
                    f"CREATE DATABASE IF NOT EXISTS `{cfg['database']}` "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )
            boot.close()
            _ACTIVE_ENGINE = "mysql"
            _ENGINE_NOTE = f"MySQL ({cfg['database']}@{cfg['host']}:{cfg['port']})"
            print(f"[SIMENU DB] Terhubung ke {_ENGINE_NOTE}")
            return _ACTIVE_ENGINE
        except Exception as e:
            _ACTIVE_ENGINE = "sqlite"
            _ENGINE_NOTE = "SQLite 3 (Fallback: MySQL XAMPP belum menyala)"
            print(f"[SIMENU DB] MySQL tidak bisa dijangkau ({e}), beralih aman ke SQLite.")
            return _ACTIVE_ENGINE
    _ACTIVE_ENGINE = "sqlite"
    _ENGINE_NOTE = "SQLite 3 (data/simenu.db)"
    return _ACTIVE_ENGINE


def is_mysql() -> bool:
    return _ACTIVE_ENGINE == "mysql"


def get_conn():
    if is_mysql():
        cfg = _mysql_cfg()
        return pymysql.connect(
            host=cfg["host"], port=cfg["port"], user=cfg["user"], password=cfg["password"],
            database=cfg["database"], charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor, autocommit=False,
        )
    DATA_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _q(sql: str) -> str:
    """Mengonversi sintaks SQLite ringan ke MySQL saat DB_ENGINE=mysql aktif."""
    if not is_mysql():
        return sql
    s = sql.replace("INSERT OR IGNORE INTO", "INSERT IGNORE INTO")
    s = s.replace("INSERT OR REPLACE INTO", "REPLACE INTO")
    s = s.replace("?", "%s")
    return s


def _exec(conn, sql: str, params=()):
    cur = conn.cursor()
    cur.execute(_q(sql), params)
    return cur


def _fetchone(conn, sql: str, params=()):
    cur = _exec(conn, sql, params)
    return cur.fetchone()


def _fetchall(conn, sql: str, params=()):
    cur = _exec(conn, sql, params)
    return cur.fetchall()


def _hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"{salt}${dk.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash or "$" not in stored_hash:
        return False
    salt, expected = stored_hash.split("$", 1)
    actual = _hash_password(password, salt).split("$", 1)[1]
    return hmac.compare_digest(actual, expected)


def _ensure_column_sqlite(cur, table: str, column: str, col_def: str):
    cols = {r[1] for r in cur.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


def _ensure_column_mysql(conn, table: str, column: str, col_def: str):
    cfg = _mysql_cfg()
    row = _fetchone(
        conn,
        "SELECT COUNT(*) AS cnt FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ? AND COLUMN_NAME = ?",
        (cfg["database"], table, column),
    )
    if row and int(row["cnt"]) == 0:
        _exec(conn, f"ALTER TABLE `{table}` ADD COLUMN `{column}` {col_def}")


def init_db():
    _detect_engine()
    conn = get_conn()

    if is_mysql():
        ddl_stmts = [
            """CREATE TABLE IF NOT EXISTS `users` (
                `user_id` VARCHAR(64) PRIMARY KEY,
                `username` VARCHAR(100) NOT NULL,
                `email` VARCHAR(150) DEFAULT NULL UNIQUE,
                `password_hash` VARCHAR(255) DEFAULT '',
                `role` VARCHAR(32) DEFAULT 'Pengguna',
                `is_guest` TINYINT(1) DEFAULT 0,
                `created_at` DOUBLE NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS `household_profiles` (
                `user_id` VARCHAR(64) PRIMARY KEY,
                `servings` INT DEFAULT 2,
                `weekly_budget` INT DEFAULT 350000,
                `days` INT DEFAULT 7,
                `allergens_json` TEXT NOT NULL,
                `max_cook_time` INT DEFAULT 40,
                `channels` VARCHAR(100) DEFAULT 'Pasar & Minimarket',
                `kitchen_tools_json` TEXT NOT NULL,
                `goal` VARCHAR(150) DEFAULT 'Siapkan makanan untuk seminggu',
                `updated_at` DOUBLE NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS `sessions` (
                `session_id` VARCHAR(128) PRIMARY KEY,
                `user_id` VARCHAR(64) NOT NULL,
                `created_at` DOUBLE NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS `messages` (
                `id` INT AUTO_INCREMENT PRIMARY KEY,
                `session_id` VARCHAR(128) NOT NULL,
                `role` VARCHAR(20) NOT NULL,
                `content` TEXT NOT NULL,
                `trace_json` LONGTEXT,
                `timestamp` DOUBLE NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS `recipes` (
                `recipe_id` VARCHAR(32) PRIMARY KEY,
                `title` VARCHAR(150) NOT NULL,
                `slot_cocok_json` TEXT NOT NULL,
                `cook_time` INT NOT NULL,
                `base_servings` INT DEFAULT 2,
                `allergens_json` TEXT NOT NULL,
                `main_protein` VARCHAR(50) NOT NULL,
                `kcal` INT NOT NULL,
                `protein` INT NOT NULL,
                `base_cost` INT NOT NULL,
                `pref` INT DEFAULT 2,
                `ingredients_json` LONGTEXT NOT NULL,
                `steps_json` LONGTEXT NOT NULL,
                `tools_json` TEXT NOT NULL,
                `gambar` LONGTEXT,
                `source` VARCHAR(150) NOT NULL,
                `is_user_recipe` TINYINT(1) DEFAULT 0,
                `owner_id` VARCHAR(64) DEFAULT 'system'
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS `user_favorites` (
                `user_id` VARCHAR(64) NOT NULL,
                `recipe_id` VARCHAR(32) NOT NULL,
                `created_at` DOUBLE NOT NULL,
                PRIMARY KEY (`user_id`, `recipe_id`)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS `price_quotes` (
                `ingredient_name` VARCHAR(120) PRIMARY KEY,
                `price` INT NOT NULL,
                `per_qty` DOUBLE NOT NULL,
                `unit` VARCHAR(32) NOT NULL,
                `category` VARCHAR(64) NOT NULL,
                `source` VARCHAR(150) NOT NULL,
                `retrieved_at` VARCHAR(32) NOT NULL,
                `confidence` DOUBLE DEFAULT 0.9
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS `meal_plans` (
                `plan_id` VARCHAR(64) PRIMARY KEY,
                `user_id` VARCHAR(64) NOT NULL,
                `week_start` VARCHAR(32) NOT NULL,
                `days` INT NOT NULL,
                `servings` INT NOT NULL,
                `budget` INT NOT NULL,
                `total_cost` INT NOT NULL,
                `avg_kcal` INT NOT NULL,
                `avg_protein` DOUBLE NOT NULL,
                `status` VARCHAR(32) DEFAULT 'valid',
                `verifier_json` LONGTEXT NOT NULL,
                `explanation` TEXT NOT NULL,
                `trace_json` LONGTEXT,
                `schedule_json` LONGTEXT,
                `created_at` DOUBLE NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS `planned_meals` (
                `id` INT AUTO_INCREMENT PRIMARY KEY,
                `plan_id` VARCHAR(64) NOT NULL,
                `day_index` INT NOT NULL,
                `day_name` VARCHAR(32) NOT NULL,
                `slot` VARCHAR(32) NOT NULL,
                `recipe_id` VARCHAR(32) NOT NULL,
                `title` VARCHAR(150) NOT NULL,
                `est_cost` INT NOT NULL,
                `kcal` INT NOT NULL,
                `protein` INT NOT NULL,
                `cook_time` INT NOT NULL,
                `main_protein` VARCHAR(50) NOT NULL,
                `swapped` TINYINT(1) DEFAULT 0
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS `shopping_items` (
                `item_id` INT AUTO_INCREMENT PRIMARY KEY,
                `plan_id` VARCHAR(64) NOT NULL,
                `ingredient_name` VARCHAR(120) NOT NULL,
                `category` VARCHAR(64) NOT NULL,
                `qty_needed` DOUBLE NOT NULL,
                `unit` VARCHAR(32) NOT NULL,
                `est_price` INT DEFAULT NULL,
                `source` VARCHAR(150) NOT NULL,
                `checked` TINYINT(1) DEFAULT 0
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS `user_pantry` (
                `user_id` VARCHAR(64) NOT NULL,
                `ingredient_name` VARCHAR(120) NOT NULL,
                `qty` DOUBLE NOT NULL,
                `unit` VARCHAR(32) NOT NULL,
                `status` VARCHAR(32) DEFAULT 'ada',
                `updated_at` DOUBLE NOT NULL,
                PRIMARY KEY (`user_id`, `ingredient_name`)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
            """CREATE TABLE IF NOT EXISTS `audit_logs` (
                `event_id` VARCHAR(64) PRIMARY KEY,
                `actor` VARCHAR(64) DEFAULT 'pengguna_utama',
                `event_type` VARCHAR(80) NOT NULL,
                `metadata_json` LONGTEXT NOT NULL,
                `timestamp` DOUBLE NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
        ]
        for stmt in ddl_stmts:
            _exec(conn, stmt)
        _ensure_column_mysql(conn, "meal_plans", "schedule_json", "LONGTEXT")
    else:
        cur = conn.cursor()
        cur.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            email TEXT DEFAULT NULL,
            password_hash TEXT DEFAULT '',
            role TEXT DEFAULT 'Pengguna',
            is_guest INTEGER DEFAULT 0,
            created_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS household_profiles (
            user_id TEXT PRIMARY KEY,
            servings INTEGER DEFAULT 2,
            weekly_budget INTEGER DEFAULT 350000,
            days INTEGER DEFAULT 7,
            allergens_json TEXT DEFAULT '["udang"]',
            max_cook_time INTEGER DEFAULT 40,
            channels TEXT DEFAULT 'Pasar & Minimarket',
            kitchen_tools_json TEXT DEFAULT '["wajan", "panci", "ulekan"]',
            goal TEXT DEFAULT 'Siapkan makanan untuk seminggu',
            updated_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            created_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            trace_json TEXT DEFAULT '[]',
            timestamp REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS recipes (
            recipe_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            slot_cocok_json TEXT NOT NULL,
            cook_time INTEGER NOT NULL,
            base_servings INTEGER DEFAULT 2,
            allergens_json TEXT DEFAULT '[]',
            main_protein TEXT NOT NULL,
            kcal INTEGER NOT NULL,
            protein INTEGER NOT NULL,
            base_cost INTEGER NOT NULL,
            pref INTEGER DEFAULT 2,
            ingredients_json TEXT NOT NULL,
            steps_json TEXT NOT NULL,
            tools_json TEXT NOT NULL,
            gambar TEXT DEFAULT '',
            source TEXT NOT NULL,
            is_user_recipe INTEGER DEFAULT 0,
            owner_id TEXT DEFAULT 'system'
        );
        CREATE TABLE IF NOT EXISTS user_favorites (
            user_id TEXT NOT NULL,
            recipe_id TEXT NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (user_id, recipe_id)
        );
        CREATE TABLE IF NOT EXISTS price_quotes (
            ingredient_name TEXT PRIMARY KEY,
            price INTEGER NOT NULL,
            per_qty REAL NOT NULL,
            unit TEXT NOT NULL,
            category TEXT NOT NULL,
            source TEXT NOT NULL,
            retrieved_at TEXT NOT NULL,
            confidence REAL DEFAULT 0.9
        );
        CREATE TABLE IF NOT EXISTS meal_plans (
            plan_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            week_start TEXT NOT NULL,
            days INTEGER NOT NULL,
            servings INTEGER NOT NULL,
            budget INTEGER NOT NULL,
            total_cost INTEGER NOT NULL,
            avg_kcal INTEGER NOT NULL,
            avg_protein REAL NOT NULL,
            status TEXT DEFAULT 'valid',
            verifier_json TEXT NOT NULL,
            explanation TEXT NOT NULL,
            trace_json TEXT DEFAULT '[]',
            schedule_json TEXT DEFAULT '[]',
            created_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS planned_meals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            plan_id TEXT NOT NULL,
            day_index INTEGER NOT NULL,
            day_name TEXT NOT NULL,
            slot TEXT NOT NULL,
            recipe_id TEXT NOT NULL,
            title TEXT NOT NULL,
            est_cost INTEGER NOT NULL,
            kcal INTEGER NOT NULL,
            protein INTEGER NOT NULL,
            cook_time INTEGER NOT NULL,
            main_protein TEXT NOT NULL,
            swapped INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS shopping_items (
            item_id INTEGER PRIMARY KEY AUTOINCREMENT,
            plan_id TEXT NOT NULL,
            ingredient_name TEXT NOT NULL,
            category TEXT NOT NULL,
            qty_needed REAL NOT NULL,
            unit TEXT NOT NULL,
            est_price INTEGER,
            source TEXT NOT NULL,
            checked INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS user_pantry (
            user_id TEXT NOT NULL,
            ingredient_name TEXT NOT NULL,
            qty REAL NOT NULL,
            unit TEXT NOT NULL,
            status TEXT DEFAULT 'ada',
            updated_at REAL NOT NULL,
            PRIMARY KEY (user_id, ingredient_name)
        );
        CREATE TABLE IF NOT EXISTS audit_logs (
            event_id TEXT PRIMARY KEY,
            actor TEXT DEFAULT 'pengguna_utama',
            event_type TEXT NOT NULL,
            metadata_json TEXT NOT NULL,
            timestamp REAL NOT NULL
        );
        """)
        _ensure_column_sqlite(cur, "users", "email", "TEXT DEFAULT NULL")
        _ensure_column_sqlite(cur, "users", "password_hash", "TEXT DEFAULT ''")
        _ensure_column_sqlite(cur, "users", "is_guest", "INTEGER DEFAULT 0")
        _ensure_column_sqlite(cur, "recipes", "owner_id", "TEXT DEFAULT 'system'")
        _ensure_column_sqlite(cur, "meal_plans", "schedule_json", "TEXT DEFAULT '[]'")

    now = time.time()
    _exec(
        conn,
        "INSERT OR IGNORE INTO users (user_id, username, email, password_hash, role, is_guest, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("user_default", "Keluarga SIMENU", None, "", "Pengguna", 1, now),
    )
    _exec(
        conn,
        """INSERT OR IGNORE INTO household_profiles
           (user_id, servings, weekly_budget, days, allergens_json, max_cook_time, channels, kitchen_tools_json, goal, updated_at)
           VALUES (?, 2, 350000, 7, '["udang"]', 40, 'Pasar & Minimarket', '["wajan", "panci", "ulekan"]', 'Siapkan makanan untuk seminggu', ?)""",
        ("user_default", now),
    )
    _exec(
        conn,
        "INSERT OR IGNORE INTO sessions (session_id, user_id, created_at) VALUES (?, ?, ?)",
        ("sess_default", "user_default", now),
    )

    prices_file = DATA_DIR / "prices.json"
    if prices_file.exists():
        pdata = json.loads(prices_file.read_text(encoding="utf-8"))
        for nama, p in pdata.items():
            _exec(
                conn,
                """INSERT OR REPLACE INTO price_quotes
                   (ingredient_name, price, per_qty, unit, category, source, retrieved_at, confidence)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    nama.lower().strip(), p["harga"], p["per"], p["unit"],
                    p.get("kategori", "Lainnya"), p["sumber"], p["tanggal"], p.get("confidence", 0.9),
                ),
            )

    recipes_file = DATA_DIR / "recipes.json"
    if recipes_file.exists():
        rdata = json.loads(recipes_file.read_text(encoding="utf-8"))
        for r in rdata:
            _exec(
                conn,
                """INSERT OR REPLACE INTO recipes
                   (recipe_id, title, slot_cocok_json, cook_time, base_servings, allergens_json,
                    main_protein, kcal, protein, base_cost, pref, ingredients_json, steps_json,
                    tools_json, gambar, source, is_user_recipe, owner_id)
                   VALUES (?, ?, ?, ?, 2, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'system')""",
                (
                    r["recipe_id"], r["nama"], json.dumps(r.get("slot_cocok", ["makan_siang", "makan_malam"]), ensure_ascii=False),
                    r["menit"], json.dumps(r.get("alergen", []), ensure_ascii=False),
                    r["protein_utama"], r["kcal"], r["protein"], r["cost"], r.get("pref", 2),
                    json.dumps(r.get("bahan", []), ensure_ascii=False),
                    json.dumps(r.get("langkah", []), ensure_ascii=False),
                    json.dumps(r.get("alat_masak", ["wajan"]), ensure_ascii=False),
                    r.get("gambar", ""), r.get("sumber_resep", "Koleksi SIMENU"),
                ),
            )

    conn.commit()
    conn.close()


# ---- AUTENTIKASI (3 SESI: DAFTAR, LOGIN, TANPA DAFTAR/TAMU) ----

def _issue_session(conn, user_id: str) -> str:
    token = "SIM-" + secrets.token_urlsafe(24)
    _exec(conn, "INSERT INTO sessions (session_id, user_id, created_at) VALUES (?, ?, ?)", (token, user_id, time.time()))
    return token


def _user_dict(row) -> dict:
    return {
        "user_id": row["user_id"],
        "username": row["username"],
        "email": row["email"] or "",
        "role": row["role"],
        "is_guest": bool(row["is_guest"]),
    }


def _create_default_profile(conn, user_id: str, now: float):
    _exec(
        conn,
        """INSERT OR IGNORE INTO household_profiles
           (user_id, servings, weekly_budget, days, allergens_json, max_cook_time, channels, kitchen_tools_json, goal, updated_at)
           VALUES (?, 2, 350000, 7, '["udang"]', 40, 'Pasar & Minimarket', '["wajan", "panci", "ulekan"]', 'Siapkan makanan untuk seminggu', ?)""",
        (user_id, now),
    )


def register_user(username: str, email: str, password: str, upgrade_from_user_id: str | None = None) -> tuple[dict | None, str | None]:
    clean_name = username.strip()[:50]
    clean_email = email.strip().lower()
    if len(clean_name) < 2:
        return None, "Nama minimal 2 huruf."
    if "@" not in clean_email or "." not in clean_email:
        return None, "Masukkan alamat email yang valid (contoh: sarah@email.com)."
    if len(password) < 6:
        return None, "Kata sandi minimal 6 karakter."

    conn = get_conn()
    dup = _fetchone(conn, "SELECT 1 AS x FROM users WHERE LOWER(email) = ?", (clean_email,))
    if dup:
        conn.close()
        return None, "Email ini sudah terdaftar. Silakan masuk di tab Login."

    pw_hash = _hash_password(password)
    now = time.time()

    if upgrade_from_user_id:
        guest_row = _fetchone(conn, "SELECT * FROM users WHERE user_id = ? AND is_guest = 1", (upgrade_from_user_id,))
        if guest_row:
            _exec(
                conn,
                "UPDATE users SET username = ?, email = ?, password_hash = ?, role = 'Pengguna', is_guest = 0 WHERE user_id = ?",
                (clean_name, clean_email, pw_hash, upgrade_from_user_id),
            )
            token = _issue_session(conn, upgrade_from_user_id)
            urow = _fetchone(conn, "SELECT * FROM users WHERE user_id = ?", (upgrade_from_user_id,))
            conn.commit()
            conn.close()
            return {"token": token, "user": _user_dict(urow), "profile": get_profile(upgrade_from_user_id), "pantry": get_pantry(upgrade_from_user_id)}, None

    uid = "USR-" + uuid.uuid4().hex[:8].upper()
    _exec(
        conn,
        "INSERT INTO users (user_id, username, email, password_hash, role, is_guest, created_at) VALUES (?, ?, ?, ?, 'Pengguna', 0, ?)",
        (uid, clean_name, clean_email, pw_hash, now),
    )
    _create_default_profile(conn, uid, now)
    token = _issue_session(conn, uid)
    urow = _fetchone(conn, "SELECT * FROM users WHERE user_id = ?", (uid,))
    conn.commit()
    conn.close()
    return {"token": token, "user": _user_dict(urow), "profile": get_profile(uid), "pantry": {}}, None


def login_user(identifier: str, password: str) -> tuple[dict | None, str | None]:
    ident = (identifier or "").strip().lower()
    if not ident or not password:
        return None, "Isi email/nama pengguna dan kata sandi terlebih dahulu."

    conn = get_conn()
    urow = _fetchone(
        conn,
        "SELECT * FROM users WHERE is_guest = 0 AND (LOWER(email) = ? OR LOWER(username) = ?) LIMIT 1",
        (ident, ident),
    )
    if not urow:
        conn.close()
        return None, "Akun tidak ditemukan. Periksa email/namamu atau daftar dulu di tab Daftar."
    if not _verify_password(password, urow["password_hash"]):
        conn.close()
        return None, "Kata sandi salah. Silakan coba lagi."

    token = _issue_session(conn, urow["user_id"])
    conn.commit()
    conn.close()
    uid = urow["user_id"]
    return {"token": token, "user": _user_dict(urow), "profile": get_profile(uid), "pantry": get_pantry(uid)}, None


def create_guest_session(guest_name: str = "Tamu SIMENU") -> dict:
    clean_name = (guest_name or "Tamu SIMENU").strip()[:40] or "Tamu SIMENU"
    uid = "GST-" + uuid.uuid4().hex[:8].upper()
    now = time.time()
    conn = get_conn()
    _exec(
        conn,
        "INSERT INTO users (user_id, username, email, password_hash, role, is_guest, created_at) VALUES (?, ?, NULL, '', 'Tamu', 1, ?)",
        (uid, clean_name, now),
    )
    _create_default_profile(conn, uid, now)
    token = _issue_session(conn, uid)
    urow = _fetchone(conn, "SELECT * FROM users WHERE user_id = ?", (uid,))
    conn.commit()
    conn.close()
    return {"token": token, "user": _user_dict(urow), "profile": get_profile(uid), "pantry": {}}


def get_user_by_token(token: str | None) -> dict | None:
    if not token or not token.strip():
        return None
    conn = get_conn()
    row = _fetchone(
        conn,
        """SELECT u.* FROM sessions s
           JOIN users u ON u.user_id = s.user_id
           WHERE s.session_id = ?""",
        (token.strip(),),
    )
    conn.close()
    return _user_dict(row) if row else None


def logout_token(token: str | None):
    if not token:
        return
    conn = get_conn()
    _exec(conn, "DELETE FROM sessions WHERE session_id = ?", (token.strip(),))
    conn.commit()
    conn.close()


# ---- PROFIL ----

def get_profile(user_id="user_default") -> dict:
    conn = get_conn()
    urow = _fetchone(conn, "SELECT username, email, role, is_guest FROM users WHERE user_id = ?", (user_id,))
    row = _fetchone(conn, "SELECT * FROM household_profiles WHERE user_id = ?", (user_id,))
    if not row:
        _create_default_profile(conn, user_id, time.time())
        conn.commit()
        row = _fetchone(conn, "SELECT * FROM household_profiles WHERE user_id = ?", (user_id,))
    conn.close()
    return {
        "user_id": user_id,
        "username": urow["username"] if urow else "Keluarga SIMENU",
        "email": (urow["email"] or "") if urow else "",
        "role": urow["role"] if urow else "Pengguna",
        "is_guest": bool(urow["is_guest"]) if urow else True,
        "porsi": row["servings"],
        "anggaran": row["weekly_budget"],
        "hari": row["days"],
        "alergi": json.loads(row["allergens_json"]),
        "tmax": row["max_cook_time"],
        "toko": row["channels"],
        "alat_masak": json.loads(row["kitchen_tools_json"]),
        "tujuan": row["goal"],
    }


def save_profile(data: dict, user_id="user_default"):
    conn = get_conn()
    _create_default_profile(conn, user_id, time.time())
    if data.get("username") and str(data["username"]).strip():
        _exec(conn, "UPDATE users SET username = ? WHERE user_id = ?", (str(data["username"]).strip()[:50], user_id))
    _exec(
        conn,
        """UPDATE household_profiles
           SET servings=?, weekly_budget=?, days=?, allergens_json=?, max_cook_time=?,
               channels=?, kitchen_tools_json=?, goal=?, updated_at=?
           WHERE user_id=?""",
        (
            data.get("porsi", 2), data.get("anggaran", 350000), data.get("hari", 7),
            json.dumps(data.get("alergi", []), ensure_ascii=False),
            data.get("tmax", 40), data.get("toko", "Pasar & Minimarket"),
            json.dumps(data.get("alat_masak", ["wajan", "panci", "ulekan"]), ensure_ascii=False),
            data.get("tujuan", "Siapkan makanan untuk seminggu"),
            time.time(), user_id,
        ),
    )
    conn.commit()
    conn.close()


# ---- RESEP (READ, CREATE, UPDATE, DELETE, FAVORITES) ----

def _row_to_recipe(r, fav_ids: set[str]) -> dict:
    return {
        "recipe_id": r["recipe_id"],
        "nama": r["title"],
        "slot_cocok": json.loads(r["slot_cocok_json"]),
        "menit": r["cook_time"],
        "alergen": json.loads(r["allergens_json"]),
        "protein_utama": r["main_protein"],
        "kcal": r["kcal"],
        "protein": r["protein"],
        "cost": r["base_cost"],
        "pref": r["pref"],
        "bahan": json.loads(r["ingredients_json"]),
        "langkah": json.loads(r["steps_json"]),
        "alat_masak": json.loads(r["tools_json"]),
        "gambar": r["gambar"],
        "sumber_resep": r["source"],
        "is_user_recipe": bool(r["is_user_recipe"]),
        "is_favorite": r["recipe_id"] in fav_ids,
    }


def toggle_favorite(recipe_id: str, user_id: str = "user_default") -> bool:
    conn = get_conn()
    ex = _fetchone(conn, "SELECT 1 AS x FROM user_favorites WHERE user_id = ? AND recipe_id = ?", (user_id, recipe_id))
    if ex:
        _exec(conn, "DELETE FROM user_favorites WHERE user_id = ? AND recipe_id = ?", (user_id, recipe_id))
        is_fav = False
    else:
        _exec(conn, "INSERT INTO user_favorites (user_id, recipe_id, created_at) VALUES (?, ?, ?)", (user_id, recipe_id, time.time()))
        is_fav = True
    conn.commit()
    conn.close()
    return is_fav


def load_all_recipes(user_id: str = "user_default") -> list[dict]:
    conn = get_conn()
    rows = _fetchall(
        conn,
        """SELECT * FROM recipes
           WHERE is_user_recipe = 0 OR owner_id = ? OR owner_id = 'user_default'
           ORDER BY is_user_recipe DESC, recipe_id ASC""",
        (user_id,),
    )
    fav_ids = {r["recipe_id"] for r in _fetchall(conn, "SELECT recipe_id FROM user_favorites WHERE user_id = ?", (user_id,))}
    conn.close()
    return [_row_to_recipe(r, fav_ids) for r in rows]


def get_recipe_by_id(recipe_id: str, user_id: str = "user_default") -> dict | None:
    conn = get_conn()
    row = _fetchone(conn, "SELECT * FROM recipes WHERE recipe_id = ?", (recipe_id,))
    fav = _fetchone(conn, "SELECT 1 AS x FROM user_favorites WHERE user_id = ? AND recipe_id = ?", (user_id, recipe_id))
    conn.close()
    if not row:
        return None
    return _row_to_recipe(row, {recipe_id} if fav else set())


def insert_user_recipe(r: dict, user_id: str = "user_default") -> dict:
    rid = "U" + uuid.uuid4().hex[:6].upper()
    conn = get_conn()
    _exec(
        conn,
        """INSERT INTO recipes
           (recipe_id, title, slot_cocok_json, cook_time, base_servings, allergens_json,
            main_protein, kcal, protein, base_cost, pref, ingredients_json, steps_json,
            tools_json, gambar, source, is_user_recipe, owner_id)
           VALUES (?, ?, ?, ?, 2, ?, ?, ?, ?, ?, 3, ?, ?, ?, ?, ?, 1, ?)""",
        (
            rid, r["nama"], json.dumps(r.get("slot_cocok", ["makan_siang", "makan_malam"]), ensure_ascii=False),
            r["menit"], json.dumps(r.get("alergen", []), ensure_ascii=False),
            r["protein_utama"], r["kcal"], r["protein"], r["cost"],
            json.dumps(r.get("bahan", []), ensure_ascii=False),
            json.dumps(r.get("langkah", []), ensure_ascii=False),
            json.dumps(r.get("alat_masak", ["wajan"]), ensure_ascii=False),
            r.get("gambar", ""), "Resep Pribadi Pengguna", user_id,
        ),
    )
    conn.commit()
    conn.close()
    return get_recipe_by_id(rid, user_id)


def update_recipe(recipe_id: str, data: dict, user_id: str = "user_default") -> dict | None:
    existing = get_recipe_by_id(recipe_id, user_id)
    if not existing:
        return None

    merged = {
        "nama": data.get("nama") or existing["nama"],
        "slot_cocok": data.get("slot_cocok") or existing["slot_cocok"],
        "menit": int(data.get("menit") or existing["menit"]),
        "alergen": data.get("alergen") if data.get("alergen") is not None else existing["alergen"],
        "protein_utama": (data.get("protein_utama") or existing["protein_utama"]).lower().strip(),
        "kcal": int(data.get("kcal") or existing["kcal"]),
        "protein": int(data.get("protein") or existing["protein"]),
        "cost": int(data.get("cost") or existing["cost"]),
        "bahan": data.get("bahan") if data.get("bahan") is not None else existing["bahan"],
        "langkah": data.get("langkah") if data.get("langkah") is not None else existing["langkah"],
        "alat_masak": data.get("alat_masak") or existing["alat_masak"],
        "gambar": data.get("gambar") if data.get("gambar") else existing["gambar"],
    }

    if not existing["is_user_recipe"]:
        return insert_user_recipe(merged, user_id)

    conn = get_conn()
    _exec(
        conn,
        """UPDATE recipes
           SET title=?, slot_cocok_json=?, cook_time=?, allergens_json=?, main_protein=?,
               kcal=?, protein=?, base_cost=?, ingredients_json=?, steps_json=?, tools_json=?, gambar=?
           WHERE recipe_id=? AND is_user_recipe=1""",
        (
            merged["nama"], json.dumps(merged["slot_cocok"], ensure_ascii=False),
            merged["menit"], json.dumps(merged["alergen"], ensure_ascii=False),
            merged["protein_utama"], merged["kcal"], merged["protein"], merged["cost"],
            json.dumps(merged["bahan"], ensure_ascii=False),
            json.dumps(merged["langkah"], ensure_ascii=False),
            json.dumps(merged["alat_masak"], ensure_ascii=False),
            merged["gambar"], recipe_id,
        ),
    )
    conn.commit()
    conn.close()
    return get_recipe_by_id(recipe_id, user_id)


def delete_recipe(recipe_id: str, user_id: str = "user_default") -> tuple[bool, str]:
    existing = get_recipe_by_id(recipe_id, user_id)
    if not existing:
        return False, "Resep tidak ditemukan."
    if not existing["is_user_recipe"]:
        return False, "Resep bawaan SIMENU dilindungi agar jadwal utama tetap lengkap. Hanya resep buatanmu sendiri yang bisa dihapus."
    conn = get_conn()
    _exec(conn, "DELETE FROM recipes WHERE recipe_id = ? AND is_user_recipe = 1", (recipe_id,))
    _exec(conn, "DELETE FROM user_favorites WHERE recipe_id = ?", (recipe_id,))
    conn.commit()
    conn.close()
    return True, f'Resep "{existing["nama"]}" berhasil dihapus.'


# ---- PRICES, PANTRY, MEAL PLANS, AUDIT ----

def load_all_prices() -> dict:
    conn = get_conn()
    rows = _fetchall(conn, "SELECT * FROM price_quotes")
    conn.close()
    return {
        r["ingredient_name"]: {
            "harga": r["price"], "per": r["per_qty"], "unit": r["unit"],
            "kategori": r["category"], "sumber": r["source"],
            "tanggal": r["retrieved_at"], "confidence": r["confidence"],
        }
        for r in rows
    }


def get_pantry(user_id: str = "user_default") -> dict:
    conn = get_conn()
    rows = _fetchall(conn, "SELECT * FROM user_pantry WHERE user_id = ? AND qty > 0", (user_id,))
    conn.close()
    return {r["ingredient_name"]: r["qty"] for r in rows}


def set_pantry(pantry: dict, user_id: str = "user_default"):
    conn = get_conn()
    _exec(conn, "DELETE FROM user_pantry WHERE user_id = ?", (user_id,))
    now = time.time()
    for k, v in (pantry or {}).items():
        if v and float(v) > 0:
            _exec(
                conn,
                "INSERT INTO user_pantry (user_id, ingredient_name, qty, unit, status, updated_at) VALUES (?, ?, ?, 'unit', 'ada', ?)",
                (user_id, k.lower().strip(), float(v), now),
            )
    conn.commit()
    conn.close()


def save_meal_plan(plan_dict: dict, schedule: list[dict], shopping_items: list[dict], user_id: str = "user_default") -> str:
    plan_id = "PLN-" + uuid.uuid4().hex[:8].upper()
    conn = get_conn()
    _exec(
        conn,
        """INSERT INTO meal_plans
           (plan_id, user_id, week_start, days, servings, budget, total_cost, avg_kcal, avg_protein,
            status, verifier_json, explanation, trace_json, schedule_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'valid', ?, ?, ?, ?, ?)""",
        (
            plan_id, user_id, time.strftime("%Y-%m-%d"),
            plan_dict["hari"], plan_dict["porsi"], plan_dict["anggaran"],
            plan_dict["verifier"]["total"], plan_dict["verifier"]["kcal_rata"], plan_dict["verifier"]["protein_rata"],
            json.dumps(plan_dict["verifier"], ensure_ascii=False),
            plan_dict["penjelasan"],
            json.dumps(plan_dict.get("agent_trace", []), ensure_ascii=False),
            json.dumps(schedule, ensure_ascii=False),
            time.time(),
        ),
    )

    for day in schedule:
        for slot_key in ("sarapan", "makan_siang", "makan_malam"):
            m = day["slots"].get(slot_key)
            if not m:
                continue
            _exec(
                conn,
                """INSERT INTO planned_meals
                   (plan_id, day_index, day_name, slot, recipe_id, title, est_cost, kcal, protein, cook_time, main_protein, swapped)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    plan_id, day["day_index"], day["day_name"], slot_key,
                    m.get("recipe_id", ""), m["nama"], m["biaya"], m["kcal"], m["protein"],
                    m["menit"], m["protein_utama"], 1 if m.get("swapped") else 0,
                ),
            )

    for item in shopping_items:
        cur = _exec(
            conn,
            """INSERT INTO shopping_items
               (plan_id, ingredient_name, category, qty_needed, unit, est_price, source, checked)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
            (
                plan_id, item["bahan"], item["kategori"], item["qty"],
                item["unit"], item["estimasi"], item["sumber"],
            ),
        )
        item["item_id"] = cur.lastrowid
        item["checked"] = False

    conn.commit()
    conn.close()
    return plan_id


def get_latest_meal_plan(user_id: str = "user_default") -> dict | None:
    """Memuat ulang jadwal terakhir yang tersimpan di DB agar tidak hilang saat refresh/login ulang."""
    conn = get_conn()
    mp = _fetchone(
        conn,
        "SELECT * FROM meal_plans WHERE user_id = ? ORDER BY created_at DESC LIMIT 1",
        (user_id,),
    )
    if not mp or not mp["schedule_json"]:
        conn.close()
        return None
    try:
        schedule = json.loads(mp["schedule_json"])
        verifier_res = json.loads(mp["verifier_json"])
    except Exception:
        conn.close()
        return None
    if not schedule:
        conn.close()
        return None

    shop_rows = _fetchall(
        conn,
        "SELECT item_id, ingredient_name, category, qty_needed, unit, est_price, source, checked FROM shopping_items WHERE plan_id = ? ORDER BY item_id ASC",
        (mp["plan_id"],),
    )
    conn.close()

    shop_items = [
        {
            "item_id": r["item_id"],
            "bahan": r["ingredient_name"],
            "kategori": r["category"],
            "qty": round(r["qty_needed"]),
            "unit": r["unit"],
            "estimasi": r["est_price"],
            "sumber": r["source"],
            "checked": bool(r["checked"]),
        }
        for r in shop_rows
    ]
    prof = get_profile(user_id)
    return {
        "status": "ok",
        "plan_id": mp["plan_id"],
        "applied": {
            "porsi": mp["servings"],
            "anggaran": mp["budget"],
            "hari": mp["days"],
            "alergi": prof.get("alergi", []),
            "tmax": prof.get("tmax", 40),
            "alat_masak": prof.get("alat_masak", ["wajan", "panci", "ulekan"]),
            "toko": prof.get("toko", "Pasar & Minimarket"),
        },
        "schedule": schedule,
        "verifier": verifier_res,
        "penjelasan": mp["explanation"],
        "daftar_belanja": shop_items,
        "pengingat": "Selalu periksa label kemasan bahan makanan untuk memastikan bebas alergen (RB-02).",
    }


def toggle_shopping_item(item_id: int, checked: bool):
    conn = get_conn()
    _exec(conn, "UPDATE shopping_items SET checked = ? WHERE item_id = ?", (1 if checked else 0, item_id))
    conn.commit()
    conn.close()


def save_message(role: str, content: str, trace=None, session_id="sess_default"):
    conn = get_conn()
    _exec(
        conn,
        "INSERT INTO messages (session_id, role, content, trace_json, timestamp) VALUES (?, ?, ?, ?, ?)",
        (session_id, role, content, json.dumps(trace or [], ensure_ascii=False), time.time()),
    )
    conn.commit()
    conn.close()


def get_messages(limit=20, session_id="sess_default"):
    conn = get_conn()
    rows = _fetchall(
        conn,
        "SELECT role, content, trace_json, timestamp FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT ?",
        (session_id, limit),
    )
    conn.close()
    return [
        {"role": r["role"], "content": r["content"], "trace": json.loads(r["trace_json"] or "[]"), "ts": r["timestamp"]}
        for r in reversed(rows)
    ]


def record_audit(event_type: str, metadata: dict, actor="pengguna_utama"):
    conn = get_conn()
    _exec(
        conn,
        "INSERT INTO audit_logs (event_id, actor, event_type, metadata_json, timestamp) VALUES (?, ?, ?, ?, ?)",
        ("AUD-" + uuid.uuid4().hex[:8].upper(), actor, event_type, json.dumps(metadata, ensure_ascii=False), time.time()),
    )
    conn.commit()
    conn.close()


def get_audit_logs(limit=25) -> list[dict]:
    conn = get_conn()
    rows = _fetchall(
        conn,
        "SELECT event_id, actor, event_type, metadata_json, timestamp FROM audit_logs ORDER BY timestamp DESC LIMIT ?",
        (limit,),
    )
    conn.close()
    out = []
    for r in rows:
        meta = json.loads(r["metadata_json"])
        out.append({"event_id": r["event_id"], "actor": r["actor"], "event": r["event_type"], "ts": round(r["timestamp"], 2), **meta})
    return out


def get_db_stats() -> dict:
    tables = [
        "users", "household_profiles", "sessions", "recipes", "user_favorites",
        "price_quotes", "meal_plans", "planned_meals", "shopping_items",
        "user_pantry", "messages", "audit_logs"
    ]
    conn = get_conn()
    counts = {}
    for t in tables:
        row = _fetchone(conn, f"SELECT COUNT(*) AS cnt FROM {t}")
        counts[t] = int(row["cnt"]) if row else 0
    conn.close()
    return {
        "engine": _ENGINE_NOTE,
        "mode": _ACTIVE_ENGINE,
        "file": _mysql_cfg()["database"] if is_mysql() else str(DB_PATH.name),
        "tables": counts,
    }


init_db()
