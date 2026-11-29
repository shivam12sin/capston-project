"""
Label Semantics Verification (Gate 1).

Investigates:
1. NORM co-occurrence with pathological superclasses (MI, STTC, CD, HYP).
2. The 411 zero-target records: exact codes, diagnostic vs non-diagnostic status, clinical reasons.
3. Completeness check: whether any diagnostic statements in scp_statements.csv were missed or omitted.
4. Co-occurrence matrix across all 5 superclasses.
"""

import ast
from collections import Counter
import os
import pandas as pd


DATA_DIR = os.path.abspath("data/raw/ptb-xl")
TARGET_CLASSES = ["NORM", "MI", "STTC", "CD", "HYP"]


def run_semantics_verification():
    db_path = os.path.join(DATA_DIR, "ptbxl_database.csv")
    scp_path = os.path.join(DATA_DIR, "scp_statements.csv")

    df_db = pd.read_csv(db_path, index_col="ecg_id")
    df_scp = pd.read_csv(scp_path, index_col=0)

    # 1. Map definition
    diag_df = df_scp[df_scp["diagnostic"] == 1.0]
    diag_map = diag_df["diagnostic_class"].to_dict()

    print("=" * 65)
    print("GATE 1: LABEL SEMANTICS & CO-OCCURRENCE VERIFICATION")
    print("=" * 65)

    # Statement category counts in scp_statements
    print(f"\n1. SCP STATEMENTS TAXONOMY (Total: {len(df_scp)}):")
    print(f"   Diagnostic statements (diagnostic == 1.0): {len(diag_df)}")
    for cls in TARGET_CLASSES:
        statements = [k for k, v in diag_map.items() if v == cls]
        print(f"     - {cls:5s} ({len(statements):2d} statements): {', '.join(statements)}")

    non_diag = df_scp[df_scp["diagnostic"] != 1.0]
    print(f"   Non-diagnostic statements (diagnostic != 1.0): {len(non_diag)}")
    print(f"     - Rhythm / Form codes: {', '.join(non_diag.index.tolist())}")

    # Parse database annotations
    parsed_scp = df_db["scp_codes"].apply(ast.literal_eval)

    def get_classes(d):
        return set(diag_map[k] for k in d.keys() if k in diag_map)

    record_classes = parsed_scp.apply(get_classes)

    # 2. NORM co-occurrence analysis
    print(f"\n2. NORM CO-OCCURRENCE ANALYSIS:")
    norm_total = record_classes.apply(lambda s: "NORM" in s).sum()
    norm_cooccur = record_classes.apply(lambda s: "NORM" in s and len(s) > 1)
    norm_cooccur_count = norm_cooccur.sum()

    print(f"   Total records with NORM: {norm_total:,} ({norm_total/len(df_db)*100:.2f}%)")
    print(f"   NORM records co-occurring with ANY other superclass: {norm_cooccur_count}")

    for other in ["MI", "STTC", "CD", "HYP"]:
        pair_count = record_classes.apply(lambda s: "NORM" in s and other in s).sum()
        print(f"     - NORM + {other:<4s}: {pair_count} records")

    if norm_cooccur_count > 0:
        print("\n   Sample records where NORM co-occurs with pathological classes:")
        co_samples = df_db[norm_cooccur]
        for ecg_id, row in co_samples.head(10).iterrows():
            sc = record_classes.loc[ecg_id]
            print(f"     ECG ID {ecg_id}: scp_codes={row['scp_codes']} -> Mapped classes={sc}")
    else:
        print("   -> NORM is strictly mutually exclusive with MI, STTC, CD, and HYP in PTB-XL.")

    # 3. Pathological Co-occurrence Matrix
    print(f"\n3. CO-OCCURRENCE MATRIX (OVERALL DATASET):")
    co_matrix = pd.DataFrame(0, index=TARGET_CLASSES, columns=TARGET_CLASSES)
    for s in record_classes:
        for c1 in s:
            for c2 in s:
                co_matrix.loc[c1, c2] += 1
    print(co_matrix)

    # 4. Zero-label records breakdown
    print(f"\n4. ZERO-TARGET RECORDS DEEP DIVE (Total: {(record_classes.apply(len) == 0).sum()}):")
    zero_records = df_db[record_classes.apply(len) == 0]
    zero_codes_counter = Counter()
    for d in parsed_scp[zero_records.index]:
        zero_codes_counter.update(d.keys())

    print(f"   Frequency of codes in 0-target records:")
    for code, cnt in zero_codes_counter.most_common():
        desc = df_scp.loc[code, "description"] if code in df_scp.index else "Unknown"
        is_diag = df_scp.loc[code, "diagnostic"] if code in df_scp.index else "N/A"
        diag_cls = df_scp.loc[code, "diagnostic_class"] if code in df_scp.index else "N/A"
        cat = df_scp.loc[code, "Statement Category"] if code in df_scp.index else "N/A"
        print(f"     - {code:<6s} | Count: {cnt:<3d} | diagnostic={is_diag} | class={diag_cls} | Category: {cat}")
        print(f"       Description: {desc}")

    # 5. Check if any code in ptbxl_database.csv was unmapped by mistake
    all_dataset_codes = set()
    for d in parsed_scp:
        all_dataset_codes.update(d.keys())

    missing_from_scp = all_dataset_codes - set(df_scp.index)
    print(f"\n5. UNRECOGNIZED CODES CHECK:")
    print(f"   Codes appearing in ptbxl_database.csv not in scp_statements.csv: {missing_from_scp}")
    if not missing_from_scp:
        print("   -> 100% of all SCP codes appearing in the dataset exist in scp_statements.csv.")

    print("\n" + "=" * 65)
    print("GATE 1 VERIFICATION COMPLETED")
    print("=" * 65)


if __name__ == "__main__":
    run_semantics_verification()
