"""
Metadata and Label Mapping Audit for PTB-XL v1.0.3.

Audits:
1. scp_statements.csv diagnostic mapping to target superclasses: [NORM, MI, STTC, CD, HYP]
2. Multi-hot target vector generation and label prevalence.
3. Multi-label cardinality (0, 1, 2, 3, 4, 5 positive superclasses).
4. Unmapped statements and rhythm/form-only statements.
5. Official 10-fold split distribution and patient-level leakage check.
6. Missing values in clinical metadata columns.

Dataset: PTB-XL v1.0.3 (DOI: 10.13026/kfzx-aw45)
"""

import ast
from collections import Counter
import os
import sys
import numpy as np
import pandas as pd


# Strict constant order — must NEVER change
TARGET_CLASSES = ["NORM", "MI", "STTC", "CD", "HYP"]
CLASS_TO_INDEX = {c: i for i, c in enumerate(TARGET_CLASSES)}
INDEX_TO_CLASS = {i: c for i, c in enumerate(TARGET_CLASSES)}

DEFAULT_DATA_DIR = os.path.abspath("data/raw/ptb-xl")


def load_and_validate_metadata(data_dir=DEFAULT_DATA_DIR):
    """Load ptbxl_database.csv and scp_statements.csv with validation."""
    db_path = os.path.join(data_dir, "ptbxl_database.csv")
    scp_path = os.path.join(data_dir, "scp_statements.csv")

    if not os.path.exists(db_path):
        raise FileNotFoundError(f"Database CSV not found at {db_path}")
    if not os.path.exists(scp_path):
        raise FileNotFoundError(f"SCP statements CSV not found at {scp_path}")

    df_db = pd.read_csv(db_path, index_col="ecg_id")
    df_scp = pd.read_csv(scp_path, index_col=0)

    # Safely parse stringified dictionaries
    df_db["parsed_scp"] = df_db["scp_codes"].apply(ast.literal_eval)

    return df_db, df_scp


def get_diagnostic_mapping(df_scp):
    """
    Extract the official statement -> superclass mapping from scp_statements.csv.
    Only statements with diagnostic == 1 are mapped to diagnostic_class.
    """
    diag_df = df_scp[df_scp["diagnostic"] == 1.0]
    diag_map = diag_df["diagnostic_class"].to_dict()

    # Validate that all mapped classes belong to the expected 5 superclasses
    mapped_classes = set(diag_map.values())
    unexpected = mapped_classes - set(TARGET_CLASSES)
    if unexpected:
        raise ValueError(f"Unexpected diagnostic superclasses found in scp_statements.csv: {unexpected}")

    return diag_map


def encode_multihot(scp_dict, diag_map):
    """
    Encode an scp_codes dictionary into a 5-element multi-hot binary vector
    in fixed order: [NORM, MI, STTC, CD, HYP].
    
    Returns:
        np.ndarray of shape (5,), dtype=np.int64
    """
    target = np.zeros(len(TARGET_CLASSES), dtype=np.int64)
    for code in scp_dict.keys():
        if code in diag_map:
            superclass = diag_map[code]
            idx = CLASS_TO_INDEX[superclass]
            target[idx] = 1
    return target


def run_metadata_audit(data_dir=DEFAULT_DATA_DIR, verbose=True):
    """Execute complete metadata, label mapping, and fold audit."""
    if verbose:
        print("=" * 65)
        print("PTB-XL v1.0.3 METADATA & LABEL MAPPING AUDIT")
        print("=" * 65)

    df_db, df_scp = load_and_validate_metadata(data_dir)
    diag_map = get_diagnostic_mapping(df_scp)

    total_records = len(df_db)
    unique_patients = df_db["patient_id"].nunique()

    # 1. Statement mapping inspection
    all_statement_codes = set(df_scp.index)
    diag_statement_codes = set(diag_map.keys())
    non_diag_statement_codes = all_statement_codes - diag_statement_codes

    # 2. Multi-hot encoding
    multihot_matrix = np.stack(
        df_db["parsed_scp"].apply(lambda d: encode_multihot(d, diag_map)).values
    )
    for i, cls in enumerate(TARGET_CLASSES):
        df_db[f"label_{cls}"] = multihot_matrix[:, i]

    df_db["num_labels"] = multihot_matrix.sum(axis=1)

    # 3. Label cardinality
    cardinality_counts = df_db["num_labels"].value_counts().sort_index()

    # Records with 0 mapped superclasses
    zero_label_df = df_db[df_db["num_labels"] == 0]
    unmapped_codes_counter = Counter()
    for d in zero_label_df["parsed_scp"]:
        unmapped_codes_counter.update(d.keys())

    # 4. Fold and split audit
    missing_folds = df_db["strat_fold"].isna().sum()
    if missing_folds > 0:
        raise ValueError(f"Detected {missing_folds} records with missing strat_fold!")

    fold_record_counts = df_db["strat_fold"].value_counts().sort_index()
    fold_patient_counts = df_db.groupby("strat_fold")["patient_id"].nunique().sort_index()

    # Splits
    train_mask = df_db["strat_fold"].between(1, 8)
    val_mask = df_db["strat_fold"] == 9
    test_mask = df_db["strat_fold"] == 10

    train_recs = set(df_db[train_mask].index)
    val_recs = set(df_db[val_mask].index)
    test_recs = set(df_db[test_mask].index)

    train_patients = set(df_db[train_mask]["patient_id"])
    val_patients = set(df_db[val_mask]["patient_id"])
    test_patients = set(df_db[test_mask]["patient_id"])

    # Overlap assertions
    rec_overlap_tv = train_recs & val_recs
    rec_overlap_tt = train_recs & test_recs
    rec_overlap_vt = val_recs & test_recs

    pat_overlap_tv = train_patients & val_patients
    pat_overlap_tt = train_patients & test_patients
    pat_overlap_vt = val_patients & test_patients

    if rec_overlap_tv or rec_overlap_tt or rec_overlap_vt:
        raise AssertionError("CRITICAL FAILURE: Record overlap detected between dataset splits!")
    if pat_overlap_tv or pat_overlap_tt or pat_overlap_vt:
        raise AssertionError("CRITICAL FAILURE: Patient leakage detected between dataset splits!")

    # 5. Missing values in clinical metadata
    missing_age = df_db["age"].isna().sum()
    missing_sex = df_db["sex"].isna().sum()
    missing_height = df_db["height"].isna().sum()
    missing_weight = df_db["weight"].isna().sum()

    if verbose:
        print(f"\n1. DATASET TOTALS:")
        print(f"   Total ECG records: {total_records:,}")
        print(f"   Unique patient IDs: {unique_patients:,}")
        print(f"   Records per patient mean: {total_records / unique_patients:.2f}")

        print(f"\n2. SCP STATEMENTS CLASSIFICATION:")
        print(f"   Total statements in scp_statements.csv: {len(all_statement_codes)}")
        print(f"   Diagnostic statements (diagnostic == 1): {len(diag_statement_codes)}")
        print(f"   Non-diagnostic statements (rhythm/form): {len(non_diag_statement_codes)}")

        print(f"\n3. MULTI-HOT LABEL ORDER & PREVALENCE (Order: {TARGET_CLASSES}):")
        header = f"   {'Class':<6} | {'Total Pos':<10} | {'Prevalence':<10} | {'Train (1-8)':<12} | {'Val (9)':<8} | {'Test (10)':<8}"
        print(header)
        print("   " + "-" * len(header))
        for i, cls in enumerate(TARGET_CLASSES):
            tot_pos = multihot_matrix[:, i].sum()
            prev = tot_pos / total_records * 100
            train_pos = multihot_matrix[train_mask, i].sum()
            val_pos = multihot_matrix[val_mask, i].sum()
            test_pos = multihot_matrix[test_mask, i].sum()
            print(f"   {cls:<6} | {tot_pos:<10,} | {prev:<9.2f}% | {train_pos:<12,} | {val_pos:<8,} | {test_pos:<8,}")

        print(f"\n4. LABEL CARDINALITY PER RECORD:")
        for num_labels, count in cardinality_counts.items():
            pct = count / total_records * 100
            print(f"   {num_labels} positive superclasses: {count:<6,} ({pct:.2f}%)")

        print(f"\n5. UNMAPPED / ZERO-SUPERCLASS RECORDS:")
        print(f"   Records with 0 mapped superclasses: {len(zero_label_df):,} ({len(zero_label_df)/total_records*100:.2f}%)")
        print(f"   Most frequent unmapped statements in these records:")
        for code, cnt in unmapped_codes_counter.most_common(8):
            desc = df_scp.loc[code, "description"] if code in df_scp.index else "Unknown"
            cat = df_scp.loc[code, "Statement Category"] if code in df_scp.index else "Unknown"
            print(f"     - {code:6s} ({cnt:<3} records): {desc} [Category: {cat}]")

        print(f"\n6. PATIENT-AWARE FOLD DISTRIBUTION:")
        print(f"   {'Fold':<6} | {'Records':<10} | {'Patients':<10} | {'Role':<12}")
        print("   " + "-" * 42)
        for fold in range(1, 11):
            rc = fold_record_counts[fold]
            pc = fold_patient_counts[fold]
            role = "Train" if fold <= 8 else ("Val" if fold == 9 else "Test (Frozen)")
            print(f"   Fold {fold:<2} | {rc:<10,} | {pc:<10,} | {role:<12}")

        print(f"\n7. SPLIT OVERLAP AUDIT (LEAKAGE VERIFICATION):")
        print(f"   Train records (Folds 1-8): {len(train_recs):,}, Unique patients: {len(train_patients):,}")
        print(f"   Val records (Fold 9):      {len(val_recs):,}, Unique patients: {len(val_patients):,}")
        print(f"   Test records (Fold 10):    {len(test_recs):,}, Unique patients: {len(test_patients):,}")
        print(f"   Record overlaps: Train-Val={len(rec_overlap_tv)}, Train-Test={len(rec_overlap_tt)}, Val-Test={len(rec_overlap_vt)} [PASS]")
        print(f"   Patient overlaps: Train-Val={len(pat_overlap_tv)}, Train-Test={len(pat_overlap_tt)}, Val-Test={len(pat_overlap_vt)} [PASS]")

        print(f"\n8. CLINICAL METADATA MISSING VALUES:")
        print(f"   Missing age:    {missing_age:<5,} ({missing_age/total_records*100:.2f}%)")
        print(f"   Missing sex:    {missing_sex:<5,} ({missing_sex/total_records*100:.2f}%)")
        print(f"   Missing height: {missing_height:<5,} ({missing_height/total_records*100:.2f}%)")
        print(f"   Missing weight: {missing_weight:<5,} ({missing_weight/total_records*100:.2f}%)")

        print("\n" + "=" * 65)
        print("METADATA & LABEL AUDIT: COMPLETE & PASSED")
        print("=" * 65)

    return {
        "total_records": total_records,
        "unique_patients": unique_patients,
        "multihot_matrix": multihot_matrix,
        "cardinality_counts": cardinality_counts.to_dict(),
        "zero_label_count": len(zero_label_df),
        "class_prevalence": {cls: multihot_matrix[:, i].sum() for i, cls in enumerate(TARGET_CLASSES)},
        "splits": {
            "train": {"records": len(train_recs), "patients": len(train_patients)},
            "val": {"records": len(val_recs), "patients": len(val_patients)},
            "test": {"records": len(test_recs), "patients": len(test_patients)},
        },
    }


if __name__ == "__main__":
    run_metadata_audit()
