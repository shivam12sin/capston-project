"""
Prepares fast disk cache tensors for PTB-XL Train (Folds 1-8) and Validation (Fold 9).

This eliminates the repeated per-file NTFS disk seek bottleneck across 19,601 files,
enabling models to load in ~1 second and train in ~5 seconds per epoch on the GPU.

Raw data in data/raw/ptb-xl/ remains 100% untouched.
Test set (Fold 10) is strictly excluded and preserved.
"""

import os
import sys
import time
import torch
import numpy as np
import pandas as pd

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from concurrent.futures import ThreadPoolExecutor
from ml.data_pipeline.dataset import PTBXLDataset, load_norm_stats, DEFAULT_DATA_DIR, preprocess_signal
from ml.data_pipeline.audit_labels import TARGET_CLASSES, encode_multihot
import wfdb
import ast

PROCESSED_DIR = os.path.abspath("data/processed")
TRAIN_CACHE_PATH = os.path.join(PROCESSED_DIR, "ptbxl_train_cache.pt")
VAL_CACHE_PATH = os.path.join(PROCESSED_DIR, "ptbxl_val_cache.pt")


def load_single_record(args):
    idx, rel_path, ecg_id, target_vec, norm_params = args
    full_path = os.path.join(DEFAULT_DATA_DIR, rel_path)
    record = wfdb.rdrecord(full_path)
    sig_norm = preprocess_signal(record.p_signal, norm_method="dataset", norm_params=norm_params)
    return idx, sig_norm, target_vec, ecg_id


def cache_split(df_subset, split_name: str, output_path: str, max_workers: int = 8):
    """Multi-threaded loading of split records, preprocessing, and saving unified tensor dict."""
    print(f"Caching {split_name} split ({len(df_subset)} records) with {max_workers} workers...")
    t0 = time.time()

    # Load diagnostic mapping
    scp_path = os.path.join(DEFAULT_DATA_DIR, "scp_statements.csv")
    df_scp = pd.read_csv(scp_path, index_col=0)
    diag_map = df_scp[df_scp["diagnostic"] == 1.0]["diagnostic_class"].to_dict()

    norm_params = load_norm_stats()

    df_copy = df_subset.copy()
    if isinstance(df_copy["scp_codes"].iloc[0], str):
        df_copy["parsed_scp"] = df_copy["scp_codes"].apply(ast.literal_eval)
    else:
        df_copy["parsed_scp"] = df_copy["scp_codes"]

    labels = np.stack(
        df_copy["parsed_scp"].apply(lambda d: encode_multihot(d, diag_map)).values
    ).astype(np.float32)

    rel_paths = df_copy["filename_lr"].tolist()
    ecg_ids = df_copy.index.tolist()
    num_records = len(df_copy)

    signals = torch.empty((num_records, 12, 1000), dtype=torch.float32)
    targets = torch.from_numpy(labels)

    tasks = [
        (i, rel_paths[i], ecg_ids[i], labels[i], norm_params)
        for i in range(num_records)
    ]

    completed = 0
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        for idx, sig_norm, _, _ in executor.map(load_single_record, tasks):
            signals[idx] = torch.from_numpy(sig_norm)
            completed += 1
            if completed % 5000 == 0 or completed == num_records:
                print(f"  Processed {completed}/{num_records} records ({time.time() - t0:.1f}s)")

    cache_dict = {
        "signals": signals,
        "targets": targets,
        "ecg_ids": ecg_ids,
        "classes": TARGET_CLASSES,
        "split_name": split_name,
    }

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    torch.save(cache_dict, output_path)
    file_size_mb = os.path.getsize(output_path) / (1024 ** 2)
    print(f"Saved {split_name} cache to {output_path} ({file_size_mb:.1f} MB, {time.time() - t0:.1f}s)")


def build_caches():
    db_path = os.path.join(DEFAULT_DATA_DIR, "ptbxl_database.csv")
    df = pd.read_csv(db_path, index_col="ecg_id")

    train_df = df[df["strat_fold"].between(1, 8)]
    val_df = df[df["strat_fold"] == 9]

    if not os.path.exists(TRAIN_CACHE_PATH):
        cache_split(train_df, "train", TRAIN_CACHE_PATH)
    else:
        print(f"Train cache already exists at {TRAIN_CACHE_PATH}")

    if not os.path.exists(VAL_CACHE_PATH):
        cache_split(val_df, "val", VAL_CACHE_PATH)
    else:
        print(f"Val cache already exists at {VAL_CACHE_PATH}")


if __name__ == "__main__":
    build_caches()
