from pathlib import Path
import geopandas as gpd
import pandas as pd
from shapely.ops import unary_union

# =========================
# CONFIGURATION
# =========================
HOTSPOT_PARENT = Path(r"1. combine_shp")
HOTSPOT_FOLDER_NAME = "output_merged"
HOTSPOT_FOLDER = HOTSPOT_PARENT / HOTSPOT_FOLDER_NAME

ADMIN_SHP = Path(
    r"2. preprocess_hotspot/aois/adm_prov_2023.shp"
)

MONTHS = [1, 2, 3, 4, 5, 6, 7, 8, 9]
PROVINCE = "Jambi"

BUFFER_DISTANCE = 187.5
TARGET_CRS = "EPSG:3857"

OUTPUT_PARENT = Path(r"2. preprocess_hotspot/output")


# =========================
# MAIN PROCESS
# =========================
def main():

    # Validate months
    if not MONTHS:
        raise ValueError("MONTHS tidak boleh kosong.")

    if any(month not in range(1, 13) for month in MONTHS):
        raise ValueError("MONTHS hanya boleh berisi angka 1 sampai 12.")

    if not HOTSPOT_FOLDER.is_dir():
        raise FileNotFoundError(
            f"Folder hotspot tidak ditemukan: {HOTSPOT_FOLDER}"
        )

    if not ADMIN_SHP.is_file():
        raise FileNotFoundError(
            f"File batas administrasi tidak ditemukan: {ADMIN_SHP}"
        )

    shp_files = sorted(HOTSPOT_FOLDER.glob("*.shp"))

    if not shp_files:
        raise FileNotFoundError(
            f"Tidak ada file SHP di: {HOTSPOT_FOLDER}"
        )

    # =========================
    # LOAD PROVINCE BOUNDARY
    # =========================
    admin = gpd.read_file(ADMIN_SHP)

    if admin.crs is None:
        raise ValueError("CRS batas administrasi tidak diketahui.")

    if "WADMPR" not in admin.columns:
        raise ValueError("Kolom WADMPR tidak ditemukan.")

    province_admin = admin[
        admin["WADMPR"].astype(str).str.strip().str.casefold()
        == PROVINCE.strip().casefold()
    ].copy()

    if province_admin.empty:
        available_provinces = sorted(
            admin["WADMPR"].dropna().astype(str).unique()
        )

        raise ValueError(
            f"Provinsi '{PROVINCE}' tidak ditemukan.\n"
            f"Nama provinsi tersedia: {available_provinces}"
        )

    province_geom = unary_union(
        province_admin.to_crs(TARGET_CRS).geometry
    )

    # =========================
    # LOAD AND FILTER HOTSPOTS
    # =========================
    layers = []

    for shp in shp_files:

        print(f"Membaca: {shp.name}")

        gdf = gpd.read_file(shp)

        if gdf.empty:
            continue

        if gdf.crs is None:
            raise ValueError(
                f"CRS tidak diketahui pada file: {shp.name}"
            )

        for column in ["ACQ_DATE", "CONFIDENCE"]:
            if column not in gdf.columns:
                raise ValueError(
                    f"Kolom '{column}' tidak ditemukan pada {shp.name}"
                )

        gdf["ACQ_DATE"] = pd.to_datetime(
            gdf["ACQ_DATE"],
            errors="coerce"
        )

        # Filter selected months and confidence h/n
        gdf = gdf[
            gdf["ACQ_DATE"].dt.month.isin(MONTHS)
            & gdf["CONFIDENCE"]
            .astype(str)
            .str.strip()
            .str.lower()
            .isin(["h", "n"])
        ].copy()

        if not gdf.empty:
            layers.append(gdf.to_crs(TARGET_CRS))

    if not layers:
        raise ValueError(
            "Tidak ada hotspot confidence h/n pada bulan yang dipilih."
        )

    # =========================
    # MERGE HOTSPOTS
    # =========================
    hotspots_all = gpd.GeoDataFrame(
        pd.concat(layers, ignore_index=True, sort=False),
        geometry="geometry",
        crs=TARGET_CRS
    )

    # =========================
    # FILTER BY PROVINCE
    # =========================
    hotspots_all = hotspots_all[
        hotspots_all.geometry.intersects(province_geom)
    ].copy()

    # =========================
    # PROCESS EACH MONTH
    # =========================
    province_name = PROVINCE.lower().replace(" ", "_")

    for month in MONTHS:

        month_str = f"{month:02d}"

        print(f"\nMemproses bulan {month_str}...")

        hotspots = hotspots_all[
            hotspots_all["ACQ_DATE"].dt.month == month
        ].copy()

        if hotspots.empty:
            print(
                f"Tidak ada hotspot untuk bulan {month_str}. "
                "Bulan dilewati."
            )
            continue

        # Buffer and dissolve
        buffers = hotspots.geometry.buffer(BUFFER_DISTANCE)
        dissolved_geom = unary_union(list(buffers))

        result = gpd.GeoDataFrame(
            {
                "PROVINCE": [PROVINCE],
                "MONTH": [month_str],
                "BUFFER_M": [BUFFER_DISTANCE],
                "N_HOTSPOT": [len(hotspots)]
            },
            geometry=[dissolved_geom],
            crs=TARGET_CRS
        )

        # Save output
        output_folder = OUTPUT_PARENT / month_str
        output_folder.mkdir(parents=True, exist_ok=True)

        output_path = output_folder / (
            f"{month_str}_{province_name}.shp"
        )

        result.to_file(
            output_path,
            driver="ESRI Shapefile",
            encoding="UTF-8",
            index=False
        )

        print(f"Jumlah hotspot : {len(hotspots)}")
        print(f"Output         : {output_path}")

    print("\n========== SEMUA PROSES SELESAI ==========")


if __name__ == "__main__":
    main()