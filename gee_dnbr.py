"""
Pemrosesan dNBR Sentinel-2 menggunakan Google Earth Engine Python API.

Metode mengikuti script GEE JavaScript sumber:
- FAO/GAUL/2015/level1 untuk batas provinsi Indonesia
- Sentinel-2 SR Harmonized
- SCL kelas 4 dan 5 dipertahankan
- B8 dan B12 dibagi 10000
- NBR dihitung untuk setiap citra
- Mean composite dari NBR bulanan
- dNBR = mean NBR bulan sebelumnya - mean NBR bulan berikutnya
- Reclass menjadi 6 kelas severity sesuai ambang pada script sumber

Ekspor dilakukan ke Google Drive, kemudian file diunduh oleh download_dNBR.py.
"""

import io
import time
from pathlib import Path

import ee
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow


MONTH_NAMES = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"
]

S2_COLLECTION_ID = "COPERNICUS/S2_SR_HARMONIZED"
PROVINCE_COLLECTION_ID = "FAO/GAUL/2015/level1"
DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]


# ============================================================
# AUTHENTICATION
# ============================================================

def initialise_earth_engine(project_id=None):
    """Inisialisasi Earth Engine memakai kredensial lokal."""
    try:
        if project_id:
            ee.Initialize(project=project_id)
        else:
            ee.Initialize()
    except Exception as exc:
        raise RuntimeError(
            "Autentikasi Google Earth Engine belum siap.\n"
            "Jalankan perintah berikut di terminal:\n"
            "    earthengine authenticate\n"
            "Pastikan EE_PROJECT_ID di download_dNBR.py berisi "
            "Google Cloud Project ID yang sudah mengaktifkan Earth Engine."
        ) from exc


def initialise_drive(credentials_file, token_file):
    """
    Membuat koneksi Google Drive API.

    credentials_file:
        OAuth Client ID tipe Desktop App dari Google Cloud Console.
    token_file:
        Token lokal yang dibuat otomatis setelah login pertama.
    """
    credentials_file = Path(credentials_file)
    token_file = Path(token_file)

    if not credentials_file.exists():
        raise FileNotFoundError(
            f"File OAuth tidak ditemukan: {credentials_file}\n"
            "Unduh OAuth Client ID tipe Desktop App dari Google Cloud "
            "Console, lalu simpan dengan nama credentials.json."
        )

    credentials = None

    if token_file.exists():
        credentials = Credentials.from_authorized_user_file(
            str(token_file), DRIVE_SCOPES
        )

    if not credentials or not credentials.valid:
        if credentials and credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                str(credentials_file), DRIVE_SCOPES
            )
            credentials = flow.run_local_server(port=0)

        token_file.write_text(credentials.to_json(), encoding="utf-8")

    return build("drive", "v3", credentials=credentials)


# ============================================================
# EARTH ENGINE PROCESSING
# ============================================================

def get_province(province_name):
    """Mengambil geometri provinsi dari FAO GAUL level 1."""
    provinces = ee.FeatureCollection(PROVINCE_COLLECTION_ID)

    province = (
        provinces
        .filter(ee.Filter.eq("ADM0_NAME", "Indonesia"))
        .filter(ee.Filter.eq("ADM1_NAME", province_name))
    )

    if province.size().getInfo() == 0:
        raise ValueError(
            f"Provinsi '{province_name}' tidak ditemukan pada "
            "FAO/GAUL/2015/level1. Periksa penulisan ADM1_NAME."
        )

    return province.geometry()


def mask_s2(image):
    """
    Mempertahankan SCL 4 (vegetation) dan SCL 5 (bare soil),
    kemudian memilih B8 dan B12 serta membagi nilainya dengan 10000.
    """
    scl = image.select("SCL")
    mask = scl.eq(4).Or(scl.eq(5))

    return (
        image.select(["B8", "B12"])
        .updateMask(mask)
        .divide(10000)
        .copyProperties(image, ["system:time_start"])
    )


def calculate_monthly_nbr(year, month, aoi):
    """Menghitung NBR setiap citra, lalu mean composite bulanan."""
    start = ee.Date.fromYMD(year, month, 1)
    end = start.advance(1, "month")

    collection = (
        ee.ImageCollection(S2_COLLECTION_ID)
        .filterBounds(aoi)
        .filterDate(start, end)
        .map(mask_s2)
    )

    image_count = collection.size().getInfo()

    if image_count == 0:
        raise RuntimeError(
            f"Tidak ada citra Sentinel-2 untuk "
            f"{MONTH_NAMES[month - 1]} {year} pada area tersebut."
        )

    def image_to_nbr(image):
        return (
            image.normalizedDifference(["B8", "B12"])
            .rename("NBR")
            .copyProperties(image, ["system:time_start"])
        )

    mean_nbr = (
        collection
        .map(image_to_nbr)
        .mean()
        .clip(aoi)
        .rename("NBR")
    )

    return {
        "month": month,
        "label": MONTH_NAMES[month - 1],
        "nbr": mean_nbr,
        "image_count": image_count,
    }


def reclassify_dnbr(dnbr):
    """
    Reclass dNBR sesuai ambang pada script GEE sumber:
    1: < -0.10
    2: -0.10 to < 0.10
    3: 0.10 to < 0.27
    4: 0.27 to < 0.465
    5: 0.465 to < 0.66
    6: >= 0.66
    """
    return (
        ee.Image.constant(0)
        .where(dnbr.lt(-0.10), 1)
        .where(dnbr.gte(-0.10).And(dnbr.lt(0.10)), 2)
        .where(dnbr.gte(0.10).And(dnbr.lt(0.27)), 3)
        .where(dnbr.gte(0.27).And(dnbr.lt(0.465)), 4)
        .where(dnbr.gte(0.465).And(dnbr.lt(0.66)), 5)
        .where(dnbr.gte(0.66), 6)
        .updateMask(dnbr.mask())
        .rename("severity")
        .toByte()
    )


def start_geotiff_export(
    image,
    description,
    drive_folder,
    region,
    scale,
    max_pixels,
):
    """Mengirim satu task ekspor GeoTIFF ke Google Drive."""
    task = ee.batch.Export.image.toDrive(
        image=image,
        description=description,
        folder=drive_folder,
        fileNamePrefix=description,
        region=region,
        scale=scale,
        maxPixels=max_pixels,
        fileFormat="GeoTIFF",
    )
    task.start()
    return task


def submit_dnbr_exports(
    province_name,
    year,
    months,
    drive_folder,
    scale=20,
    max_pixels=1e13,
    project_id=None,
):
    """
    Menghitung dNBR dan mengirim task ekspor untuk setiap pasangan
    bulan berurutan dalam MONTHS.

    Contoh MONTHS = [7, 8, 9] menghasilkan Jul-Aug dan Aug-Sep.
    """
    if len(months) < 2:
        raise ValueError("MONTHS harus berisi minimal dua bulan.")

    if any(not isinstance(month, int) or month < 1 or month > 12
           for month in months):
        raise ValueError("Setiap nilai MONTHS harus integer 1 sampai 12.")

    if months != sorted(set(months)):
        raise ValueError("MONTHS harus unik dan berurutan menaik.")

    initialise_earth_engine(project_id)
    aoi = get_province(province_name)

    monthly_nbr = {}

    for month in months:
        result = calculate_monthly_nbr(year, month, aoi)
        monthly_nbr[month] = result
        print(
            f"{result['label']} {year}: "
            f"{result['image_count']} citra Sentinel-2"
        )

    province_filename = province_name.replace(" ", "_")
    tasks = []

    for index in range(len(months) - 1):
        pre_month = months[index]
        post_month = months[index + 1]

        pre = monthly_nbr[pre_month]
        post = monthly_nbr[post_month]

        period = f"{pre['label']}-{post['label']}"

        # dNBR = NBR bulan sebelumnya - NBR bulan berikutnya
        dnbr = (
            pre["nbr"]
            .subtract(post["nbr"])
            .rename("dNBR")
        )

        severity = reclassify_dnbr(dnbr)

        output_name = (
            f"Reclassified_dNBR_{period}_{province_filename}"
        )

        task = start_geotiff_export(
            image=severity,
            description=output_name,
            drive_folder=drive_folder,
            region=aoi,
            scale=scale,
            max_pixels=max_pixels,
        )

        tasks.append({
            "task": task,
            "output_name": output_name,
            "started_at": time.time(),
        })

        print(
            f"Export dikirim: {output_name} | Task ID: {task.id}"
        )

    return tasks


# ============================================================
# WAIT FOR EARTH ENGINE EXPORT TASKS
# ============================================================

def wait_for_export(task_info, poll_seconds=30):
    """Menunggu task EE sampai selesai atau gagal."""
    task = task_info["task"]
    output_name = task_info["output_name"]

    while True:
        status = task.status()
        state = status.get("state", "UNKNOWN")

        print(f"Status {output_name}: {state}")

        if state == "COMPLETED":
            return

        if state in ("FAILED", "CANCELLED"):
            message = status.get("error_message", "Tidak ada detail error.")
            raise RuntimeError(
                f"Export {output_name} {state}: {message}"
            )

        time.sleep(poll_seconds)


# ============================================================
# GOOGLE DRIVE DOWNLOAD
# ============================================================

def find_exported_drive_files(
    drive_service,
    output_name,
    drive_folder,
    started_at,
):
    """
    Mencari file hasil export di Google Drive.
    Hasil dicocokkan berdasarkan nama file dan waktu task dimulai.
    """
    folder_query = (
        "mimeType='application/vnd.google-apps.folder' "
        f"and name='{drive_folder}' and trashed=false"
    )

    folder_response = drive_service.files().list(
        q=folder_query,
        spaces="drive",
        fields="files(id, name)",
        pageSize=100,
    ).execute()

    folders = folder_response.get("files", [])

    if not folders:
        return []

    folder_ids = {folder["id"] for folder in folders}
    matching_files = []

    for folder_id in folder_ids:
        query = (
            f"'{folder_id}' in parents and trashed=false "
            f"and name contains '{output_name}'"
        )

        response = drive_service.files().list(
            q=query,
            spaces="drive",
            fields="files(id, name, mimeType, createdTime, size)",
            pageSize=100,
            orderBy="createdTime desc",
        ).execute()

        for file_info in response.get("files", []):
            if file_info.get("mimeType") == "application/vnd.google-apps.folder":
                continue

            matching_files.append(file_info)

    # Hindari mengambil file lama dari eksekusi sebelumnya.
    recent_files = []
    for file_info in matching_files:
        created_time = file_info.get("createdTime")
        if created_time:
            # Waktu createdTime dari Drive berbentuk ISO UTC.
            from datetime import datetime
            created_timestamp = datetime.fromisoformat(
                created_time.replace("Z", "+00:00")
            ).timestamp()

            if created_timestamp >= started_at - 120:
                recent_files.append(file_info)

    return recent_files


def wait_for_drive_file(
    drive_service,
    output_name,
    drive_folder,
    started_at,
    timeout_seconds=1800,
    poll_seconds=15,
):
    """Menunggu sampai file hasil export muncul di Google Drive."""
    start_wait = time.time()

    while time.time() - start_wait < timeout_seconds:
        files = find_exported_drive_files(
            drive_service=drive_service,
            output_name=output_name,
            drive_folder=drive_folder,
            started_at=started_at,
        )

        if files:
            return files

        print(f"Menunggu file muncul di Google Drive: {output_name}")
        time.sleep(poll_seconds)

    raise TimeoutError(
        f"File {output_name} belum ditemukan di Google Drive "
        f"setelah {timeout_seconds} detik."
    )


def download_drive_file(drive_service, file_id, destination):
    """Mengunduh satu file Google Drive ke komputer."""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)

    request = drive_service.files().get_media(fileId=file_id)

    with io.FileIO(destination, "wb") as file_handle:
        downloader = MediaIoBaseDownload(file_handle, request)
        done = False

        while not done:
            status, done = downloader.next_chunk()
            if status:
                print(
                    f"Download {destination.name}: "
                    f"{int(status.progress() * 100)}%"
                )

    return destination


def download_completed_exports(
    tasks_info,
    drive_folder,
    output_dir,
    credentials_file,
    token_file,
):
    """Menunggu seluruh export, lalu mengunduh GeoTIFF ke folder lokal."""
    drive_service = initialise_drive(
        credentials_file=credentials_file,
        token_file=token_file,
    )

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    downloaded_paths = []

    for task_info in tasks_info:
        wait_for_export(task_info)

        files = wait_for_drive_file(
            drive_service=drive_service,
            output_name=task_info["output_name"],
            drive_folder=drive_folder,
            started_at=task_info["started_at"],
        )

        for file_info in files:
            local_path = output_dir / file_info["name"]

            download_drive_file(
                drive_service=drive_service,
                file_id=file_info["id"],
                destination=local_path,
            )

            downloaded_paths.append(local_path)
            print(f"File tersimpan: {local_path}")

    return downloaded_paths
