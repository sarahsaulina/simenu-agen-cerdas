---
title: SIMENU
emoji: 🥗
colorFrom: green
colorTo: pink
sdk: docker
app_port: 7860
---
# SIMENU v3.8 – Smart Intelligent Menu & Grocery Planner
Kelompok 6 – Kelas F5A5 – Mata Kuliah Kecerdasan Buatan, Universitas Bhayangkara Jakarta Raya

## Fitur Final v3.8
- **3 Sesi Masuk:** Login (Masuk), Daftar (Registrasi), dan Langsung Masuk Tanpa Daftar (Mode Tamu + Upgrade Akun).
- **Database Ganda (MySQL XAMPP + SQLite Fallback):** Mendukung MySQL (`simenu_db`) lewat `pymysql` + file skema `database/simenu_mysql.sql` untuk phpMyAdmin, dan otomatis *fallback* ke SQLite (`data/simenu.db`) bila MySQL belum menyala.
- **Kalender 3 Slot/Hari + Unduh PDF Lengkap:** Sarapan, Makan Siang, Makan Malam, tombol Acak Jadwal, Tukar 1 slot, serta Unduh PDF berisi Jadwal + Daftar Belanja + Detail Resep lengkap sesuai porsi.
- **Detail Resep Dinamis & Stok Pantry Bebas:** Takaran bahan di modal resep otomatis mengikuti jumlah porsi (1–6 orang), ditambah input sisa bahan kulkas bebas & catatan sumber harga/alergen di Daftar Belanja.
- **Auto-Restore Jadwal & Chat:** Jadwal terakhir dan riwayat chat tersimpan permanen di database dan langsung muncul kembali saat refresh atau login ulang.
- **Siap Hosting Gratis:** Termasuk `render.yaml`, `Procfile`, dan `.gitignore`.
