"""
Download, extract, and verify PTB-XL v1.0.3 ECG dataset from PhysioNet.

Official URL: https://physionet.org/content/ptb-xl/1.0.3/
DOI: 10.13026/kfzx-aw45
License: CC BY 4.0 (Open Access)
"""

import hashlib
import os
import shutil
import sys
import time
import zipfile
import requests


DATASET_ZIP_URL = "https://physionet.org/content/ptb-xl/get-zip/1.0.3/"
RAW_DIR = os.path.abspath("data/raw")
TARGET_DIR = os.path.join(RAW_DIR, "ptb-xl")
ZIP_PATH = os.path.join(RAW_DIR, "ptbxl_v103_download.zip")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
}


def download_file(url: str, dest_path: str, chunk_size: int = 1024 * 1024):
    """Download a file with HTTP Range resume support and progress output."""
    existing_size = os.path.getsize(dest_path) if os.path.exists(dest_path) else 0
    headers = dict(HEADERS)
    if existing_size > 0:
        headers["Range"] = f"bytes={existing_size}-"
        print(f"Resuming download from byte {existing_size:,}...", flush=True)

    session = requests.Session()
    response = session.get(url, headers=headers, stream=True, timeout=30)

    if response.status_code == 416:
        print("Range not satisfiable; checking if file is already complete.", flush=True)
        return dest_path
    response.raise_for_status()

    total_size = int(response.headers.get("content-length", 0)) + existing_size
    mode = "ab" if existing_size > 0 and response.status_code == 206 else "wb"
    if mode == "wb":
        existing_size = 0

    downloaded = existing_size
    start_time = time.time()
    last_log_time = start_time
    last_log_bytes = downloaded

    print(f"Downloading to {dest_path}", flush=True)
    print(f"Total size: {total_size / (1024*1024):.1f} MB ({total_size:,} bytes)", flush=True)

    with open(dest_path, mode) as f:
        for chunk in response.iter_content(chunk_size=chunk_size):
            if chunk:
                f.write(chunk)
                downloaded += len(chunk)
                current_time = time.time()
                # Log and flush every ~5 seconds or ~50 MB
                if current_time - last_log_time >= 5.0 or (downloaded - last_log_bytes) >= 50 * 1024 * 1024:
                    f.flush()
                    elapsed = current_time - start_time
                    speed_mbps = (downloaded - existing_size) / (elapsed * 1024 * 1024) if elapsed > 0 else 0
                    pct = (downloaded / total_size * 100) if total_size > 0 else 0
                    print(
                        f"Progress: {downloaded / (1024*1024):.1f} / {total_size / (1024*1024):.1f} MB "
                        f"({pct:.1f}%) at {speed_mbps:.2f} MB/s",
                        flush=True
                    )
                    last_log_time = current_time
                    last_log_bytes = downloaded

    elapsed = time.time() - start_time
    print(f"Download complete: {downloaded:,} bytes in {elapsed:.1f}s", flush=True)
    return dest_path


def extract_zip(zip_path: str, extract_to: str):
    """Extract zip archive, flattening any top-level wrapper folder into extract_to."""
    os.makedirs(extract_to, exist_ok=True)
    print(f"Extracting {zip_path} to {extract_to}...", flush=True)

    with zipfile.ZipFile(zip_path, "r") as zf:
        members = zf.namelist()
        common_prefix = ""
        first_member = members[0]
        if "/" in first_member:
            prefix = first_member.split("/")[0] + "/"
            if all(m.startswith(prefix) or m == prefix[:-1] for m in members):
                common_prefix = prefix
                print(f"Detected internal wrapper prefix: {common_prefix}", flush=True)

        total = len(members)
        print(f"Archive contains {total} members. Unpacking...", flush=True)
        last_pct = -1
        for i, member in enumerate(members):
            target_rel = member[len(common_prefix):] if common_prefix and member.startswith(common_prefix) else member
            if not target_rel or target_rel.endswith("/"):
                os.makedirs(os.path.join(extract_to, target_rel), exist_ok=True)
                continue

            target_file = os.path.join(extract_to, target_rel)
            os.makedirs(os.path.dirname(target_file), exist_ok=True)
            with zf.open(member) as source, open(target_file, "wb") as target:
                shutil.copyfileobj(source, target)

            pct = int((i + 1) / total * 100)
            if pct % 20 == 0 and pct != last_pct:
                print(f"Extraction progress: {pct}% ({i+1}/{total} files)", flush=True)
                last_pct = pct

    print("Extraction complete.", flush=True)


def verify_sha256(file_path: str, expected_hash: str):
    """Calculate and compare SHA256 checksum of a file."""
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    actual_hash = h.hexdigest()
    match = actual_hash.lower() == expected_hash.lower()
    return match, actual_hash


def verify_dataset(target_dir: str):
    """Verify presence of core dataset files and checksums."""
    print("\n=== DATASET VERIFICATION ===", flush=True)
    required_files = [
        "ptbxl_database.csv",
        "scp_statements.csv",
        "RECORDS",
        "SHA256SUMS.txt",
    ]
    required_dirs = ["records100", "records500"]

    all_ok = True
    for f in required_files:
        p = os.path.join(target_dir, f)
        exists = os.path.isfile(p)
        size = os.path.getsize(p) if exists else 0
        status = "OK" if exists else "MISSING"
        print(f"[{status}] File: {f} ({size:,} bytes)", flush=True)
        if not exists:
            all_ok = False

    for d in required_dirs:
        p = os.path.join(target_dir, d)
        exists = os.path.isdir(p)
        count = len(os.listdir(p)) if exists else 0
        status = "OK" if exists else "MISSING"
        print(f"[{status}] Directory: {d} ({count} subfolders/items)", flush=True)
        if not exists:
            all_ok = False

    sums_path = os.path.join(target_dir, "SHA256SUMS.txt")
    if os.path.isfile(sums_path):
        print("\nVerifying checksums from SHA256SUMS.txt:", flush=True)
        checksum_map = {}
        with open(sums_path, "r") as f:
            for line in f:
                parts = line.strip().split()
                if len(parts) >= 2:
                    h, name = parts[0], parts[1].lstrip("./")
                    checksum_map[name] = h

        for key_file in ["ptbxl_database.csv", "scp_statements.csv"]:
            if key_file in checksum_map:
                fpath = os.path.join(target_dir, key_file)
                match, actual = verify_sha256(fpath, checksum_map[key_file])
                status = "PASS" if match else "FAIL"
                print(f"[{status}] SHA256 for {key_file}: {actual[:16]}... (matches official checksum: {match})", flush=True)
                if not match:
                    all_ok = False
            else:
                print(f"[SKIP] {key_file} not found in SHA256SUMS.txt mapping", flush=True)

    db_csv = os.path.join(target_dir, "ptbxl_database.csv")
    scp_csv = os.path.join(target_dir, "scp_statements.csv")
    if os.path.isfile(db_csv) and os.path.isfile(scp_csv):
        import pandas as pd
        df_db = pd.read_csv(db_csv)
        df_scp = pd.read_csv(scp_csv)
        print(f"\nMetadata inspection:", flush=True)
        print(f"- ptbxl_database.csv rows: {len(df_db):,} (expected: 21,837)", flush=True)
        print(f"- ptbxl_database.csv unique patients: {df_db['patient_id'].nunique():,} (expected: ~18,869)", flush=True)
        print(f"- scp_statements.csv rows: {len(df_scp):,} (expected: 71 statements)", flush=True)
        print(f"- Official fold distribution in ptbxl_database.csv:", flush=True)
        fold_counts = df_db["strat_fold"].value_counts().sort_index().to_dict()
        for fold, cnt in fold_counts.items():
            print(f"  Fold {fold}: {cnt:,} records", flush=True)

    return all_ok


def main():
    os.makedirs(RAW_DIR, exist_ok=True)

    # Clean up empty or broken downloads if any
    if os.path.isfile(ZIP_PATH) and os.path.getsize(ZIP_PATH) == 0:
        os.remove(ZIP_PATH)

    # 1. Check if already extracted and verified
    if os.path.isdir(TARGET_DIR) and os.path.isfile(os.path.join(TARGET_DIR, "ptbxl_database.csv")):
        print(f"PTB-XL directory already found at {TARGET_DIR}.", flush=True)
        ok = verify_dataset(TARGET_DIR)
        if ok:
            print("\nDataset already present and verified. No re-download needed.", flush=True)
            return

    # 2. Download zip
    print("Starting PTB-XL v1.0.3 dataset download...", flush=True)
    download_file(DATASET_ZIP_URL, ZIP_PATH)

    # 3. Extract zip
    extract_zip(ZIP_PATH, TARGET_DIR)

    # 4. Verify dataset
    ok = verify_dataset(TARGET_DIR)

    # 5. Clean up zip to save 1.7 GB disk space if verified
    if ok and os.path.isfile(ZIP_PATH):
        print(f"Cleaning up temporary archive {ZIP_PATH} to conserve disk space...", flush=True)
        os.remove(ZIP_PATH)
        print("Archive removed successfully.", flush=True)

    if ok:
        print("\n==========================================", flush=True)
        print("PTB-XL v1.0.3 DOWNLOAD AND VERIFICATION SUCCEEDED", flush=True)
        print("==========================================", flush=True)
    else:
        print("\n==========================================", flush=True)
        print("VERIFICATION FAILED: Check missing files above", flush=True)
        print("==========================================", flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
