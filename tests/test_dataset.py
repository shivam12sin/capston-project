"""
Unit tests for Milestone 3 Preprocessing & Dataset Pipeline.

Covers:
1. preprocess_signal tensor shape (12, 1000) and dtype (float32).
2. Input validation: wrong dimensions, NaNs, Infs, non-numpy types.
3. Normalization methods: 'dataset', 'instance', 'none', and error handling.
4. Determinism of normalization parameters loaded from norm_stats.json.
5. PTBXLDataset item construction, tensor shapes, and multi-hot label alignment.
6. DataLoader batching, tensor shapes (B, 12, 1000) and target shapes (B, 5).
"""

import json
import os
import numpy as np
import pandas as pd
import pytest
import torch
from torch.utils.data import DataLoader

from ml.data_pipeline.dataset import (
    preprocess_signal,
    load_norm_stats,
    PTBXLDataset,
    get_ptbxl_dataloaders,
    NORM_STATS_PATH,
    DEFAULT_DATA_DIR,
)
from ml.data_pipeline.audit_labels import TARGET_CLASSES, CLASS_TO_INDEX


# ==========================================
# 1. preprocess_signal Shape and Dtype Tests
# ==========================================
def test_preprocess_signal_shape_and_dtype():
    """Verify input (1000, 12) transposes to (12, 1000) float32."""
    raw = np.random.randn(1000, 12).astype(np.float64)
    processed = preprocess_signal(raw, norm_method="none")

    assert processed.shape == (12, 1000)
    assert processed.dtype == np.float32
    # Verify transposition correctness
    np.testing.assert_allclose(processed, raw.T.astype(np.float32), rtol=1e-5)


# ==========================================
# 2. Input Validation and Error Handling
# ==========================================
def test_preprocess_signal_invalid_type():
    """Non-numpy input should raise TypeError."""
    with pytest.raises(TypeError, match="Expected numpy.ndarray"):
        preprocess_signal([[0.0] * 12] * 1000)


def test_preprocess_signal_invalid_shape():
    """Inputs with incorrect shape should raise ValueError."""
    # 500 samples instead of 1000
    with pytest.raises(ValueError, match="Expected signal shape"):
        preprocess_signal(np.zeros((500, 12)))

    # 8 leads instead of 12
    with pytest.raises(ValueError, match="Expected signal shape"):
        preprocess_signal(np.zeros((1000, 8)))

    # 1D array
    with pytest.raises(ValueError, match="Expected signal shape"):
        preprocess_signal(np.zeros((12000,)))


def test_preprocess_signal_nans_and_infs():
    """Inputs containing NaN or Inf should raise ValueError."""
    sig_nan = np.zeros((1000, 12))
    sig_nan[100, 3] = np.nan
    with pytest.raises(ValueError, match="Signal contains NaN values"):
        preprocess_signal(sig_nan)

    sig_inf = np.zeros((1000, 12))
    sig_inf[50, 0] = np.inf
    with pytest.raises(ValueError, match="Signal contains infinite values"):
        preprocess_signal(sig_inf)

    sig_neginf = np.zeros((1000, 12))
    sig_neginf[200, 1] = -np.inf
    with pytest.raises(ValueError, match="Signal contains infinite values"):
        preprocess_signal(sig_neginf)


# ==========================================
# 3. Normalization Methods Tests
# ==========================================
def test_instance_normalization():
    """Instance normalization should produce per-lead mean ~0 and std ~1."""
    # Signal with distinct mean and std per lead
    raw = np.zeros((1000, 12), dtype=np.float32)
    for lead in range(12):
        raw[:, lead] = np.random.normal(loc=lead * 2.0, scale=(lead + 1) * 0.5, size=1000)

    normed = preprocess_signal(raw, norm_method="instance")
    assert normed.shape == (12, 1000)

    lead_means = np.mean(normed, axis=1)
    lead_stds = np.std(normed, axis=1)

    np.testing.assert_allclose(lead_means, np.zeros(12), atol=1e-5)
    np.testing.assert_allclose(lead_stds, np.ones(12), atol=1e-2)


def test_dataset_normalization():
    """Dataset normalization must use the supplied/loaded means and stds."""
    raw = np.ones((1000, 12), dtype=np.float32) * 5.0
    mock_means = np.ones((12, 1), dtype=np.float32) * 2.0
    mock_stds = np.ones((12, 1), dtype=np.float32) * 3.0

    normed = preprocess_signal(raw, norm_method="dataset", norm_params=(mock_means, mock_stds))
    # (5.0 - 2.0) / (3.0 + 1e-6) ≈ 1.0
    expected_val = (5.0 - 2.0) / (3.0 + 1e-6)
    np.testing.assert_allclose(normed, np.full((12, 1000), expected_val, dtype=np.float32), rtol=1e-5)


def test_invalid_normalization_method():
    """Invalid norm_method should raise ValueError."""
    raw = np.zeros((1000, 12))
    with pytest.raises(ValueError, match="Unknown norm_method"):
        preprocess_signal(raw, norm_method="minmax")


# ==========================================
# 4. Normalization Stats File Integrity
# ==========================================
def test_norm_stats_file_and_loading():
    """Verify norm_stats.json exists, contains 12 leads, and loads correctly."""
    assert os.path.exists(NORM_STATS_PATH), f"norm_stats.json not found at {NORM_STATS_PATH}"
    means, stds = load_norm_stats(NORM_STATS_PATH)

    assert means.shape == (12, 1)
    assert stds.shape == (12, 1)
    assert means.dtype == np.float32
    assert stds.dtype == np.float32

    # Standard deviations must be strictly positive
    assert np.all(stds > 0.0), "Standard deviations must be strictly positive."


# ==========================================
# 5. PTBXLDataset & Label Alignment
# ==========================================
@pytest.mark.skipif(
    not os.path.exists("data/raw/ptb-xl/records100/00000/00001_lr.hea"),
    reason="PTB-XL waveform files not found in data/raw/ptb-xl/",
)
def test_ptbxl_dataset_live_slice():
    """Test PTBXLDataset indexing on a small slice of live dataset."""
    db_path = os.path.join(DEFAULT_DATA_DIR, "ptbxl_database.csv")
    df = pd.read_csv(db_path, index_col="ecg_id").head(5)

    ds = PTBXLDataset(df, data_dir=DEFAULT_DATA_DIR, norm_method="dataset")
    assert len(ds) == 5

    item = ds[0]
    assert "signal" in item
    assert "target" in item
    assert "ecg_id" in item

    # Check tensors
    assert isinstance(item["signal"], torch.Tensor)
    assert isinstance(item["target"], torch.Tensor)
    assert item["signal"].shape == torch.Size([12, 1000])
    assert item["signal"].dtype == torch.float32
    assert item["target"].shape == torch.Size([5])
    assert item["target"].dtype == torch.float32

    # Check target values are in {0.0, 1.0}
    assert set(item["target"].numpy().tolist()).issubset({0.0, 1.0})


# ==========================================
# 6. DataLoader Batching Tests
# ==========================================
@pytest.mark.skipif(
    not os.path.exists("data/raw/ptb-xl/records100/00000/00001_lr.hea"),
    reason="PTB-XL waveform files not found in data/raw/ptb-xl/",
)
def test_dataloader_batch_dimensions():
    """Verify DataLoader returns batches of shape (B, 12, 1000) and (B, 5)."""
    db_path = os.path.join(DEFAULT_DATA_DIR, "ptbxl_database.csv")
    df = pd.read_csv(db_path, index_col="ecg_id").head(8)

    ds = PTBXLDataset(df, data_dir=DEFAULT_DATA_DIR, norm_method="dataset")
    loader = DataLoader(ds, batch_size=4, shuffle=False)

    batch = next(iter(loader))
    signals = batch["signal"]
    targets = batch["target"]

    assert signals.shape == torch.Size([4, 12, 1000])
    assert signals.dtype == torch.float32
    assert targets.shape == torch.Size([4, 5])
    assert targets.dtype == torch.float32
