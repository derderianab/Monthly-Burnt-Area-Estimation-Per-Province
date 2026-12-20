
from pathlib import Path
import geopandas as gpd
import pandas as pd
from pyproj import Geod

# ============================================================
# CONFIGURATION
# ============================================================

MONTH_CODE = "09"

# Folder utama yang berisi folder kode bulan
INPUT_PARENT = Path("4. by_location_analysis/output")

# Folder bulan yang akan diproses
MONTH_DIR = INPUT_PARENT / MONTH_CODE

# Ellipsoid WGS84
geod = Geod(ellps="WGS84")


# ============================================================
# CALCULATE ELLIPSOIDAL AREA
# ============================================================

print(f"Folder name: {MONTH_CODE}")
print("=" * 100)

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
        # ----------------------------------------------------
        # READ SHAPEFILE
        # ----------------------------------------------------

        gdf = gpd.read_file(shp_path)

        if gdf.empty:
            print(f"{province_name}: SHP kosong")
            continue

        if gdf.crs is None:
            print(
                f"{province_name}: CRS tidak tersedia, "
                "luas tidak dapat dihitung"
            )
            continue

        # ----------------------------------------------------
        # TRANSFORM TO GEOGRAPHIC CRS
        # ----------------------------------------------------

        # Geodesic area membutuhkan koordinat longitude-latitude
        gdf_wgs84 = gdf.to_crs("EPSG:4326")

        # ----------------------------------------------------
        # CALCULATE ELLIPSOIDAL AREA
        # ----------------------------------------------------

        def calculate_geodesic_area(geom):

            if geom is None or geom.is_empty:
                return 0.0

            # Luas geodesic dalam m2
            area_m2, perimeter_m = geod.geometry_area_perimeter(
                geom
            )

            return abs(area_m2)

        # Hitung luas setiap feature dalam m2
        area_per_feature_m2 = gdf_wgs84.geometry.apply(
            calculate_geodesic_area
        )

        # Konversi ke hektare
        area_per_feature_ha = area_per_feature_m2 / 10000

        # ----------------------------------------------------
        # TOTAL AREA
        # ----------------------------------------------------

        total_area_m2 = area_per_feature_m2.sum()
        total_area_ha = area_per_feature_ha.sum()

        print(f"\nNama provinsi: {province_name}")
        print("Jumlah feature:", len(gdf))
        print("Total area (m2):", total_area_m2)
        print("Total area (ha):", total_area_ha)

        print(
            f"{province_name} : "
            f"{total_area_ha:,.3f} ha"
        )

        # ----------------------------------------------------
        # TOP 10 LARGEST FEATURES (DEBUG)
        # ----------------------------------------------------

        # # Salin data asli dan tambahkan hasil luas geodesic
        # gdf["area_geodesic_ha"] = area_per_feature_ha.values

        # # Urutkan berdasarkan luas terbesar
        # top_10 = gdf.nlargest(10, "area_geodesic_ha")

        # # Tampilkan seluruh atribut
        # pd.set_option("display.max_columns", None)
        # pd.set_option("display.width", None)
        # pd.set_option("display.max_colwidth", None)

        # print("\n10 FEATURE DENGAN LUAS TERBESAR")
        # print("=" * 100)

        # print(
        #     top_10.drop(columns="geometry").to_string(index=False)
        # )

    except Exception as e:
        print(f"{province_name}: Error - {e}")

print("\n" + "=" * 100)
print("Selesai.")
