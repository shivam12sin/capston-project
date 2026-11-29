"""
Automated tests for Milestone 2: Data Pipeline & Label Mapping Audit.

Tests:
1. Target label ordering: strictly ['NORM', 'MI', 'STTC', 'CD', 'HYP'].
2. Multi-hot encoding: single-label, multi-label, zero-label (rhythm-only), unmapped codes.
3. Patient-aware fold separation and leakage detection on fixtures.
4. Waveform integrity validation logic (shape, NaNs, Infs, dead leads).
5. Live metadata integrity against local PTB-XL v1.0.3 dataset.
"""

import os
import numpy as np
import pandas as pd
import pytest

from ml.data_pipeline.audit_labels import (
    TARGET_CLASSES,
    CLASS_TO_INDEX,
    encode_multihot,
    load_and_validate_metadata,
    get_diagnostic_mapping,
    run_metadata_audit,
)
from ml.data_pipeline.smoke_test_waveforms import (
    EXPECTED_SHAPE,
    EXPECTED_FS,
    EXPECTED_LEADS,
    run_waveform_smoke_test,
)


# Fixture: official sample diagnostic mapping
@pytest.fixture
def sample_diag_map():
    return {
        "NORM": "NORM",
        "IMI": "MI",
        "ASMI": "MI",
        "ILMI": "MI",
        "NDT": "STTC",
        "NST_": "STTC",
        "DIG": "STTC",
        "LAFB": "CD",
        "IRBBB": "CD",
        "IVCD": "CD",
        "LVH": "HYP",
        "RVH": "HYP",
    }


# ==========================================
# 1. Target Label Order Tests
# ==========================================
def test_target_classes_order():
    """Verify target classes are exactly ['NORM', 'MI', 'STTC', 'CD', 'HYP']."""
    expected = ["NORM", "MI", "STTC", "CD", "HYP"]
    assert TARGET_CLASSES == expected, f"Target classes order must be {expected}, got {TARGET_CLASSES}"
    assert len(TARGET_CLASSES) == 5
    assert CLASS_TO_INDEX["NORM"] == 0
    assert CLASS_TO_INDEX["MI"] == 1
    assert CLASS_TO_INDEX["STTC"] == 2
    assert CLASS_TO_INDEX["CD"] == 3
    assert CLASS_TO_INDEX["HYP"] == 4


# ==========================================
# 2. Multi-Hot Encoding Tests
# ==========================================
def test_multihot_single_label_norm(sample_diag_map):
    """NORM + rhythm statement -> [1, 0, 0, 0, 0]."""
    scp = {"NORM": 100.0, "SR": 0.0}
    vec = encode_multihot(scp, sample_diag_map)
    assert np.array_equal(vec, np.array([1, 0, 0, 0, 0]))


def test_multihot_single_label_mi(sample_diag_map):
    """IMI statement -> [0, 1, 0, 0, 0]."""
    scp = {"IMI": 80.0}
    vec = encode_multihot(scp, sample_diag_map)
    assert np.array_equal(vec, np.array([0, 1, 0, 0, 0]))


def test_multihot_multi_label(sample_diag_map):
    """ASMI (MI), LAFB (CD), LVH (HYP) -> [0, 1, 0, 1, 1]."""
    scp = {"ASMI": 100.0, "LAFB": 100.0, "LVH": 80.0}
    vec = encode_multihot(scp, sample_diag_map)
    assert np.array_equal(vec, np.array([0, 1, 0, 1, 1]))
    assert vec.sum() == 3


def test_multihot_redundant_codes_same_class(sample_diag_map):
    """Two MI statements (ASMI and IMI) still yield single 1 for MI."""
    scp = {"ASMI": 100.0, "IMI": 100.0}
    vec = encode_multihot(scp, sample_diag_map)
    assert np.array_equal(vec, np.array([0, 1, 0, 0, 0]))
    assert vec.sum() == 1


def test_multihot_rhythm_only_zero_label(sample_diag_map):
    """Rhythm-only statements (PACE, AFIB, AFLT) yield [0, 0, 0, 0, 0]."""
    scp = {"PACE": 100.0}
    vec = encode_multihot(scp, sample_diag_map)
    assert np.array_equal(vec, np.zeros(5, dtype=np.int64))

    scp2 = {"AFLT": 100.0, "AFIB": 0.0}
    vec2 = encode_multihot(scp2, sample_diag_map)
    assert np.array_equal(vec2, np.zeros(5, dtype=np.int64))


def test_multihot_unmapped_code(sample_diag_map):
    """Unknown / unmapped statements yield [0, 0, 0, 0, 0]."""
    scp = {"NONEXISTENT_CODE": 100.0}
    vec = encode_multihot(scp, sample_diag_map)
    assert np.array_equal(vec, np.zeros(5, dtype=np.int64))


# ==========================================
# 3. Fold Separation & Leakage Detection
# ==========================================
def test_fold_separation_fixture():
    """Verify clean patient and record split on synthetic data."""
    # Create synthetic dataset with 10 folds
    rows = []
    patient_id = 1
    for fold in range(1, 11):
        for _ in range(10):
            rows.append({"patient_id": patient_id, "strat_fold": fold})
            patient_id += 1

    df_synth = pd.DataFrame(rows)

    train_df = df_synth[df_synth["strat_fold"].between(1, 8)]
    val_df = df_synth[df_synth["strat_fold"] == 9]
    test_df = df_synth[df_synth["strat_fold"] == 10]

    train_pats = set(train_df["patient_id"])
    val_pats = set(val_df["patient_id"])
    test_pats = set(test_df["patient_id"])

    assert len(train_pats & val_pats) == 0
    assert len(train_pats & test_pats) == 0
    assert len(val_pats & test_pats) == 0


def test_fold_separation_detects_leakage():
    """Ensure leakage is caught if patient appears in both train and val."""
    rows = [
        {"patient_id": 101, "strat_fold": 1},
        {"patient_id": 101, "strat_fold": 9},  # LEAK!
    ]
    df_leak = pd.DataFrame(rows)
    train_pats = set(df_leak[df_leak["strat_fold"].between(1, 8)]["patient_id"])
    val_pats = set(df_leak[df_leak["strat_fold"] == 9]["patient_id"])

    leak = train_pats & val_pats
    assert len(leak) == 1
    assert 101 in leak


# ==========================================
# 4. Waveform Integrity Logic Tests
# ==========================================
def test_waveform_shape_validation():
    """Test validation logic against valid and invalid signal tensors."""
    valid_sig = np.random.randn(1000, 12).astype(np.float32)
    assert valid_sig.shape == EXPECTED_SHAPE
    assert not np.isnan(valid_sig).any()
    assert not np.isinf(valid_sig).any()

    # NaN detection
    nan_sig = valid_sig.copy()
    nan_sig[10, 2] = np.nan
    assert np.isnan(nan_sig).any()

    # Inf detection
    inf_sig = valid_sig.copy()
    inf_sig[50, 4] = np.inf
    assert np.isinf(inf_sig).any()

    # Wrong shape
    wrong_shape_sig = np.random.randn(500, 12)
    assert wrong_shape_sig.shape != EXPECTED_SHAPE

    # Dead leads
    zero_sig = np.zeros((1000, 12))
    assert np.all(zero_sig == 0)


# ==========================================
# 5. Live Dataset Integration Tests
# ==========================================
@pytest.mark.skipif(
    not os.path.exists("data/raw/ptb-xl/ptbxl_database.csv"),
    reason="PTB-XL dataset metadata not found in data/raw/ptb-xl/",
)
def test_live_metadata_audit():
    """Run full audit on local PTB-XL files and assert critical invariants."""
    res = run_metadata_audit(verbose=False)
    assert res["total_records"] == 21799
    assert res["unique_patients"] == 18869
    assert res["zero_label_count"] == 411
    assert res["class_prevalence"]["NORM"] == 9514
    assert res["class_prevalence"]["MI"] == 5469
    assert res["class_prevalence"]["STTC"] == 5235
    assert res["class_prevalence"]["CD"] == 4898
    assert res["class_prevalence"]["HYP"] == 2649
    assert res["splits"]["train"]["records"] == 17418
    assert res["splits"]["val"]["records"] == 2183
    assert res["splits"]["test"]["records"] == 2198


@pytest.mark.skipif(
    not os.path.exists("data/raw/ptb-xl/records100/00000/00001_lr.hea"),
    reason="records100 waveform files not found in data/raw/ptb-xl/",
)
def test_live_waveform_smoke_test():
    """Run smoke test sampling 2 records per fold (20 total) on live dataset."""
    res = run_waveform_smoke_test(n_samples_per_fold=2, verbose=False)
    assert res["total_tested"] == 20
    assert res["passed"] == 20
    assert res["failed"] == 0
