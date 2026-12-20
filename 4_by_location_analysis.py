from pathlib import Path
import re
import geopandas as gpd
import pandas as pd

# =========================
# CONFIGURATION
# =========================

MONTH = "09"

HOTSPOT_PARENT = Path(
    "2. preprocess_hotspot/output"
)

BURNED_PARENT = Path(
    "3. preprocess_dNBR/output"
)

OUTPUT_PARENT = Path(
    "4. by_location_analysis/output"
)

# =========================
# INPUT FOLDERS
# =========================

HOTSPOT_DIR = HOTSPOT_PARENT / MONTH
BURNED_DIR = BURNED_PARENT / MONTH
OUTPUT_DIR = OUTPUT_PARENT / MONTH

# =========================
# VALIDATION
# =========================

if not re.fullmatch(r"(0[1-9]|1[0-2])", MONTH):
    raise ValueError("MONTH harus berisi kode bulan 01-12.")

if not HOTSPOT_DIR.is_dir():
    raise FileNotFoundError(f"Folder hotspot tidak ditemukan: {HOTSPOT_DIR}")

if not BURNED_DIR.is_dir():
    raise FileNotFoundError(f"Folder lahan terbakar tidak ditemukan: {BURNED_DIR}")

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# =========================
# HELPER FUNCTIONS
# =========================

def get_province_key(filename, burned=False):
    name = Path(filename).stem.lower()
    name = re.sub(r"^\d{2}_", "", name)

    if burned:
        name = re.sub(r"_\d+$", "", name)

    return re.sub(
        r"_+", "_",
        name.replace("-", "_").replace(" ", "_")
    ).strip("_")


def get_shapefiles(folder):
    return sorted(
        file for file in folder.iterdir()
        if file.is_file() and file.suffix.lower() == ".shp"
    )


# =========================
# LOAD INPUT FILES
# =========================

hotspot_files = get_shapefiles(HOTSPOT_DIR)
burned_files = get_shapefiles(BURNED_DIR)

hotspots_by_province = {}

for file in hotspot_files:
    province = get_province_key(file.name)
    hotspots_by_province.setdefault(province, []).append(file)


# =========================
# BY LOCATION ANALYSIS
# =========================

processed = 0
no_result = 0
errors = 0

print(f"MONTH: {MONTH}")
print(f"Hotspot input: {HOTSPOT_DIR}")
print(f"Burned-area input: {BURNED_DIR}")
print(f"Output: {OUTPUT_DIR}")

for burned_file in burned_files:
    province = get_province_key(
        burned_file.name,
        burned=True
    )

    matching_files = hotspots_by_province.get(province, [])

    if not matching_files:
        print(f"[SKIP] Hotspot tidak ditemukan: {burned_file.name}")
        no_result += 1
        continue

    try:
        burned = gpd.read_file(burned_file)

        if burned.empty:
            print(f"[SKIP] Layer kosong: {burned_file.name}")
            no_result += 1
            continue

        if burned.crs is None:
            raise ValueError("CRS lahan terbakar tidak tersedia.")

        hotspot_frames = []

        for hotspot_file in matching_files:
            hotspot = gpd.read_file(hotspot_file)

            if hotspot.empty:
                continue

            if hotspot.crs is None:
                raise ValueError(
                    f"CRS hotspot tidak tersedia: {hotspot_file.name}"
                )

            if hotspot.crs != burned.crs:
                hotspot = hotspot.to_crs(burned.crs)

            hotspot_frames.append(hotspot[["geometry"]])

        if not hotspot_frames:
            print(f"[SKIP] Layer hotspot kosong: {province}")
            no_result += 1
            continue

        hotspots = gpd.GeoDataFrame(
            pd.concat(hotspot_frames, ignore_index=True),
            geometry="geometry",
            crs=burned.crs
        )

        # Select burned-area polygons intersecting hotspots
        burned_work = burned.copy()
        burned_work["_fid"] = range(len(burned_work))

        joined = gpd.sjoin(
            burned_work,
            hotspots,
            how="inner",
            predicate="intersects"
        )

        selected_ids = joined["_fid"].drop_duplicates()

        selected = burned.loc[
            burned_work["_fid"].isin(selected_ids)
        ].copy()

        if selected.empty:
            print(f"[NO INTERSECTION] {burned_file.name}")
            no_result += 1
            continue

        # Output folder: output/month/province/
        province_name = province.replace("_", " ").title()
        province_dir = OUTPUT_DIR / province_name
        province_dir.mkdir(parents=True, exist_ok=True)

        output_file = province_dir / burned_file.name

        # Remove previous output before overwriting
        for ext in [".shp", ".shx", ".dbf", ".prj", ".cpg", ".qix"]:
            sidecar = output_file.with_suffix(ext)
            if sidecar.exists():
                sidecar.unlink()

        selected.to_file(
            output_file,
            driver="ESRI Shapefile",
            index=False
        )

        print(
            f"\n[OK] {burned_file.name} | "
            f"{len(burned):,} -> {len(selected):,} polygons"
        )
        processed += 1

    except Exception as e:
        print(f"[ERROR] {burned_file.name}: {e}")
        errors += 1

print("\n========== SUMMARY ==========")
print(f"Processed : {processed}")
print(f"No result : {no_result}")
print(f"Errors    : {errors}")
print(f"Output    : {OUTPUT_DIR}")