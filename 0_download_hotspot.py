"""
NASA FIRMS VIIRS hotspot downloader.
Downloads by province and inclusive date range, then filters API bounding-box
results to the exact province polygon from geoBoundaries ADM1.
"""

from datetime import date, timedelta
from pathlib import Path
from getpass import getpass
from io import StringIO
import json
import time

import requests
import pandas as pd
from shapely.geometry import shape, Point
from shapely.ops import unary_union


# ============================================================
# CONFIGURATION / INPUT
# ============================================================

PROVINCE_NAME = "Riau"
START_DATE = "2026-09-01"
END_DATE = "2026-09-30"

# Historical data: VIIRS_SNPP_SP, VIIRS_NOAA20_SP, VIIRS_NOAA21_SP
# Recent data:     VIIRS_SNPP_NRT, VIIRS_NOAA20_NRT, VIIRS_NOAA21_NRT
SOURCE = "VIIRS_NOAA20_SP"

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = (
    BASE_DIR / "output" / "Hotspot" / START_DATE[:4]
    / PROVINCE_NAME.replace(" ", "_")
)
BOUNDARY_DIR = BASE_DIR / "data" / "boundaries"
BOUNDARY_DIR.mkdir(parents=True, exist_ok=True)

FIRMS_API_BASE = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"
GEOBOUNDARIES_API = (
    "https://www.geoboundaries.org/api/current/gbOpen/IDN/ADM1/"
)

REQUEST_DAYS = 5  # FIRMS Area API allows 1-5 days per request.
REQUEST_TIMEOUT = 120
REQUEST_PAUSE_SECONDS = 1

VALID_SOURCES = {
    "VIIRS_SNPP_SP", "VIIRS_NOAA20_SP", "VIIRS_NOAA21_SP",
    "VIIRS_SNPP_NRT", "VIIRS_NOAA20_NRT", "VIIRS_NOAA21_NRT",
}


def parse_date_range(start_text, end_text):
    start = date.fromisoformat(start_text)
    end = date.fromisoformat(end_text)
    if end < start:
        raise ValueError("END_DATE tidak boleh lebih awal dari START_DATE.")
    return start, end


def date_chunks(start, end, chunk_days=5):
    """Split inclusive date range into chunks of at most five days."""
    current = start
    while current <= end:
        chunk_end = min(current + timedelta(days=chunk_days - 1), end)
        yield current, chunk_end
        current = chunk_end + timedelta(days=1)


def get_province_boundary(province_name):
    """Get Indonesian ADM1 boundary from geoBoundaries and cache its GeoJSON."""
    safe_name = province_name.strip().lower().replace(" ", "_")
    cache_file = BOUNDARY_DIR / f"IDN_ADM1_{safe_name}.geojson"

    if cache_file.exists():
        geojson_data = json.loads(cache_file.read_text(encoding="utf-8"))
        print(f"Using cached boundary: {cache_file.name}")
    else:
        print("Fetching Indonesia ADM1 metadata from geoBoundaries...")
        response = requests.get(GEOBOUNDARIES_API, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        metadata = response.json()

        geojson_url = metadata.get("gjDownloadURL")
        if not geojson_url:
            raise RuntimeError("geoBoundaries response has no gjDownloadURL.")

        print("Downloading ADM1 GeoJSON...")
        geo_response = requests.get(geojson_url, timeout=REQUEST_TIMEOUT)
        geo_response.raise_for_status()
        geojson_data = geo_response.json()
        cache_file.write_text(json.dumps(geojson_data), encoding="utf-8")

    matches = []
    for feature in geojson_data.get("features", []):
        props = feature.get("properties", {})
        names = [
            props.get("shapeName"), props.get("shapeName_1"),
            props.get("NAME_1"), props.get("name"),
        ]
        if province_name.strip().casefold() in {
            str(name).strip().casefold() for name in names if name
        }:
            matches.append(feature)

    if not matches:
        available = sorted({
            str(f.get("properties", {}).get("shapeName"))
            for f in geojson_data.get("features", [])
            if f.get("properties", {}).get("shapeName")
        })
        raise ValueError(
            f"Provinsi '{province_name}' tidak ditemukan. "
            f"Contoh nama tersedia: {', '.join(available[:30])}"
        )

    polygons = [
        shape(feature["geometry"])
        for feature in matches if feature.get("geometry")
    ]
    if not polygons:
        raise RuntimeError(f"Geometri {province_name} kosong.")

    polygon = unary_union(polygons)
    west, south, east, north = polygon.bounds
    return polygon, (west, south, east, north)


def request_firms_chunk(map_key, source, bbox, chunk_start, chunk_end):
    """Request a single date chunk from FIRMS Area CSV API."""
    day_count = (chunk_end - chunk_start).days + 1
    west, south, east, north = bbox
    coords = f"{west:.6f},{south:.6f},{east:.6f},{north:.6f}"

    url = (
        f"{FIRMS_API_BASE}/{map_key}/{source}/{coords}/"
        f"{day_count}/{chunk_start.isoformat()}"
    )
    response = requests.get(url, timeout=REQUEST_TIMEOUT)

    if response.status_code != 200:
        raise RuntimeError(
            f"FIRMS API HTTP {response.status_code}: {response.text[:1000]}"
        )

    content = response.text.strip()
    if not content:
        return pd.DataFrame()

    try:
        df = pd.read_csv(StringIO(content))
    except Exception as exc:
        raise RuntimeError(
            f"Respons FIRMS bukan CSV yang dapat dibaca: {content[:500]}"
        ) from exc

    required = {"latitude", "longitude", "acq_date"}
    missing = required.difference(df.columns)
    if missing:
        raise RuntimeError(
            f"Kolom FIRMS tidak lengkap. Hilang: {sorted(missing)}. "
            f"Respons: {content[:500]}"
        )
    return df


def download_firms_data(map_key, source, bbox, start, end):
    chunks = list(date_chunks(start, end, REQUEST_DAYS))
    frames = []
    print(f"Jumlah request FIRMS: {len(chunks)}")

    for i, (chunk_start, chunk_end) in enumerate(chunks, start=1):
        print(
            f"[{i}/{len(chunks)}] {chunk_start} sampai {chunk_end}"
        )
        df = request_firms_chunk(
            map_key, source, bbox, chunk_start, chunk_end
        )
        if not df.empty:
            frames.append(df)
            print(f"    {len(df):,} record dari bounding box")
        else:
            print("    Tidak ada record.")
        if i < len(chunks):
            time.sleep(REQUEST_PAUSE_SECONDS)

    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def filter_to_province(data, polygon):
    """Filter bbox detections to points covered by the province polygon."""
    if data.empty:
        return data

    data = data.copy()
    data["latitude"] = pd.to_numeric(data["latitude"], errors="coerce")
    data["longitude"] = pd.to_numeric(data["longitude"], errors="coerce")
    data = data.dropna(subset=["latitude", "longitude"])

    inside = [
        polygon.covers(Point(float(lon), float(lat)))
        for lon, lat in zip(data["longitude"], data["latitude"])
    ]
    return data.loc[inside].reset_index(drop=True)


def run_download_hotspot():
    print("=" * 60)
    print("NASA FIRMS VIIRS HOTSPOT DOWNLOADER")
    print("=" * 60)
    print(f"Provinsi : {PROVINCE_NAME}")
    print(f"Periode  : {START_DATE} sampai {END_DATE}")
    print(f"Source   : {SOURCE}")
    print(f"Output   : {OUTPUT_DIR}")
    print("=" * 60)

    if SOURCE not in VALID_SOURCES:
        raise ValueError(f"SOURCE tidak valid. Pilihan: {sorted(VALID_SOURCES)}")

    start, end = parse_date_range(START_DATE, END_DATE)
    map_key = getpass("Masukkan NASA FIRMS MAP_KEY: ").strip()
    if not map_key:
        raise ValueError("MAP_KEY tidak boleh kosong.")

    polygon, bbox = get_province_boundary(PROVINCE_NAME)
    print(
        "Province bbox (west, south, east, north): "
        f"{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}"
    )

    raw = download_firms_data(map_key, SOURCE, bbox, start, end)
    print(f"Total dari bounding box: {len(raw):,}")

    result = filter_to_province(raw, polygon)
    if not result.empty:
        result = result.drop_duplicates().reset_index(drop=True)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    province_tag = PROVINCE_NAME.strip().replace(" ", "_")
    filename = (
        f"hotspot_{province_tag}_{start:%Y%m%d}_"
        f"{end:%Y%m%d}_{SOURCE}.csv"
    )
    output_path = OUTPUT_DIR / filename
    result.to_csv(output_path, index=False, encoding="utf-8-sig")

    print("=" * 60)
    print("DOWNLOAD SELESAI")
    print(f"Hotspot dalam provinsi : {len(result):,}")
    print(f"CSV                    : {output_path}")
    print("=" * 60)
    return output_path


if __name__ == "__main__":
    run_download_hotspot()
