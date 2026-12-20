from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import shapes
from shapely.geometry import shape


# Configuration
INPUT_PARENT = Path(r"3. preprocess_dNBR/data")
INPUT_FOLDER = "09"
VALUES = [5, 6]

OUTPUT_PARENT = Path(r"3. preprocess_dNBR/output")
TARGET_CRS = "EPSG:3857"


def main():

    if not VALUES or any(v not in range(1, 7) for v in VALUES):
        raise ValueError("VALUES harus berisi angka 1 sampai 6.")

    values = sorted(set(VALUES))
    value_name = "".join(map(str, values))
    month = INPUT_FOLDER.split("_")[0]

    input_folder = INPUT_PARENT / INPUT_FOLDER

    if not input_folder.is_dir():
        raise FileNotFoundError(
            f"Folder tidak ditemukan: {input_folder}"
        )

    tif_files = sorted(input_folder.glob("*.tif"))

    if not tif_files:
        raise FileNotFoundError(
            f"Tidak ada file TIF di {input_folder}"
        )

    output_folder = OUTPUT_PARENT / INPUT_FOLDER
    output_folder.mkdir(parents=True, exist_ok=True)

    print(f"Input  : {input_folder}")
    print(f"Values : {values}")
    print(f"Output : {output_folder}")

    for i, tif_path in enumerate(tif_files, start=1):

        print(f"\n[{i}/{len(tif_files)}] {tif_path.name}")

        prefix = "Reclassified_dNBR_"
        stem = tif_path.stem

        if stem.startswith(prefix):
            province_part = stem[len(prefix):]
        else:
            province_part = stem

        parts = province_part.split("_")

        if len(parts) >= 3:
            province_name = parts[-2] + "_" + parts[-1]
        else:
            province_name = parts[-1]

        province_name = province_name.lower()

        output_filename = (
            f"{month}_{province_name}_{value_name}.shp"
        )
        output_path = output_folder / output_filename

        with rasterio.open(tif_path) as src:

            if src.crs is None:
                raise ValueError(
                    f"CRS tidak diketahui: {tif_path.name}"
                )

            raster = src.read(1, masked=True)

            selected_mask = (
                np.isin(raster.data, values)
                & ~np.ma.getmaskarray(raster)
            )

            pixel_count = int(np.count_nonzero(selected_mask))

            if pixel_count == 0:
                print("Tidak ada piksel terpilih. Dilewati.")
                continue

            binary_raster = selected_mask.astype(np.uint8)

            polygons = []
            polygon_values = []

            for geom, value in shapes(
                binary_raster,
                mask=selected_mask,
                transform=src.transform,
                connectivity=4
            ):
                if value == 1:
                    polygons.append(shape(geom))
                    polygon_values.append(value_name)

            if not polygons:
                print("Tidak ada polygon yang dihasilkan. Dilewati.")
                continue

            result = gpd.GeoDataFrame(
                {
                    "ID": range(1, len(polygons) + 1),
                    "VALUES": polygon_values
                },
                geometry=polygons,
                crs=src.crs
            )

            result = result.to_crs(TARGET_CRS)

            result.to_file(
                output_path,
                driver="ESRI Shapefile",
                encoding="UTF-8",
                index=False
            )

            print(f"Piksel terpilih : {pixel_count:,}")
            print(f"Jumlah polygon  : {len(result):,}")
            print(f"CRS output      : {TARGET_CRS}")
            print(f"Output          : {output_path}")

    print("\nProses selesai.")


if __name__ == "__main__":
    main()