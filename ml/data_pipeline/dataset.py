"""
PyTorch Dataset and Preprocessing Pipeline for PTB-XL v1.0.3 (100 Hz, 12 leads).

Tensor Conventions:
  Signal shape: (Batch, Channels, Length) -> (B, 12, 1000)
  Target shape: (Batch, NumClasses) -> (B, 5) in fixed order [NORM, MI, STTC, CD, HYP]
  Dtypes: torch.float32 for both signals and multi-hot targets.

Normalization:
  - 'dataset': lead-wise z-score normalization using parameters fitted strictly on Folds 1–8.
  - 'instance': per-record lead-wise z-score normalization.
  - 'none': unnormalized raw signal in millivolts (mV).
"""

import ast
import json
import logging
import os
import numpy as np
import pandas as pd
import torch
from torch.utils.data import Dataset, DataLoader
import wfdb

from ml.data_pipeline.audit_labels import TARGET_CLASSES, CLASS_TO_INDEX, encode_multihot

logger = logging.getLogger(__name__)

DEFAULT_DATA_DIR = os.path.abspath("data/raw/ptb-xl")
NORM_STATS_PATH = os.path.join(os.path.dirname(__file__), "norm_stats.json")


def load_norm_stats(path=NORM_STATS_PATH):
    """Load pre-computed lead-wise normalization statistics fitted on training folds 1–8."""
    if os.path.exists(path):
        with open(path, "r") as f:
            stats = json.load(f)
        means = np.array(stats["means"], dtype=np.float32)[:, None]  # (12, 1)
        stds = np.array(stats["stds"], dtype=np.float32)[:, None]    # (12, 1)
        return means, stds
    else:
        # Fallback to zero-mean, unit-variance if stats file not found
        logger.warning(f"Normalization stats file not found at {path}, using identity normalization.")
        return np.zeros((12, 1), dtype=np.float32), np.ones((12, 1), dtype=np.float32)


def preprocess_signal(signal: np.ndarray, norm_method: str = "dataset", norm_params=None) -> np.ndarray:
    """
    Validate, normalize, and transpose 12-lead ECG signal.

    Args:
        signal: numpy array of shape (1000, 12) from WFDB record in mV.
        norm_method: 'dataset' (Folds 1-8 stats), 'instance' (per-record), or 'none'.
        norm_params: tuple of (means, stds) for 'dataset' normalization.

    Returns:
        numpy array of shape (12, 1000) with dtype np.float32 (Channels, Length).
    """
    if not isinstance(signal, np.ndarray):
        raise TypeError(f"Expected numpy.ndarray, got {type(signal)}")

    if signal.shape != (1000, 12):
        raise ValueError(f"Expected signal shape (1000, 12), got {signal.shape}")

    # Check for NaNs and Infs
    if np.isnan(signal).any():
        raise ValueError("Signal contains NaN values.")
    if np.isinf(signal).any():
        raise ValueError("Signal contains infinite values.")

    # Transpose from (Length=1000, Channels=12) to (Channels=12, Length=1000)
    sig_ch_first = signal.T.astype(np.float32)  # (12, 1000)

    if norm_method == "dataset":
        if norm_params is None:
            norm_params = load_norm_stats()
        means, stds = norm_params
        sig_norm = (sig_ch_first - means) / (stds + 1e-6)
    elif norm_method == "instance":
        mean = np.mean(sig_ch_first, axis=1, keepdims=True)
        std = np.std(sig_ch_first, axis=1, keepdims=True)
        sig_norm = (sig_ch_first - mean) / (std + 1e-6)
    elif norm_method == "none":
        sig_norm = sig_ch_first
    else:
        raise ValueError(f"Unknown norm_method: '{norm_method}'. Choose 'dataset', 'instance', or 'none'.")

    return sig_norm


class PTBXLDataset(Dataset):
    """
    Memory-efficient PyTorch Dataset for PTB-XL ECG records.
    """

    def __init__(
        self,
        df: pd.DataFrame,
        data_dir: str = DEFAULT_DATA_DIR,
        diag_map: dict = None,
        norm_method: str = "dataset",
        norm_params=None,
        cache_in_memory: bool = False,
    ):
        self.data_dir = data_dir
        self.df = df.copy()
        self.norm_method = norm_method
        self.norm_params = norm_params if norm_params is not None else (
            load_norm_stats() if norm_method == "dataset" else None
        )
        self.cache_in_memory = cache_in_memory
        self._cache = {}

        # Parse scp_codes if string
        if isinstance(self.df["scp_codes"].iloc[0], str):
            self.df["parsed_scp"] = self.df["scp_codes"].apply(ast.literal_eval)
        else:
            self.df["parsed_scp"] = self.df["scp_codes"]

        # Load diagnostic mapping if not provided
        if diag_map is None:
            scp_path = os.path.join(data_dir, "scp_statements.csv")
            df_scp = pd.read_csv(scp_path, index_col=0)
            self.diag_map = df_scp[df_scp["diagnostic"] == 1.0]["diagnostic_class"].to_dict()
        else:
            self.diag_map = diag_map

        # Precompute multi-hot labels for instant indexing
        self.labels = np.stack(
            self.df["parsed_scp"].apply(lambda d: encode_multihot(d, self.diag_map)).values
        ).astype(np.float32)

        self.rel_paths = self.df["filename_lr"].tolist()
        self.ecg_ids = self.df.index.tolist()

    def __len__(self) -> int:
        return len(self.df)

    def __getitem__(self, idx: int) -> dict:
        if self.cache_in_memory and idx in self._cache:
            return self._cache[idx]

        rel_path = self.rel_paths[idx]
        ecg_id = self.ecg_ids[idx]
        full_path = os.path.join(self.data_dir, rel_path)

        try:
            record = wfdb.rdrecord(full_path)
            raw_sig = record.p_signal
            sig_tensor = preprocess_signal(raw_sig, self.norm_method, self.norm_params)
        except Exception as e:
            logger.error(f"Error loading ECG record {ecg_id} at {full_path}: {e}")
            raise RuntimeError(f"Failed to load ECG ID {ecg_id}: {e}")

        target_tensor = self.labels[idx]

        item = {
            "signal": torch.from_numpy(sig_tensor),           # shape (12, 1000)
            "target": torch.from_numpy(target_tensor),         # shape (5,)
            "ecg_id": ecg_id,
        }
        if self.cache_in_memory:
            self._cache[idx] = item
        return item


class FastTensorDataset(Dataset):
    """Zero-overhead in-memory dataset loaded from pre-cached tensors."""

    def __init__(self, signals: torch.Tensor, targets: torch.Tensor, ecg_ids: list):
        self.signals = signals
        self.targets = targets
        self.ecg_ids = ecg_ids

    def __len__(self) -> int:
        return len(self.signals)

    def __getitem__(self, idx: int) -> dict:
        return {
            "signal": self.signals[idx],
            "target": self.targets[idx],
            "ecg_id": self.ecg_ids[idx],
        }


def get_ptbxl_dataloaders(
    data_dir: str = DEFAULT_DATA_DIR,
    batch_size: int = 64,
    num_workers: int = 0,
    norm_method: str = "dataset",
    cache_in_memory: bool = False,
    use_cache: bool = True,
):
    """
    Create official Train, Validation, and Test DataLoaders.
    Train: Folds 1–8 (17,418 records)
    Val:   Fold 9 (2,183 records)
    Test:  Fold 10 (2,198 records) — FROZEN
    """
    train_cache_path = os.path.abspath("data/processed/ptbxl_train_cache.pt")
    val_cache_path = os.path.abspath("data/processed/ptbxl_val_cache.pt")

    if use_cache and os.path.exists(train_cache_path) and os.path.exists(val_cache_path):
        train_data = torch.load(train_cache_path, weights_only=False)
        val_data = torch.load(val_cache_path, weights_only=False)

        train_ds = FastTensorDataset(train_data["signals"], train_data["targets"], train_data["ecg_ids"])
        val_ds = FastTensorDataset(val_data["signals"], val_data["targets"], val_data["ecg_ids"])
    else:
        db_path = os.path.join(data_dir, "ptbxl_database.csv")
        df = pd.read_csv(db_path, index_col="ecg_id")

        train_df = df[df["strat_fold"].between(1, 8)]
        val_df = df[df["strat_fold"] == 9]

        norm_params = load_norm_stats() if norm_method == "dataset" else None

        train_ds = PTBXLDataset(
            train_df, data_dir=data_dir, norm_method=norm_method, norm_params=norm_params, cache_in_memory=cache_in_memory
        )
        val_ds = PTBXLDataset(
            val_df, data_dir=data_dir, norm_method=norm_method, norm_params=norm_params, cache_in_memory=cache_in_memory
        )

    # Test dataset is ALWAYS loaded via PTBXLDataset (never cached, never modified)
    db_path = os.path.join(data_dir, "ptbxl_database.csv")
    df = pd.read_csv(db_path, index_col="ecg_id")
    test_df = df[df["strat_fold"] == 10]
    norm_params = load_norm_stats() if norm_method == "dataset" else None
    test_ds = PTBXLDataset(
        test_df, data_dir=data_dir, norm_method=norm_method, norm_params=norm_params, cache_in_memory=False
    )

    train_loader = DataLoader(
        train_ds, batch_size=batch_size, shuffle=True, num_workers=num_workers, pin_memory=torch.cuda.is_available()
    )
    val_loader = DataLoader(
        val_ds, batch_size=batch_size, shuffle=False, num_workers=num_workers, pin_memory=torch.cuda.is_available()
    )
    test_loader = DataLoader(
        test_ds, batch_size=batch_size, shuffle=False, num_workers=num_workers, pin_memory=torch.cuda.is_available()
    )

    return train_loader, val_loader, test_loader


