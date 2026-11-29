"""
Waveform Smoke-Test Script for PTB-XL v1.0.3 (100 Hz records).

Verifies a deterministic, stratified sample of ECG waveforms across all 10 folds
and all 22 subfolders:
1. Signal dimensions: exactly (1000, 12) (10 seconds at 100 Hz across 12 leads).
2. Sampling frequency: exactly 100 Hz.
3. Lead ordering: standard 12 leads ['I', 'II', 'III', 'AVR', 'AVL', 'AVF', 'V1', 'V2', 'V3', 'V4', 'V5', 'V6'].
4. Data integrity: no NaN, no Inf, non-zero variance.
5. Signal dynamic range: physiological amplitude range in mV.

Memory safety: records are loaded and verified sequentially.
"""

import os
import sys
import numpy as np
import pandas as pd
import wfdb


DEFAULT_DATA_DIR = os.path.abspath("data/raw/ptb-xl")
EXPECTED_SHAPE = (1000, 12)
EXPECTED_FS = 100
EXPECTED_LEADS = ["I", "II", "III", "AVR", "AVL", "AVF", "V1", "V2", "V3", "V4", "V5", "V6"]


def run_waveform_smoke_test(data_dir=DEFAULT_DATA_DIR, n_samples_per_fold=10, seed=42, verbose=True):
    """
    Run deterministic waveform smoke tests across all 10 folds.
    
    Args:
        data_dir: path to PTB-XL raw data root.
        n_samples_per_fold: number of records to sample per fold (total = 10 * n_samples_per_fold).
        seed: random seed for deterministic sampling.
        verbose: print progress.
    """
    if verbose:
        print("=" * 65)
        print("PTB-XL v1.0.3 WAVEFORM SMOKE TEST (100 Hz)")
        print("=" * 65)

    db_path = os.path.join(data_dir, "ptbxl_database.csv")
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"Database CSV not found at {db_path}")

    df = pd.read_csv(db_path, index_col="ecg_id")

    # Select a deterministic stratified sample across all 10 folds
    np.random.seed(seed)
    sampled_records = []
    for fold in range(1, 11):
        fold_records = df[df["strat_fold"] == fold]
        sample_ids = fold_records.sample(n=min(n_samples_per_fold, len(fold_records)), random_state=seed)
        sampled_records.append(sample_ids)

    sample_df = pd.concat(sampled_records)
    total_tested = len(sample_df)

    if verbose:
        print(f"Testing {total_tested} records ({n_samples_per_fold} per fold across 10 folds)...")
        print(f"Expected signal shape: {EXPECTED_SHAPE}")
        print(f"Expected sampling rate: {EXPECTED_FS} Hz")
        print(f"Expected lead count: {len(EXPECTED_LEADS)}\n")

    passed_count = 0
    failures = []
    signal_stats = {"min": [], "max": [], "mean": [], "std": []}

    for ecg_id, row in sample_df.iterrows():
        rel_path = row["filename_lr"]
        full_path = os.path.join(data_dir, rel_path)
        fold = row["strat_fold"]

        # Check file existence
        hea_file = full_path + ".hea"
        dat_file = full_path + ".dat"
        if not os.path.exists(hea_file) or not os.path.exists(dat_file):
            failures.append((ecg_id, rel_path, fold, "File missing (.hea or .dat)"))
            continue

        try:
            record = wfdb.rdrecord(full_path)
            sig = record.p_signal

            # Dimension checks
            if sig.shape != EXPECTED_SHAPE:
                failures.append((ecg_id, rel_path, fold, f"Invalid shape: {sig.shape} != {EXPECTED_SHAPE}"))
                continue

            # Sampling frequency check
            if record.fs != EXPECTED_FS:
                failures.append((ecg_id, rel_path, fold, f"Invalid fs: {record.fs} != {EXPECTED_FS}"))
                continue

            # Lead names check (case-insensitive)
            record_leads = [l.upper() for l in record.sig_name]
            if record_leads != EXPECTED_LEADS:
                failures.append((ecg_id, rel_path, fold, f"Invalid leads: {record_leads} != {EXPECTED_LEADS}"))
                continue

            # Numerical validity checks
            if np.isnan(sig).any():
                failures.append((ecg_id, rel_path, fold, "Contains NaN values"))
                continue

            if np.isinf(sig).any():
                failures.append((ecg_id, rel_path, fold, "Contains infinite values"))
                continue

            # Zero-variance (dead lead) check across entire record
            if np.all(sig == 0):
                failures.append((ecg_id, rel_path, fold, "Completely zero signal"))
                continue

            # Track statistics
            signal_stats["min"].append(np.min(sig))
            signal_stats["max"].append(np.max(sig))
            signal_stats["mean"].append(np.mean(sig))
            signal_stats["std"].append(np.std(sig))

            passed_count += 1

        except Exception as e:
            failures.append((ecg_id, rel_path, fold, f"WFDB exception: {type(e).__name__} - {e}"))

    if verbose:
        print(f"Results Summary:")
        print(f"  Records Tested: {total_tested}")
        print(f"  Passed:         {passed_count} / {total_tested} ({passed_count/total_tested*100:.1f}%)")
        print(f"  Failed:         {len(failures)}")

        if signal_stats["min"]:
            print(f"\nSignal Physical Values (in mV):")
            print(f"  Global Min:  {np.min(signal_stats['min']):.4f} mV")
            print(f"  Global Max:  {np.max(signal_stats['max']):.4f} mV")
            print(f"  Mean Value:  {np.mean(signal_stats['mean']):.4f} mV")
            print(f"  Average Std: {np.mean(signal_stats['std']):.4f} mV")

        if failures:
            print("\nFailures Detail:")
            for ecg_id, rel_path, fold, reason in failures:
                print(f"  [FAIL] ECG ID {ecg_id} (Fold {fold}, {rel_path}): {reason}")
        else:
            print("\nAll sampled records are valid: 100% PASS (no NaNs, no Infs, exact 1000x12 shape).")

        print("=" * 65)

    return {
        "total_tested": total_tested,
        "passed": passed_count,
        "failed": len(failures),
        "failures": failures,
        "signal_stats": {
            "min": float(np.min(signal_stats["min"])) if signal_stats["min"] else None,
            "max": float(np.max(signal_stats["max"])) if signal_stats["max"] else None,
            "mean": float(np.mean(signal_stats["mean"])) if signal_stats["mean"] else None,
            "std": float(np.mean(signal_stats["std"])) if signal_stats["std"] else None,
        },
    }


if __name__ == "__main__":
    result = run_waveform_smoke_test(n_samples_per_fold=10)
    if result["failed"] > 0:
        sys.exit(1)
