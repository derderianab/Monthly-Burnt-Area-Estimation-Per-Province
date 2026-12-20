
from pathlib import Path
import geopandas as gpd
import pandas as pd

# ============================================================
# CONFIGURATION
# ============================================================

MONTH_CODE = "08"

# Folder utama yang berisi folder kode bulan
INPUT_PARENT = Path("4. by_location_analysis/output")

# Folder bulan yang akan diproses
MONTH_DIR = INPUT_PARENT / MONTH_CODE


# ============================================================
# CALCULATE TOTAL POLYGON AREA
# ============================================================

print(f"Folder name: {MONTH_CODE}")
print("=" * 60)

if not MONTH_DIR.exists():
    raise FileNotFoundError(
        f"Folder tidak ditemukan: {MONTH_DIR}"
    )

for province_dir in sorted(MONTH_DIR.iterdir()):

    # Lewati file dan item yang bukan folder
    if not province_dir.is_dir():
        continue

    province_name = province_dir.name

    # Cari file SHP di dalam folder provinsi
    shp_files = list(province_dir.glob("*.shp"))

    if not shp_files:
        print(f"{province_name}: File SHP tidak ditemukan")
        continue

    if len(shp_files) > 1:
        print(
            f"{province_name}: Ditemukan lebih dari satu SHP, "
            "folder dilewati"
        )
        continue

    shp_path = shp_files[0]

    try:
        # Baca SHP
        gdf = gpd.read_file(shp_path)

        if gdf.empty:
            print(f"{province_name}: SHP kosong")
            continue

        if gdf.crs is None:
            print(
                f"{province_name}: CRS tidak tersedia, "
                "luas tidak dapat dihitung dengan aman"
            )
            continue

        # Pastikan data menggunakan CRS proyeksi dalam meter
        # if gdf.crs.is_geographic:
        #     gdf = gdf.to_crs(gdf.estimate_utm_crs())

        # Pastikan CRS adalah EPSG:3857
        # if gdf.crs.to_epsg() != 3857:
        #     print(f"{province_name}: CRS bukan EPSG:3857, dilewati")
        #     continue

        # Hitung luas setiap fitur dan jumlahkan seluruhnya
        # total_area_m2 = gdf.geometry.area.sum()
        # total_area_ha = total_area_m2 / 10000

        # print(
        #     f"{province_name} : "
        #     f"{total_area_m2:,.2f} m² | "
        #     f"{total_area_ha:,.2f} ha"
        # )

        # Luas setiap feature tanpa pembulatan
        area_per_feature = gdf.geometry.area

        print("\nNama provinsi:", f"{province_name}:")
        print("Jumlah feature:", len(gdf))
        print("Total area (m2):", area_per_feature.sum())
        print("Total area (ha):", area_per_feature.sum() / 10000)

        # Luas setiap feature dalam hektare
        area_per_feature_ha = gdf.geometry.area / 10000

        # Simulasikan pembulatan QGIS: 3 angka desimal per feature
        area_rounded_ha = area_per_feature_ha.round(3)

        # Jumlahkan hasil pembulatan
        total_area_ha = area_rounded_ha.sum()

        print(f"{province_name} : {total_area_ha:,.3f} ha")

        # Hitung luas setiap feature dalam hektare
        gdf["area_python_ha"] = gdf.geometry.area / 10000

        # Urutkan berdasarkan luas terbesar
        top_10 = gdf.nlargest(10, "area_python_ha")

        # Tampilkan seluruh atribut
        pd.set_option("display.max_columns", None)
        pd.set_option("display.width", None)
        pd.set_option("display.max_colwidth", None)

        print("\n10 FEATURE DENGAN LUAS TERBESAR")
        print("=" * 100)

        print(
            top_10.drop(columns="geometry").to_string(index=False)
        )

    except Exception as e:
        print(f"{province_name}: Error - {e}")

print("=" * 60)
print("Selesai.")
