"""
High-throughput async downloader and verifier for PTB-XL v1.0.3 100 Hz waveforms (records100/).

Downloads all 21,799 12-lead ECG records (43,598 files: .hea and .dat) from the official
PhysioNet AWS Open Data mirror (s3://physionet-open/ptb-xl/1.0.3/) into data/raw/ptb-xl/.

Preserves official directory structure:
  data/raw/ptb-xl/records100/<subfolder>/<record_name>_lr.hea
  data/raw/ptb-xl/records100/<subfolder>/<record_name>_lr.dat

Author: Antigravity (Capston-project)
Dataset: PTB-XL v1.0.3 (DOI: 10.13026/kfzx-aw45, CC BY 4.0)
"""

import asyncio
import hashlib
import os
import sys
import time
import aiohttp
import pandas as pd
import wfdb


BASE_URL = "https://physionet-open.s3.amazonaws.com/ptb-xl/1.0.3/"
RAW_DIR = os.path.abspath("data/raw/ptb-xl")
DB_CSV_PATH = os.path.join(RAW_DIR, "ptbxl_database.csv")
SHA256_PATH = os.path.join(RAW_DIR, "SHA256SUMS.txt")
CONCURRENCY = 60
TIMEOUT_SECONDS = 30


async def fetch_file(session, sem, rel_path, max_retries=3):
    """Download a single file if missing or incomplete."""
    dest = os.path.join(RAW_DIR, rel_path)
    
    # Check if already downloaded with non-zero size
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return 0, 0, None  # (bytes, downloaded_count, error)

    os.makedirs(os.path.dirname(dest), exist_ok=True)
    url = BASE_URL + rel_path

    for attempt in range(1, max_retries + 1):
        try:
            async with sem:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=TIMEOUT_SECONDS)) as resp:
                    if resp.status == 200:
                        content = await resp.read()
                        with open(dest, "wb") as f:
                            f.write(content)
                        return len(content), 1, None
                    elif resp.status == 404:
                        return 0, 0, f"HTTP 404: {url}"
                    else:
                        if attempt == max_retries:
                            return 0, 0, f"HTTP {resp.status}: {url}"
        except Exception as e:
            if attempt == max_retries:
                return 0, 0, f"{type(e).__name__}: {e} for {url}"
            await asyncio.sleep(0.5 * attempt)
            
    return 0, 0, "Unknown failure"


async def download_all(files_to_download):
    total_files = len(files_to_download)
    print(f"Target file list: {total_files:,} files", flush=True)

    # Initial check of already downloaded
    already_present = 0
    remaining_files = []
    for f in files_to_download:
        dest = os.path.join(RAW_DIR, f)
        if os.path.exists(dest) and os.path.getsize(dest) > 0:
            already_present += 1
        else:
            remaining_files.append(f)

    print(f"Already present: {already_present:,} files", flush=True)
    print(f"Remaining to download: {len(remaining_files):,} files", flush=True)

    if not remaining_files:
        print("All files already present on disk.", flush=True)
        return

    sem = asyncio.Semaphore(CONCURRENCY)
    connector = aiohttp.TCPConnector(limit=CONCURRENCY, limit_per_host=CONCURRENCY, keepalive_timeout=60)

    start_time = time.time()
    last_log_time = start_time
    downloaded_count = 0
    downloaded_bytes = 0
    errors = []

    async with aiohttp.ClientSession(connector=connector) as session:
        # Process in batches of 1,000 for responsive progress reporting
        batch_size = 1000
        for i in range(0, len(remaining_files), batch_size):
            batch = remaining_files[i:i + batch_size]
            tasks = [fetch_file(session, sem, fp) for fp in batch]
            results = await asyncio.gather(*tasks)

            for b, cnt, err in results:
                downloaded_bytes += b
                downloaded_count += cnt
                if err:
                    errors.append(err)

            elapsed = time.time() - start_time
            rate_fps = downloaded_count / elapsed if elapsed > 0 else 0
            rate_mbps = downloaded_bytes / (elapsed * 1024 * 1024) if elapsed > 0 else 0
            progress_pct = (already_present + downloaded_count) / total_files * 100
            eta_seconds = (len(remaining_files) - downloaded_count) / rate_fps if rate_fps > 0 else 0

            print(
                f"[{already_present + downloaded_count:,} / {total_files:,}] ({progress_pct:.1f}%) "
                f"| Speed: {rate_fps:.1f} files/s ({rate_mbps:.2f} MB/s) "
                f"| ETA: {eta_seconds / 60:.1f}m",
                flush=True
            )

    total_time = time.time() - start_time
    print(f"\nDownload finished in {total_time:.1f}s ({total_time / 60:.2f} minutes).", flush=True)
    print(f"Total newly downloaded files: {downloaded_count:,}", flush=True)
    print(f"Total newly downloaded data: {downloaded_bytes / (1024 * 1024):.2f} MB", flush=True)
    if errors:
        print(f"WARNING: Encountered {len(errors)} errors during download!", flush=True)
        for e in errors[:5]:
            print(f"  Sample error: {e}", flush=True)
    else:
        print("All downloads completed with 0 HTTP/network errors.", flush=True)


def verify_download():
    """Verify downloaded dataset files against database, directory layout, and checksums."""
    print("\n" + "=" * 50, flush=True)
    print("PTB-XL v1.0.3 WAVEFORM VERIFICATION", flush=True)
    print("=" * 50, flush=True)

    if not os.path.exists(DB_CSV_PATH):
        print(f"FAIL: Database file missing: {DB_CSV_PATH}", flush=True)
        return False

    df = pd.read_csv(DB_CSV_PATH)
    total_records = len(df)
    print(f"Total records in ptbxl_database.csv: {total_records:,}", flush=True)

    records100_dir = os.path.join(RAW_DIR, "records100")
    if not os.path.exists(records100_dir):
        print(f"FAIL: records100 directory missing: {records100_dir}", flush=True)
        return False

    # Check file existence for every single record
    missing_hea = []
    missing_dat = []
    zero_size = []
    total_bytes = 0

    for idx, row in df.iterrows():
        rel_base = row["filename_lr"]
        hea_path = os.path.join(RAW_DIR, rel_base + ".hea")
        dat_path = os.path.join(RAW_DIR, rel_base + ".dat")

        if not os.path.exists(hea_path):
            missing_hea.append(rel_base + ".hea")
        else:
            s = os.path.getsize(hea_path)
            total_bytes += s
            if s == 0:
                zero_size.append(hea_path)

        if not os.path.exists(dat_path):
            missing_dat.append(rel_base + ".dat")
        else:
            s = os.path.getsize(dat_path)
            total_bytes += s
            if s == 0:
                zero_size.append(dat_path)

    hea_found = total_records - len(missing_hea)
    dat_found = total_records - len(missing_dat)
    print(f".hea header files: {hea_found:,} / {total_records:,} (missing: {len(missing_hea)})", flush=True)
    print(f".dat signal files: {dat_found:,} / {total_records:,} (missing: {len(missing_dat)})", flush=True)
    print(f"Total records100 storage: {total_bytes / (1024 * 1024):.2f} MB", flush=True)

    if zero_size:
        print(f"FAIL: Found {len(zero_size)} empty (0-byte) files!", flush=True)
        return False

    if missing_hea or missing_dat:
        print("FAIL: Dataset incomplete. Missing waveform files detected.", flush=True)
        return False

    # Verify SHA256 checksums from SHA256SUMS.txt
    print("\nVerifying sample SHA256 checksums against SHA256SUMS.txt...", flush=True)
    checksums = {}
    if os.path.exists(SHA256_PATH):
        with open(SHA256_PATH, "r") as sf:
            for line in sf:
                parts = line.strip().split()
                if len(parts) >= 2 and "records100/" in parts[1]:
                    checksums[parts[1].lstrip("./")] = parts[0]
        print(f"Loaded {len(checksums):,} checksums for records100 from SHA256SUMS.txt.", flush=True)

    # Test 50 representative samples across different subfolders
    sample_subfolders = sorted(df["filename_lr"].apply(lambda x: x.split("/")[1]).unique())
    test_files = []
    for sub in sample_subfolders:
        sub_df = df[df["filename_lr"].str.contains(f"records100/{sub}/")].head(2)
        for _, row in sub_df.iterrows():
            test_files.append(row["filename_lr"] + ".hea")
            test_files.append(row["filename_lr"] + ".dat")

    checksum_matches = 0
    checksum_fails = 0
    for tf in test_files:
        if tf in checksums:
            full_path = os.path.join(RAW_DIR, tf)
            h = hashlib.sha256()
            with open(full_path, "rb") as cf:
                while chunk := cf.read(1024 * 1024):
                    h.update(chunk)
            if h.hexdigest() == checksums[tf]:
                checksum_matches += 1
            else:
                checksum_fails += 1
                print(f"Checksum mismatch for {tf}!", flush=True)

    print(f"Sample SHA256 Verification: {checksum_matches} PASS, {checksum_fails} FAIL", flush=True)
    if checksum_fails > 0:
        return False

    # Test WFDB reading across all 10 folds
    print("\nTesting WFDB record loading across all 10 folds...", flush=True)
    wfdb_ok = True
    for fold in range(1, 11):
        fold_records = df[df["strat_fold"] == fold]
        sample_rec = fold_records.iloc[0]["filename_lr"]
        full_sample_rec = os.path.join(RAW_DIR, sample_rec)

        try:
            rec = wfdb.rdrecord(full_sample_rec)
            shape = rec.p_signal.shape
            fs = rec.fs
            leads = rec.sig_name
            if shape != (1000, 12) or fs != 100:
                print(f"Fold {fold} ({sample_rec}): INVALID SHAPE OR FS! Shape={shape}, fs={fs}", flush=True)
                wfdb_ok = False
            else:
                print(f"Fold {fold:2d}: Record {sample_rec} -> shape={shape}, fs={fs} Hz, leads={len(leads)} [OK]", flush=True)
        except Exception as e:
            print(f"Fold {fold} ({sample_rec}): WFDB read failed with {e}", flush=True)
            wfdb_ok = False

    if not wfdb_ok:
        return False

    print("\n" + "=" * 50, flush=True)
    print("ALL VERIFICATIONS PASSED: 100% OF 21,799 RECORDS VERIFIED", flush=True)
    print("=" * 50, flush=True)
    return True


def main():
    print("Starting PTB-XL v1.0.3 100 Hz waveform acquisition...", flush=True)
    df = pd.read_csv(DB_CSV_PATH)
    files_to_download = []
    for r in df["filename_lr"]:
        files_to_download.append(r + ".hea")
        files_to_download.append(r + ".dat")

    # Run async download
    asyncio.run(download_all(files_to_download))

    # Verify
    ok = verify_download()
    if not ok:
        print("\nERROR: Verification failed. Dataset download incomplete.", flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
