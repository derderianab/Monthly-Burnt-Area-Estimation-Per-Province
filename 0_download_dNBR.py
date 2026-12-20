"""
Konfigurasi dan entry point workflow download dNBR.

Alur:
1. Autentikasi Earth Engine.
2. Hitung dNBR dan kirim export GeoTIFF ke Google Drive.
3. Tunggu export selesai.
4. Download GeoTIFF otomatis ke OUTPUT_DIR di komputer.

Sebelum menjalankan:
- Jalankan: earthengine authenticate
- Siapkan credentials.json dari Google Cloud Console
  (OAuth Client ID tipe Desktop App).
- Aktifkan Google Drive API pada Google Cloud Project.
"""

from pathlib import Path

from gee_dnbr import (
    submit_dnbr_exports,
    download_completed_exports,
)


# ============================================================
# 1. CONFIGURATION / INPUT
# ============================================================

# Nama provinsi harus sesuai ADM1_NAME pada FAO GAUL.
PROVINCE_NAME = "Riau"

YEAR = 2026

# Minimal dua bulan.
# [7, 8, 9] menghasilkan Jul-Aug dan Aug-Sep.
MONTHS = [9, 10]

# Google Cloud Project ID yang sudah terdaftar untuk Earth Engine.
# Isi dengan Project ID, bukan nama project atau access token.
EE_PROJECT_ID = "dnbr-calculation-v3"

# Nama folder di Google Drive untuk menampung hasil export GEE.
DRIVE_FOLDER = "test_GEE_dNBR"

# Folder output lokal. Secara default dibuat di sebelah file Python ini.
OUTPUT_DIR = (
    Path(__file__).resolve().parent
    / "output"
    / "dNBR"
    / str(YEAR)
    / PROVINCE_NAME.replace(" ", "_")
)

# File OAuth Desktop App yang diunduh dari Google Cloud Console.
# Simpan file credentials.json di folder yang sama dengan script ini.
CREDENTIALS_FILE = (
    Path(__file__).resolve().parent / "credentials.json"
)

# Token Google Drive akan dibuat otomatis saat login Drive pertama.
TOKEN_FILE = (
    Path(__file__).resolve().parent / "drive_token.json"
)

# Parameter pemrosesan.
SCALE = 20
MAX_PIXELS = 1e13


# ============================================================
# 2. MAIN FUNCTION
# ============================================================

def run_download_dnbr():
    print("=" * 60)
    print("SENTINEL-2 dNBR DOWNLOAD")
    print("=" * 60)
    print(f"Provinsi     : {PROVINCE_NAME}")
    print(f"Tahun        : {YEAR}")
    print(f"Bulan        : {MONTHS}")
    print(f"Output lokal : {OUTPUT_DIR}")
    print("=" * 60)

    # Pastikan konfigurasi penting sudah diisi.
    if not EE_PROJECT_ID or EE_PROJECT_ID == "ISI_PROJECT_ID_ANDA":
        raise ValueError(
            "Isi EE_PROJECT_ID dengan Google Cloud Project ID Anda."
        )

    # Kirim task pemrosesan dan export ke Earth Engine.
    tasks_info = submit_dnbr_exports(
        province_name=PROVINCE_NAME,
        year=YEAR,
        months=MONTHS,
        drive_folder=DRIVE_FOLDER,
        scale=SCALE,
        max_pixels=MAX_PIXELS,
        project_id=EE_PROJECT_ID,
    )

    if not tasks_info:
        print("Tidak ada task export yang dibuat.")
        return []

    print("\nTask export sudah dikirim ke Google Earth Engine.")
    print("Script akan menunggu export selesai, lalu mengunduh hasilnya.")

    # Tunggu setiap task selesai dan download ke komputer.
    downloaded_files = download_completed_exports(
        tasks_info=tasks_info,
        drive_folder=DRIVE_FOLDER,
        output_dir=OUTPUT_DIR,
        credentials_file=CREDENTIALS_FILE,
        token_file=TOKEN_FILE,
    )

    print("\n" + "=" * 60)
    print("SELESAI")
    print("=" * 60)

    for file_path in downloaded_files:
        print(file_path)

    return downloaded_files


if __name__ == "__main__":
    run_download_dnbr()
