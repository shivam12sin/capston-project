# Data Card: PTB-XL v1.0.3

> **Research and education use only. Not for clinical diagnosis.**

---

## Dataset Identity

| Field | Value |
|-------|-------|
| **Name** | PTB-XL |
| **Version** | 1.0.3 |
| **DOI (version-specific)** | [10.13026/kfzx-aw45](https://doi.org/10.13026/kfzx-aw45) |
| **Original paper DOI** | [10.1038/s41597-020-0495-6](https://doi.org/10.1038/s41597-020-0495-6) |
| **Source** | PhysioNet: https://physionet.org/content/ptb-xl/1.0.3/ |
| **AWS Mirror** | S3 Open Data: `s3://physionet-open/ptb-xl/1.0.3/` |
| **License** | Creative Commons Attribution 4.0 International (CC BY 4.0) |
| **Access date** | 2026-10-11 |

## Contents

| Field | Value |
|-------|-------|
| **Records** | 21,799 clinical 12-lead ECG records (verified from `ptbxl_database.csv`) |
| **Patients** | 18,869 unique patients (verified) |
| **Signal duration** | 10 seconds per record |
| **Sampling rates** | 100 Hz (`records100/`, 1,000 samples) and 500 Hz (`records500/`, 5,000 samples) |
| **Leads** | 12 standard leads: I, II, III, AVR, AVL, AVF, V1, V2, V3, V4, V5, V6 |
| **Metadata file** | `ptbxl_database.csv` (SHA256: `7600de9c1b27d181...` PASS) |
| **SCP codes file** | `scp_statements.csv` (SHA256: `ad05b0b1fcae83bb...` PASS) |

## Verified Label Mapping & Diagnostic Superclasses

The five target superclasses used in this project are strictly ordered as `[NORM, MI, STTC, CD, HYP]`:

| Index | Superclass | Clinical Meaning | Mapped SCP Statements | Total Positive Records | Dataset Prevalence | Train (Folds 1–8) | Val (Fold 9) | Test (Fold 10) |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **0** | **NORM** | Normal ECG | 1 | 9,514 | 43.64% | 7,596 | 955 | 963 |
| **1** | **MI** | Myocardial Infarction | 14 | 5,469 | 25.09% | 4,379 | 540 | 550 |
| **2** | **STTC** | ST/T Change | 13 | 5,235 | 24.01% | 4,186 | 528 | 521 |
| **3** | **CD** | Conduction Disturbance | 11 | 4,898 | 22.47% | 3,907 | 495 | 496 |
| **4** | **HYP** | Hypertrophy | 5 | 2,649 | 12.15% | 2,119 | 268 | 262 |

*Note: 44 diagnostic SCP statements in `scp_statements.csv` (`diagnostic == 1.0`) map to these 5 superclasses. The remaining 27 statements are rhythm or morphological/form codes.*

### Multi-Label Cardinality

| Positive Superclasses per ECG | Number of Records | Percentage |
| :---: | :---: | :---: |
| **0 labels** (Rhythm/form-only statements) | 411 | 1.89% |
| **1 label** (Single-label diagnosis) | 16,244 | 74.52% |
| **2 labels** | 4,068 | 18.66% |
| **3 labels** | 919 | 4.22% |
| **4 labels** | 157 | 0.72% |
| **5 labels** | 0 | 0.00% |
| **Total multi-label (≥ 2 labels)** | **5,144** | **23.60%** |

### Unmapped / Zero-Superclass Records (411 records)
Records with no diagnostic superclass contain rhythm abnormalities or pacemaker activity without accompanying structural diagnostic statements:
- `PACE` (284 records): Normal functioning artificial pacemaker
- `AFIB` (63 records): Atrial fibrillation
- `AFLT` (49 records): Atrial flutter
- `ABQRS` (17 records): Abnormal QRS
- `PSVT` (15 records): Paroxysmal supraventricular tachycardia
- `PVC` (15 records): Ventricular premature complex
- `SR` (14 records): Sinus rhythm
- `BIGU` (11 records): Bigeminal pattern

None of these 411 records contain statements with `diagnostic == 1.0`. In our pipeline, these records are explicitly retained with an all-zero multi-hot target vector `[0, 0, 0, 0, 0]`, avoiding data loss while maintaining mathematical consistency with BCEWithLogitsLoss.

### NORM Co-occurrence Analysis (445 records)
In 445 records, NORM co-occurs with at least one pathological superclass:
- **NORM + CD (415 records)**: Primarily benign conduction delays annotated alongside NORM (`IRBBB` [Incomplete RBBB]: 358 records, `1AVB` [First degree AV block]: 47 records, `IVCD` [Non-specific intraventricular conduction disturbance]: 17 records).
- **NORM + STTC (33 records)**: Minor ST/T variations (`NDT`: 24, `NST_`: 7, `DIG`: 1).
- **NORM + HYP (5 records)**: Borderline ventricular hypertrophy (`LVH`: 4, `SEHYP`: 1).
- **NORM + MI (1 record)**: Old inferior infarction code (`IMI`: 1) combined with normal variant notes.

**Documented Decision**: NORM is **not** forced to be mutually exclusive with pathological classes. In real-world cardiology and PTB-XL annotations, benign conduction variations are frequently classified as normal ECGs with specific conduction notes. `BCEWithLogitsLoss` natively handles multi-hot binary cross-entropy per class without enforcing mutual exclusivity constraints.

## Official Split Strategy (Patient-Aware)

| Split | Folds | Verified Records | Verified Unique Patients | Record Overlap | Patient Leakage |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Training** | 1–8 | 17,418 | 15,023 | 0 | 0 |
| **Validation** | 9 | 2,183 | 1,942 | 0 | 0 |
| **Test (Frozen)** | 10 | 2,198 | 1,904 | 0 | 0 |
| **Total** | **1–10** | **21,799** | **18,869** | **0** | **0 (Zero Leakage)** |

- Split is strictly **patient-aware**: verified 0 patient overlap across splits.
- `strat_fold` column in `ptbxl_database.csv` defines official fold assignments.
- Test split (Fold 10) is frozen — never inspected or used during preprocessing estimation or threshold tuning.

## Intended Use

- Multi-label ECG superclass classification (research prototype)
- Explainability via temporal Grad-CAM
- Robustness and calibration evaluation
- Demonstration of AES-GCM report encryption

## Known Biases and Limitations

- **Patient population:** Hospital-acquired ECGs from a single centre (Germany). May not generalise to other populations, devices or recording environments.
- **Label noise:** SCP codes were assigned by up to two cardiologists. Disagreements were resolved by a majority vote.
- **Superclass label coverage:** Some records may not map to any of the five superclasses; these must be documented and handled explicitly (see Milestone 3 audit).
- **Class imbalance:** NORM is the largest class. Training should account for imbalance.
- **Not FDA/CE cleared:** This project is for research and educational purposes only.

## Citation

If this dataset is referenced in any report or presentation, use:

```
Wagner, P., Strodthoff, N., Bousseljot, R., Kreiseler, D., Lunze, F. I., Samek, W., & Schaeffter, T. (2020).
PTB-XL, a large publicly available electrocardiography dataset.
Scientific Data, 7(1), 154. https://doi.org/10.1038/s41597-020-0495-6
```

And cite the version-specific DOI for reproducibility:
```
PhysioNet. PTB-XL v1.0.3. https://doi.org/10.13026/kfzx-aw45
```

## Download & Verification Status

- [x] Official metadata files downloaded to `data/raw/ptb-xl/`
- [x] Official SHA256 checksums verified against `SHA256SUMS.txt` (PASS)
- [x] `ptbxl_database.csv` loaded and inspected (21,799 records, 18,869 patients, folds 1–10)
- [x] `scp_statements.csv` loaded and inspected (71 SCP statements)
- [x] Full 100 Hz waveform set (`records100/`) downloaded: 21,799 records (43,598 files: 21,799 `.hea` + 21,799 `.dat`, 511.49 MB)
- [x] Sample SHA256 waveform hashes verified across all 22 subfolders (88 PASS, 0 FAIL)
- [x] WFDB multi-lead parsing verified across all 10 folds (all shape `(1000, 12)`, `fs=100 Hz`, 12 standard leads)
- [x] Label and metadata audit completed (`ml/data_pipeline/audit_labels.py` & `tests/test_data_pipeline.py`)
- [x] Waveform smoke-test completed across all 10 folds (100/100 records PASS, 0 NaNs, 0 Infs)
