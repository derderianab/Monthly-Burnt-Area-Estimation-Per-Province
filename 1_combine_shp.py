from pathlib import Path
import geopandas as gpd
import pandas as pd

# Configuration
INPUT_PARENT = Path(r"combine_shp/data")
INPUT_FOLDER_NAME = "snpp"

OUTPUT_PARENT = Path(r"combine_shp")
OUTPUT_FOLDER_NAME = "output_merged"
OUTPUT_SHP_NAME = "snpp_09_2026.shp"

INPUT_FOLDER = INPUT_PARENT / INPUT_FOLDER_NAME


def main():
    if not INPUT_FOLDER.is_dir():
        raise FileNotFoundError(f"Folder tidak ditemukan: {INPUT_FOLDER}")

    shp_files = sorted(INPUT_FOLDER.glob("*.shp"))

    if not shp_files:
        raise FileNotFoundError(f"Tidak ada SHP di {INPUT_FOLDER}")

    output_folder = OUTPUT_PARENT / OUTPUT_FOLDER_NAME
    output_folder.mkdir(parents=True, exist_ok=True)
    output_path = output_folder / OUTPUT_SHP_NAME

    shp_files = [
        shp for shp in shp_files
        if shp.resolve() != output_path.resolve()
    ]

    layers = []
    target_crs = None

    for shp in shp_files:
        gdf = gpd.read_file(shp)

        if gdf.empty:
            continue

        if target_crs is None:
            target_crs = gdf.crs
        elif gdf.crs != target_crs:
            if gdf.crs is None or target_crs is None:
                raise ValueError(f"CRS tidak diketahui: {shp.name}")
            gdf = gdf.to_crs(target_crs)

        gdf["SOURCE_SHP"] = shp.stem
        layers.append(gdf)

    if not layers:
        raise ValueError("Tidak ada fitur untuk digabung.")

    merged = gpd.GeoDataFrame(
        pd.concat(layers, ignore_index=True, sort=False),
        geometry="geometry",
        crs=target_crs
    )

    merged.to_file(
        output_path,
        driver="ESRI Shapefile",
        encoding="UTF-8",
        index=False
    )

    print(f"Input       : {INPUT_FOLDER}")
    print(f"Jumlah SHP  : {len(shp_files)}")
    print(f"Total fitur : {len(merged)}")
    print(f"Output      : {output_path}")


if __name__ == "__main__":
    main()
