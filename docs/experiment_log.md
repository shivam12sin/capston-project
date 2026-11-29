# Experiment Log
## ECG Capstone Project-I — B.Tech

> **Research and education prototype only. Not for clinical use.**
> Format: one entry per experiment or significant run.

---

## Log Format

Each entry should include:
- **Date / timestamp**
- **Milestone / task**
- **Command(s) run**
- **Config / hyperparameters** (if applicable)
- **Hardware** (CPU / GPU model, RAM)
- **Dataset version** (PTB-XL v1.0.3)
- **Checkpoint path** (if saved)
- **Metrics** (actual values only — never fabricated)
- **Errors / issues**
- **Notes / next steps**

---

## Entry Template

```
### YYYY-MM-DD HH:MM — [Milestone N: Description]

**Command:**
```bash
<exact command>
```

**Config:** (key hyperparameters, if any)

**Hardware:** GTX 1650 4 GB, Python 3.12, PyTorch X.X

**Dataset:** PTB-XL v1.0.3, 100 Hz, folds 1–8 train / 9 val / 10 test

**Checkpoint:** checkpoints/[filename].pth (or N/A)

**Metrics:** (actual values from this run)
- Val macro-F1: X.XXX
- Test macro-F1: (FROZEN — only read after training complete)

**Errors:** None / [describe]

**Notes:** [observations, next action]
```

---

## Entries

### 2026-10-11 — Milestone 0: Environment Setup & Project Scaffold (VERIFIED)

**Action:** Created isolated Python virtual environment `.venv` (Python 3.12.0) and installed dependencies.

**Hardware & CUDA:**
- GPU: NVIDIA GeForce GTX 1650 (4 GB VRAM)
- Driver: 581.83 (CUDA 13.0 driver capability)
- PyTorch: `2.14.1+cu126` (CUDA 12.6 runtime build)
- Compute Capability: `(7, 5)` (Turing architecture)
- CUDA Available: `True`
- GPU Tensor Test: `torch.tensor([1.0, 2.0, 3.0, 4.0], device='cuda') + torch.tensor([10.0, 20.0, 30.0, 40.0], device='cuda')` -> `[11.0, 22.0, 33.0, 44.0]` (PASS)
- VRAM Allocated: 0.0 MB / Reserved: 2.0 MB

**Packages Verified:**
- `numpy`: 2.5.4
- `pandas`: 3.0.6
- `scipy`: 1.18.1
- `scikit-learn`: 1.9.1
- `wfdb`: 4.3.1
- `cryptography`: 50.0.2
- `fastapi`: 0.143.0
- `uvicorn`: 0.54.0
- `matplotlib`: 3.11.2
- `pytest`: 9.1.1
- `pip check`: `No broken requirements found.` (PASS)

**Frontend Check:**
- Vite + React build (`npm run build` in `ai-ecg-dashboard`): Built in 2.38s, 0 errors.

**Scaffold Integrity:**
- Directories: `ml/` (data_pipeline, models, training, evaluation, explainability, security), `backend/`, `data/raw/`, `data/processed/`, `docs/`, `checkpoints/`, `reports/`.
- Files: `requirements.txt`, `.gitignore`, `.env.example`, `docs/experiment_log.md`, `docs/data_card.md`, `ml/__init__.py`, `backend/__init__.py`.

**Status:** Milestone 0 PASSED. Ready for Milestone 1.

---

### 2026-10-11 — Milestone 1: PTB-XL v1.0.3 Waveform Acquisition & Verification (VERIFIED)

**Action:** Downloaded and verified all 100 Hz waveforms (`records100/`) and official metadata from the PhysioNet AWS Open Data mirror (`s3://physionet-open/ptb-xl/1.0.3/`).

**Command:**
```powershell
.venv\Scripts\python.exe -u ml\data_pipeline\download_records100.py
```

**Hardware & Disk:**
- GPU: NVIDIA GTX 1650 (4 GB VRAM)
- C: Drive Free: 30.17 GB free / 253.67 GB total (used 511.49 MB)

**Dataset Location & Scope:**
- Path: `data/raw/ptb-xl/`
- Sampling Rate: 100 Hz (`records100/`) — 1000 temporal samples across 12 standard leads
- Records: 21,799 unique ECG records
- Total files: 43,598 waveform files (21,799 `.hea` headers + 21,799 `.dat` binary signals)
- Total size: 511.49 MB
- Network transfer: 376.5 seconds (6.28 minutes) at ~115 files/sec with 0 HTTP errors

**Verified Metadata Files (in `data/raw/ptb-xl/`):**
- `LICENSE.txt` (14,842 bytes) — SHA256: `9a78e7f22742dde9...` (PASS, CC BY 4.0)
- `RECORDS` (1,133,547 bytes) — SHA256: `56d37274b0b02339...` (PASS, 43,598 record paths)
- `SHA256SUMS.txt` (8,284,204 bytes) — Official checksum database (PASS)
- `example_physionet.py` (1,340 bytes) — SHA256: `8de8392559989810...` (PASS)
- `ptbxl_database.csv` (6,594,879 bytes) — SHA256: `7600de9c1b27d181...` (PASS)
- `ptbxl_v102_changelog.txt` (6,130 bytes) — SHA256: `331265c6900fad3d...` (PASS)
- `ptbxl_v103_changelog.txt` (7,407 bytes) — SHA256: `1874df343c4ceb70...` (PASS)
- `scp_statements.csv` (9,720 bytes) — SHA256: `ad05b0b1fcae83bb...` (PASS)

**Integrity Verification:**
- Missing `.hea` files: 0 (21,799 found)
- Missing `.dat` files: 0 (21,799 found)
- Empty (0-byte) files: 0
- Sample SHA256 checksums across all 22 subfolders: 88 PASS, 0 FAIL against `SHA256SUMS.txt`

**Fold & WFDB Multi-Lead Verification:**
- Tested 1 record from each official fold (Folds 1 to 10):
  - Fold 1 (`records100/00000/00032_lr`): shape=(1000, 12), fs=100 Hz, leads=12 [OK]
  - Fold 2 (`records100/00000/00002_lr`): shape=(1000, 12), fs=100 Hz, leads=12 [OK]
  - Fold 3 (`records100/00000/00001_lr`): shape=(1000, 12), fs=100 Hz, leads=12 [OK]
  - Fold 4 (`records100/00000/00005_lr`): shape=(1000, 12), fs=100 Hz, leads=12 [OK]
  - Fold 5 (`records100/00000/00003_lr`): shape=(1000, 12), fs=100 Hz, leads=12 [OK]
  - Fold 6 (`records100/00000/00016_lr`): shape=(1000, 12), fs=100 Hz, leads=12 [OK]
  - Fold 7 (`records100/00000/00007_lr`): shape=(1000, 12), fs=100 Hz, leads=12 [OK]
  - Fold 8 (`records100/00000/00012_lr`): shape=(1000, 12), fs=100 Hz, leads=12 [OK]
  - Fold 9 (`records100/00000/00008_lr`): shape=(1000, 12), fs=100 Hz, leads=12 [OK]
  - Fold 10 (`records100/00000/00009_lr`): shape=(1000, 12), fs=100 Hz, leads=12 [OK]

**Status:** Milestone 1 PASSED. Ready for Milestone 2 (Data Pipeline & Label Mapping Audit).

---

### 2026-10-11 — Milestone 2: Data Pipeline & Label Mapping Audit (VERIFIED)

**Action:** Audited diagnostic superclass mapping, multi-hot encoding, patient leakage across splits, and executed deterministic waveform smoke-testing and automated test suite.

**Commands Executed:**
```powershell
.venv\Scripts\python.exe ml\data_pipeline\audit_labels.py
.venv\Scripts\python.exe ml\data_pipeline\smoke_test_waveforms.py
.venv\Scripts\python.exe -m pytest tests/ -v
```

**Metadata & Label Audit Findings (`ml/data_pipeline/audit_labels.py`):**
- Total ECG records: 21,799 | Unique patients: 18,869
- SCP statements: 71 total (44 diagnostic mapped to 5 superclasses, 27 non-diagnostic rhythm/form statements)
- Strictly ordered target classes: `[NORM, MI, STTC, CD, HYP]`
- Class prevalence:
  - `NORM`: 9,514 records (43.64%) | Train: 7,596 | Val: 955 | Test: 963
  - `MI`:   5,469 records (25.09%) | Train: 4,379 | Val: 540 | Test: 550
  - `STTC`: 5,235 records (24.01%) | Train: 4,186 | Val: 528 | Test: 521
  - `CD`:   4,898 records (22.47%) | Train: 3,907 | Val: 495 | Test: 496
  - `HYP`:  2,649 records (12.15%) | Train: 2,119 | Val: 268 | Test: 262
- Label cardinality:
  - 0 superclasses (rhythm/form-only, e.g. PACE, AFIB, AFLT): 411 records (1.89%)
  - 1 superclass (single-label): 16,244 records (74.52%)
  - 2 superclasses: 4,068 records (18.66%)
  - 3 superclasses: 919 records (4.22%)
  - 4 superclasses: 157 records (0.72%)
  - 5 superclasses: 0 records (0.00%)
  - Total multi-label records (≥ 2 labels): 5,144 records (23.60%)
- Split & Leakage Audit:
  - Train (Folds 1–8): 17,418 records (15,023 patients)
  - Val (Fold 9): 2,183 records (1,942 patients)
  - Test (Fold 10): 2,198 records (1,904 patients)
  - Record overlaps: Train-Val=0, Train-Test=0, Val-Test=0 (PASS)
  - Patient overlaps: Train-Val=0, Train-Test=0, Val-Test=0 (PASS - Zero Leakage)
- Missing clinical metadata: age=0 (0.0%), sex=0 (0.0%), height=14,825 (68.01%), weight=12,378 (56.78%)

**Waveform Smoke-Test Results (`ml/data_pipeline/smoke_test_waveforms.py`):**
- 100 stratified records tested (10 per fold across all 10 folds):
  - Passed: 100 / 100 (100.0%)
  - Failed: 0
  - Signal dimensions: exactly (1000, 12) for all records
  - Sampling rate: exactly 100 Hz
  - Lead names: ['I', 'II', 'III', 'AVR', 'AVL', 'AVF', 'V1', 'V2', 'V3', 'V4', 'V5', 'V6']
  - Numerical validity: 0 NaNs, 0 Infs, non-zero variance
  - Physical amplitude range: Min=-4.202 mV, Max=5.545 mV, Mean=-0.0005 mV, Std=0.1918 mV

**Automated Pytest Suite (`tests/test_data_pipeline.py`):**
- 12 passed in 3.74s (0 failed):
  - `test_target_classes_order` PASSED
  - `test_multihot_single_label_norm` PASSED
  - `test_multihot_single_label_mi` PASSED
  - `test_multihot_multi_label` PASSED
  - `test_multihot_redundant_codes_same_class` PASSED
  - `test_multihot_rhythm_only_zero_label` PASSED
  - `test_multihot_unmapped_code` PASSED
  - `test_fold_separation_fixture` PASSED
  - `test_fold_separation_detects_leakage` PASSED
  - `test_waveform_shape_validation` PASSED
  - `test_live_metadata_audit` PASSED
  - `test_live_waveform_smoke_test` PASSED

**Status:** Milestone 2 PASSED. Ready for Milestone 3 (Preprocessing Pipeline & Baseline Model).

---

### 2026-10-11 — Milestone 3: Waveform Preprocessing & 1D CNN Baseline (VERIFIED)

**Gate 1: Label Semantics Verification (`ml/data_pipeline/verify_label_semantics.py`):**
- **NORM co-occurrence:** 445 records co-occur with pathological superclasses (NORM + CD: 415, NORM + STTC: 33, NORM + HYP: 5, NORM + MI: 1).
  - Underlying causes: Benign conduction delays annotated alongside NORM (e.g. `IRBBB`: 358 records, `1AVB`: 47 records).
  - Decision: NORM is not forced to be mutually exclusive; `nn.BCEWithLogitsLoss` natively handles multi-hot Bernoulli classification.
- **Zero-target records (411 records):** Confirmed all 411 records contain non-diagnostic statements (`PACE`: 284, `AFIB`: 63, `AFLT`: 49, `ABQRS`: 17, `PSVT`: 15, `PVC`: 15, `SR`: 14, etc.) where `diagnostic == 0.0`. Retained with all-zero target vector `[0, 0, 0, 0, 0]` without data fabrication or omission.
- **Taxonomy completeness:** 0 unrecognized or omitted diagnostic codes.

**Gate 2: Preprocessing & DataLoaders (`ml/data_pipeline/dataset.py`):**
- Signal shape: `(Batch, Channels=12, Length=1000)` float32.
- Normalization: Lead-wise z-score normalization fitted strictly on training folds 1–8 (`ml/data_pipeline/norm_stats.json`). Zero leakage into validation or test folds.
- Target shape: `(Batch, 5)` multi-hot float32 in fixed order: `['NORM', 'MI', 'STTC', 'CD', 'HYP']`.
- In-memory RAM cache option implemented to overcome Windows NTFS per-file read latency across 17,418 records.
- Automated tests: 28 unit tests passing in `tests/test_data_pipeline.py`, `tests/test_dataset.py`, `tests/test_model_and_metrics.py`.

**Gate 3: Compact 1D CNN Baseline (`ml/models/baseline_1dcnn.py`):**
- Architecture: 4-stage Conv1D + BatchNorm1d + ReLU + MaxPool1d + AdaptiveAvgPool1d + Linear classifier head.
- Parameter count: 186,693 trainable parameters (compact, lightweight).
- Loss function: `nn.BCEWithLogitsLoss()`.
- Splits: Train (Folds 1–8: 17,418 records), Val (Fold 9: 2,183 records), Test (Fold 10: 2,198 records — FROZEN).

**Gate 4: Controlled Baseline Experiment (`ml/training/train_baseline.py`):**

*1. Smoke Test:*
- Command: `python ml/training/train_baseline.py --smoke-test`
- Verified: Forward pass, backward pass, loss computation, metrics calculation, and VRAM footprint (135.8 MB).

*2. Full Training Run:*
- Command:
```powershell
.\.venv\Scripts\python.exe ml\training\train_baseline.py --epochs 10 --batch-size 64 --lr 1e-3 --device cuda
```
- Hardware: NVIDIA GeForce GTX 1650 (4 GB VRAM), Windows 11.
- Optimizer: AdamW (`lr=1e-3`, `weight_decay=1e-4`), `ReduceLROnPlateau` scheduler.
- Peak VRAM Allocated: 135.8 MB (well within 4,096 MB budget).
- Total Duration: 865.5s (14.4 minutes). Initial disk load in Epoch 1 (811s), followed by ~5.7s/epoch for Epochs 2–10.
- Checkpoint Path: `checkpoints/baseline_1dcnn_best.pt` (saved at Epoch 10).
- Detailed Metrics Log: `reports/baseline_training_history.json`.

*Training Loss Curve & Validation Progression:*
| Epoch | Train Loss | Val Loss | Val Macro-AUC | Val Macro-F1 | Learning Rate | Epoch Time |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 1 | 0.3596 | 0.3275 | 0.8947 | 0.6391 | 0.0010 | 811.0s |
| 2 | 0.3027 | 0.3019 | 0.9108 | 0.6787 | 0.0010 | 8.6s |
| 3 | 0.2843 | 0.3047 | 0.9148 | 0.6896 | 0.0010 | 5.7s |
| 4 | 0.2761 | 0.2975 | 0.9185 | 0.6823 | 0.0010 | 5.8s |
| 5 | 0.2680 | 0.2843 | 0.9235 | 0.7304 | 0.0010 | 5.7s |
| 6 | 0.2623 | 0.2981 | 0.9219 | 0.7097 | 0.0010 | 5.7s |
| 7 | 0.2567 | 0.3303 | 0.9192 | 0.6706 | 0.0010 | 5.7s |
| 8 | 0.2533 | 0.3096 | 0.9163 | 0.6765 | 0.0010 | 5.7s |
| 9 | 0.2392 | 0.2976 | 0.9238 | 0.6909 | 0.0005 | 5.7s |
| **10** | **0.2355** | **0.2717** | **0.9295** | **0.7244** | **0.0005** | **5.8s** |

*Final Best Validation Metrics (Epoch 10 on Fold 9):*
- **Macro ROC-AUC:** **0.9295**
- **Macro F1 (threshold 0.5):** **0.7244**
- **Micro F1:** **0.7746** *(Note: Corrected from prior textual transcription error of 0.7699; see Audit Section below)*
- **Per-Class ROC-AUC:**
  - NORM: **0.9496**
  - MI:   **0.9277**
  - STTC: **0.9331**
  - CD:   **0.9280**
  - HYP:  **0.9090**
- **Per-Class F1 (threshold 0.5):**
  - NORM: **0.8645**
  - MI:   **0.7486**
  - STTC: **0.7461**
  - CD:   **0.7500**
  - HYP:  **0.5127**

**Status:** Milestone 3 PASSED. Ready for Milestone 4 (Advanced Architectures & Attention). Test Fold 10 remains frozen and uninspected.

---

### 2026-10-11 — Milestone 4: Model Comparison, Explainability & Reliability (VERIFIED)

**Verification of Baseline & Cache Timing Dynamics:**
- **Checkpoint Selection:** `val_auc > best_val_auc` tracks validation Macro ROC-AUC strictly on Fold 9. Highest validation metric epoch is checkpointed.
- **Timing Difference (811s vs 5.7s):**
  - Epoch 1 (811s): Initial disk read across 19,601 WFDB files (`.hea` and `.dat`) on Windows NTFS filesystem via `wfdb.rdrecord` one-by-one with per-record preprocessing.
  - Subsequent Epochs (~5.7s): All 17,418 training signals and 2,183 validation signals reside in RAM cache (`self._cache[idx]`), reducing disk I/O to 0% and enabling pure GPU execution at batch size 64.
- **Unified Preprocessed Caches Created:** Multi-threaded cache builder compiled `data/processed/ptbxl_train_cache.pt` (797.7 MB) and `data/processed/ptbxl_val_cache.pt` (100.0 MB) to enable instant startup for comparison runs.
- **Test Set Protection:** Fold 10 remains strictly untouched and uninspected across all experiments.

**Architectures Evaluated (Folds 1–8 Train, Fold 9 Val):**

| Model | Architecture Highlights | Trainable Parameters | Peak VRAM | Best Val Macro-AUC | Best Val Macro-F1 | Uncalibrated ECE | Calibrated ECE (T*) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline 1D CNN** | 4-Stage Conv1D + MaxPool + GAP + MLP | 186,693 | 135.8 MB | **0.9295** (Epoch 10) | **0.7244** | 0.0240 | 0.0207 (T=1.113) |
| **ResNet-1D** | 4 Stages (8 Residual Blocks) + GAP + MLP | 413,093 | 1,107.0 MB | **0.9140** (Epoch 9) | **0.7012** | 0.0570 | 0.0361 (T=1.656) |
| **Attention-1DCNN** | 3-Stage Conv1D + MHSA (4 heads) + Temporal Attention Pooling + MLP | 121,413 | 194.5 MB | **0.9219** (Epoch 8) | **0.7252** | 0.0287 | **0.0188** (T=1.215) |

*Per-Class Validation ROC-AUC Comparison:*
| Class | Baseline 1D CNN | ResNet-1D | Attention-1DCNN |
| :--- | :---: | :---: | :---: |
| **NORM** | **0.9496** | 0.9446 | 0.9450 |
| **MI** | **0.9277** | 0.9086 | 0.9240 |
| **STTC** | **0.9331** | 0.9274 | 0.9202 |
| **CD** | **0.9280** | 0.9170 | 0.9180 |
| **HYP** | **0.9090** | 0.8724 | 0.9025 |

*Key Empirical Finding:*
Attention mechanisms did **not** automatically outperform the well-regularized 1D CNN baseline on this 100 Hz dataset (Baseline AUC 0.9295 vs Attention AUC 0.9219). Attention-1DCNN achieves competitive performance with fewer parameters (121k vs 187k). ResNet-1D trains with higher memory and computational overhead (1.1 GB VRAM, 38s/epoch) without matching the baseline's AUC on this configuration.

**Calibration & Reliability Analysis (`ml/evaluation/calibration.py`):**
- Temperature scaling parameter $T$ was fitted on Validation Fold 9 logits using L-BFGS-B, and ECE was evaluated on that same Fold 9 data.
- *Calibration Scope Disclosure:* These are validation-set re-calibration results. Independent calibration generalization on an unseen split remains unverified until final evaluation on test Fold 10.
- Attention-1DCNN achieved lowest validation post-calibration ECE: **0.0188** ($T=1.215$).
- Baseline 1D CNN achieved validation post-calibration ECE of **0.0207** ($T=1.113$).
- ResNet-1D was originally overconfident ($ECE=0.0570$) and benefited most from temperature scaling ($ECE \rightarrow 0.0361, T=1.656$).

**Controlled Noise Robustness Experiments (`ml/evaluation/robustness.py`):**
Stress-tested on Validation Fold 9 across three perturbation categories:
1. **Additive White Gaussian Noise (AWGN):**
   - At $\sigma_{\text{norm}} = 0.05$: Baseline AUC delta = $-0.00004$, ResNet AUC delta = $+0.00018$.
   - At $\sigma_{\text{norm}} = 0.20$: Baseline AUC delta = $-0.00099$, ResNet AUC delta = $+0.00220$.
   - At severe noise $\sigma_{\text{norm}} = 0.40$: Baseline AUC drops by $-0.0088$, ResNet maintains resilience.
2. **Baseline Wander (0.33 Hz respiration drift):**
   - At $A_{\text{norm}} = 0.25$: AUC delta $< 0.0005$ across all models.
   - At $A_{\text{norm}} = 0.50$: Baseline AUC drops by $-0.0021$, Attention drops by $-0.0016$.
3. **Electrode Lead Dropout (Loose/Detached Leads):**
   - 1 lead dropped: Macro-AUC drops by $\sim 0.010$ (Baseline: $0.9295 \rightarrow 0.9186$).
   - 2 leads dropped: Macro-AUC drops by $\sim 0.026$ (Baseline: $0.9295 \rightarrow 0.9029$).
   - 4 leads dropped: Severe degradation by $\sim 0.076$ (Baseline: $0.9295 \rightarrow 0.8538$).
   - *Conclusion:* Physical lead detachment produces far greater performance degradation than high-frequency noise or respiration wander.
   - *Technical Note on Units & Scope:* Perturbations were applied directly to z-score normalized signal tensors. Magnitudes represent fractions of normalized standard deviation ($\sigma_{\text{norm}}$ and $A_{\text{norm}}$), not physical millivolts. Synthetic perturbations assess mathematical model sensitivity; they do not substantiate claims of clinical robustness.

**Temporal Grad-CAM Implementation (`ml/explainability/gradcam.py`):**
- Mathematical formulation: Computes gradients of the target class logit with respect to the final convolutional feature maps, weights them by global average pooled gradients, applies ReLU, and interpolates to 1,000 samples with $[0, 1]$ min-max scaling.
- Evaluated on sample validation records (e.g. ECG ID 8 in `reports/gradcam_sample.json`).
- *Clinical Disclaimer explicitly documented:* Grad-CAM heatmaps highlight model temporal activation regions and are not medical diagnoses or clinical validation.

**Automated Test Suite Status:**
- 42 / 42 pytest unit tests passing (`pytest tests/` in 6.54s).
- React frontend builds with 0 errors (`npm run build` in 1.20s).

**Status:** Milestone 4 PASSED. Ready for Milestone 5 (Security, Encryption & Backend Integration).

---

### 2026-10-11 — Milestones 0–4 Comprehensive Pre-Milestone 5 Audit (VERIFIED)

**Audit Scope & Purpose:**
Independent forensic audit of experimental code, trained model checkpoints, metric computation pipelines, calibration procedures, robustness scripts, explainability outputs, and test suite health before commencing Milestone 5. Held-out test fold 10 remained strictly untouched.

**Task 1: Baseline Micro-F1 Discrepancy Resolution:**
- **Issue:** Milestone 3 narrative reported `0.7699`, while Milestone 4 comparison report recorded `0.7746`.
- **Root Cause Identified:** 
  - `ml/training/train_baseline.py` logged `val_loss`, `val_macro_auc`, and `val_macro_f1` to stdout, and only saved those three to `reports/baseline_training_history.json`.
  - However, line 165 executed `compute_metrics()`, which produced `val_metrics['micro_f1'] = 0.7745664739884393`. This complete dictionary was saved into `checkpoints/baseline_1dcnn_best.pt`.
  - The value `0.7699` in the Milestone 3 narrative was a human transcription error.
  - In Milestone 4, `compare_models.py` programmatically extracted `checkpoint['val_metrics']['micro_f1']` directly, yielding `0.7746`.
- **Verdict:** True, verifiable ground truth for the baseline checkpoint is **0.7746**.

**Task 2: Checkpoint, Hyperparameter & Model Selection Verification:**
- All 3 model checkpoints (`baseline_1dcnn_best.pt`, `resnet_best.pt`, `attention_best.pt`) verified present, intact, and loadable via PyTorch.
- **Weight-Decay Discrepancy Resolved:** Direct inspection of `checkpoint["optimizer_state_dict"]["param_groups"][0]["weight_decay"]` confirms all three models used `weight_decay = 0.0001` ($1e-4$), NOT $1e-2$ (which was an auditor transcription typo in the prior narrative table).
- **Hyperparameter Equality & Controlledness:** All three experiments genuinely used identical configurations: AdamW, initial $lr=1e-3$, $weight\_decay=1e-4$, ReduceLROnPlateau(factor=0.5, patience=2, mode="max"), batch size 64, BCEWithLogitsLoss, and seed 42. Active learning rate at checkpoint selection reflects deterministic scheduler stepping: Baseline (Epoch 10, $lr=5e-4$), ResNet (Epoch 9, $lr=5e-4$), Attention (Epoch 8, $lr=1e-3$).
- Label ordering confirmed identical across all models: `['NORM', 'MI', 'STTC', 'CD', 'HYP']`.
- Model selection criterion verified: strictly `val_macro_auc` on Fold 9.

**Task 3: Metric Calculation Verification:**
- Continuous predicted probabilities passed to `roc_auc_score` (continuous AUC verified).
- Thresholding at 0.5 applied exclusively to F1, precision, and recall.
- Macro metrics calculated via unweighted arithmetic mean; micro metrics aggregated globally.

**Task 4: Calibration Verification:**
- ECE calculated across 10 equal-width bins on validation fold 9.
- Temperature scaling parameter $T$ fitted on validation fold 9 logits using L-BFGS-B, and ECE evaluated on that same fold.
- *Calibration Scope Disclosure:* These are validation-set re-calibration results; independent calibration generalization on an unseen split remains unverified until test Fold 10 evaluation.
- Verified that temperature scaling preserves rank ordering (AUC delta = 0.0000).

**Task 5: Robustness Verification:**
- Seed (42) controlled, evaluated on identical 2,183 validation records.
- Perturbations confirmed applied to post-normalized signal tensors; magnitudes reported strictly in dimensionless normalized units ($\sigma_{\text{norm}}, A_{\text{norm}}$) rather than physical mV.
- Clinical Governance Disclosure: Synthetic tests evaluate mathematical sensitivity of normalized models, not clinical robustness.

**Task 6: Grad-CAM Verification:**
- Verified 1D temporal Grad-CAM formulation on validation record 8 (`00008_hr`).
- All 5 class heatmaps confirmed valid (shape 1000, range [0, 1], finite). Clinical disclaimer confirmed.

**Task 7: Test Suite & Reproducibility:**
- Pytest suite: 42 passed in 6.54s.
- React frontend: `npm run build` completed in 1.20s with 0 errors.
- Test Fold 10 status: Verified untouched and pristine.
- Data privacy: `.gitignore` verified; no raw data or credentials committed.

---

### 2026-10-11 — Milestone 5: Security, Encryption & Backend Integration (VERIFIED)

**Scope:**
Implementation of NIST SP 800-38D compliant AES-256-GCM authenticated report encryption and a production-grade FastAPI backend service integrating model inference, calibrated probability outputs, temporal Grad-CAM explanations, and secure diagnostic report workflows.

**1. AES-256-GCM Secure Report Workflow (`ml/security/encryption.py`):**
- **Cryptographic Standard:** AES-GCM via Python `cryptography.hazmat.primitives.ciphers.aead.AESGCM`.
- **Key Management:** 256-bit (32 bytes) symmetric key. Supported via `AES_KEY_B64` environment variable or ephemeral key generation. Never hardcoded or logged.
- **Nonce Guarantee:** Cryptographically secure 96-bit (12 bytes) fresh nonce generated via `os.urandom(12)` on *every* encryption under a given key. Zero nonce collisions verified across consecutive encryptions.
- **Integrity & Authenticity:** 128-bit (16 bytes) authentication tag. Authenticated Additional Data (AAD) binds non-secret metadata (schema version, record identifier).
- **Tamper Detection:** Modifying ciphertext, nonce, tag, or AAD immediately raises `AuthenticationError` and halts decryption before exposing any plaintext.
- **Benchmarking Results (`reports/security_benchmark.json`, $N=1000$ trials):**
  - Plaintext payload: 612 bytes
  - Ciphertext + Tag: 628 bytes (tag overhead = 16 bytes)
  - Mean encryption latency: **0.0139 ms** (std: 0.0043 ms, p95: 0.0158 ms)
  - Mean decryption latency: **0.0107 ms** (std: 0.0018 ms, p95: 0.0118 ms)
  - *Conclusion:* Cryptographic overhead is negligible ($< 0.02$ ms) compared to neural network inference latency ($\sim 2$–$5$ ms).

**2. FastAPI Backend Service (`backend/app.py`, `backend/model_service.py`):**
- **Loaded Model:** Selected baseline checkpoint (`checkpoints/baseline_1dcnn_best.pt`), evaluated on validation Fold 9 (AUC 0.9295).
- **Implemented REST Endpoints:**
  - `GET /health`: Returns service status, device (CPU/CUDA), and loaded model name (no secrets exposed).
  - `GET /metadata`: Returns target labels `['NORM', 'MI', 'STTC', 'CD', 'HYP']`, 12 lead names, 100 Hz sampling rate, 1,000 samples, temperature $T=1.113$, threshold 0.5, and research disclaimer.
  - `POST /predict`: Validates 12-lead signal shape `(12, 1000)` or `(1000, 12)`, verifies finiteness (rejects NaNs/Infs), standardizes z-score, and outputs raw and calibrated probabilities.
  - `POST /explain`: Generates 1,000-sample temporal Grad-CAM heatmap for specified target class, reports peak activation timestamp, and computes top activating leads.
  - `POST /reports/encrypt`: Encrypts diagnostic report payload into Base64 envelope with fresh nonce and AAD.
  - `POST /reports/decrypt`: Decrypts and authenticates envelope, securely rejecting any tampered payload with 400 Bad Request.
  - `GET /records/demo`: Pre-extracted PTB-XL validation records (Record 8 [MI], Record 10 [NORM], Record 26 [STTC]) with full 12-lead waveforms for interactive testing.

**3. React Dashboard Integration (`ai-ecg-dashboard/`):**
- Replaced placeholder panels with functional, interactive views connected to the backend API (`http://127.0.0.1:8000`):
  - **ECG Analysis View (`ECGAnalysisView.jsx`):** Record selector for pre-approved validation records (PTB-XL-VAL-08, 10, 26), live 12-lead voltage waveform viewer (`RealECGChart.jsx`), run inference action, calibrated probability progress bars for all 5 classes (`PredictionPanel.jsx`), binary positive/negative threshold badges, latency indicator, and ground-truth validation tags.
  - **Explainability View (`ExplainabilityView.jsx`):** Class-specific Grad-CAM selector, 1,000-sample temporal heatmap overlay aligned with ECG time axis, peak activation timestamp, lead energy power ranking, and clinical governance disclaimer.
  - **Secure Reports View (`SecureReportsView.jsx`):** Structured report generator (no PHI), AES-256-GCM encryption with 96-bit nonce, interactive adversary tamper simulator (demonstrating cryptographic tamper detection rejection with HTTP 400), and authorized decryption.
  - **Settings View (`SettingsView.jsx`):** API connection status, compute device info (NVIDIA GTX 1650), active checkpoint metadata, temperature calibration setting ($T=1.113$), decision threshold (0.50), and research disclaimers.
  - **API Client (`api.js`):** Modular client with environment configuration (`VITE_API_URL`), error handling, and zero client-side secret exposure.

**4. End-to-End Test Suite & Verification:**
- New test modules verified:
  - `tests/test_security.py`: 8 tests covering key generation, round-trip, ciphertext tampering, nonce tampering, AAD tampering, nonce uniqueness, and benchmark execution.
  - `tests/test_backend.py`: 14 integration tests covering all FastAPI endpoints, record lookup, NaN/Inf rejection, and input validation.
  - `tests/test_end_to_end.py`: Comprehensive end-to-end pipeline test traversing Health -> Metadata -> Demo Records -> Prediction -> Grad-CAM -> AES-GCM Encrypt -> Adversarial Tamper Rejection -> Verified Decryption.
- **Full Test Suite Status:** **65 / 65 passed in 9.63s** (`pytest tests/`).
- **Frontend Status:** React dashboard builds in **1.04s** (`npm run build`) with zero lint or packaging errors.
- **Held-Out Test Set (Fold 10):** Verified 100% pristine and untouched. Zero data leakage.

**Status:** Milestone 5 PASSED. Fully verified and ready for review.

---

### 2026-10-12 — Milestone 5: Post-Integration Audit & Verification (VERIFIED)

**Scope:**
Comprehensive post-integration verification of Milestone 5 covering:
1. Training/inference preprocessing parity (norm stats, lead order, tensor shapes, numerical stability).
2. Traceability of validation records (`PTB-XL-VAL-08` / `00008_lr`), sampling rate (100 Hz), and waveform provenance.
3. Deterministic inference smoke test reporting raw/calibrated probabilities and documenting classification errors.
4. Strict cryptographic boundary enforcement (server-side key isolation, zero browser key injection).
5. Explicit security scope and boundary documentation (AEAD vs TLS/Auth).
6. Regression test execution across all 69 tests and clean Vite production build.

**1. Preprocessing Parity Audit (`backend/model_service.py` vs `ml/data_pipeline/dataset.py`):**
- **Discrepancy Detected:** Previously, `model_service.validate_and_preprocess_signal` used dynamic instance normalization (`np.mean`, `np.std`), whereas the CNN was trained using dataset-level z-score standardization (`norm_stats.json` fitted on Folds 1–8: `(sig - means) / (stds + 1e-6)`). Furthermore, `data/demo_records.json` had pre-normalized waveforms, risking double-normalization.
- **Correction Implemented:**
  - `model_service.py` updated to load `means` and `stds` from `norm_stats.json` via `load_norm_stats()`.
  - Normalization convention strictly aligned: `(signal_12x1000 - self.norm_means) / (self.norm_stds + 1e-6)`.
  - `data/demo_records.json` updated to store true raw physiological waveforms in millivolts (mV) extracted directly from PTB-XL `records100/`.
  - Duplicate dead `predict` method removed from `backend/model_service.py`.
- **Parity Verification:** Bitwise maximum absolute difference between `model_service` inference tensor and training pipeline `preprocess_signal` on raw WFDB record: **`0.000000e+00`** across all leads. Max difference between model inference probabilities and cached validation tensor probabilities: **`0.000000e+00`**.

**2. Waveform Provenance & Sampling Rate Audit (`PTB-XL-VAL-08`):**
- **Provenance Tracing:**
  - Metadata `ptbxl_database.csv` row `ecg_id=8`: `strat_fold=9`, `filename_lr=records100/00000/00008_lr`, `filename_hr=records500/00000/00008_hr`.
  - Local disk audit: `data/raw/ptb-xl/records100/00000/00008_lr.dat` and `.hea` exist (100% verified). `records500/` was not downloaded in Milestone 1 and does not exist locally.
  - Signal properties verified via WFDB: sampling rate = **100 Hz** (`fs=100`), length = 1,000 samples (10.0 s), 12 channels (`rec.units = ['mV', ...]`).
  - Documentation note: Prior references to `00008_hr` reflected the metadata column name for 500 Hz records, but the actual waveform used in this project is strictly `00008_lr` at 100 Hz. `data/demo_records.json` now explicitly records `source_record: "records100/00000/00008_lr"` and `units: "mV"`.

**3. Deterministic Prediction Smoke Test (`PTB-XL-VAL-08`, Fold 9):**
- **Ground Truth:** `{'NORM': 0.0, 'MI': 1.0, 'STTC': 0.0, 'CD': 0.0, 'HYP': 0.0}` (SCP: `IMI` -> Inferior Myocardial Infarction).
- **Actual Model Outputs:**
  - `NORM`: Raw probability = **0.8512** (Calibrated $T=1.113$: **0.8202**) -> Binary output: **TRUE** (Threshold = 0.5)
  - `MI`: Raw probability = **0.1159** (Calibrated $T=1.113$: **0.1444**) -> Binary output: **FALSE**
  - `STTC`: Raw probability = **0.0113** (Calibrated $T=1.113$: **0.0182**) -> Binary output: **FALSE**
  - `CD`: Raw probability = **0.0253** (Calibrated $T=1.113$: **0.0371**) -> Binary output: **FALSE**
  - `HYP`: Raw probability = **0.0038** (Calibrated $T=1.113$: **0.0072**) -> Binary output: **FALSE**
- **Classification Error Identification:**
  - **False Positive (NORM):** Model predicts NORM=True despite ground truth being NORM=False.
  - **False Negative (MI):** Model predicts MI=False despite ground truth being MI=True.
  - Note: Predictions are recorded deterministically as evaluated without fabrication or overwriting.

**4. Encryption-Key Boundary Audit:**
- **Boundary Verification:**
  - `backend/schemas.py`: `key_b64` parameter removed from production-facing schemas `EncryptReportRequest` and `DecryptReportRequest`.
  - `backend/app.py`: `/reports/encrypt` and `/reports/decrypt` strictly load symmetric key from server environment variable `AES_KEY_B64`. If unconfigured, a 500 Internal Server Error is returned.
  - Frontend client (`ai-ecg-dashboard/src/services/api.js` & `SecureReportsView.jsx`): Zero secret keys are hardcoded, requested, sent, or handled in browser memory.
  - No secrets or keys are returned in API responses or printed in server logs.

**5. Security Scope & Boundary Documentation:**
- `ml/security/encryption.py` module docstring updated with explicit security boundary:
  - AES-256-GCM provides symmetric AEAD (confidentiality, integrity, authenticity) for payloads at rest.
  - AES-256-GCM alone does NOT provide Transport Layer Security (TLS/HTTPS for network transit), endpoint authentication, user identity management, or access authorization (RBAC).
- Decryption tests confirm that:
  - Modified ciphertext raises `AuthenticationError` (HTTP 400).
  - Modified Authenticated Additional Data (AAD) raises `AuthenticationError` (HTTP 400).
  - Modified nonce raises `AuthenticationError` (HTTP 400).

**6. Regression Suite & Build Status:**
- `pytest tests/`: **69 / 69 passed** (including new parity test, smoke test, and AAD tamper test).
- `npm run build` (Vite 8.3.4): Built in **3.00s**, 0 errors, gzip bundle 82.30 kB.
- Raw data and checkpoints remained 100% untouched. Test Fold 10 remained untouched.

---

### 2026-10-23 — Phase 2: Secure Transmission Implementation and Experimental Evaluation (AUDITED & VERIFIED)

**Working Paper Focus:** “Secure Transmission of Explainable ECG Reports: Integrity Verification and Communication-Overhead Evaluation.”  
**Approved Degree Title:** “An Explainable Deep Learning Framework for ECG-Based Cardiovascular Disease Detection with Secure Encrypted Medical Data Transmission.”

**1. Architectural Implementation:**
- **Report Schema (`ml/security/report_schema.py`):** Extended schema to v2.0.0 (`ExplainableECGReport`) defining structured diagnostic reports with fixed 5-class canonical ordering `['NORM', 'MI', 'STTC', 'CD', 'HYP']`, explicit model metadata (`baseline_1dcnn_best.pt`), and optional full 1,000-point temporal Grad-CAM heatmaps normalized to $[0.0, 1.0]$. Built canonical Authenticated Additional Data (`generate_report_aad()`) and semantic cross-validation (`validate_semantic_consistency()`).
- **Anti-Replay & Freshness Protection (`ml/security/replay_protection.py`):** Implemented in-memory sliding window cache (`ReplayProtectionCache`) with 300s expiration, 30s clock-skew margin, thread-safe lock, and bounded memory eviction (max 10,000 IDs).
- **Sender Module (`ml/security/transmission_sender.py`):** Client-side module implementing deterministic canonical serialization, local AES-256-GCM encryption with 96-bit cryptographically random nonces, AAD construction, and HTTP dispatch to both `/reports/ingest` and `/reports/ingest-plaintext` with precise client-side timing instrumentation.
- **Receiver Routes (`backend/app.py`, `backend/schemas.py`):** Implemented `/reports/ingest` and `/reports/ingest-plaintext`. Cryptographic AEAD authentication is strictly evaluated *before* untrusted AAD deserialization. Enforces replay protection, semantic cross-validation, and schema validation. Returns minimal `IngestReceiptResponse` with zero plaintext leakage and zero key exposure.
- **Frontend Dashboard Integration (`ai-ecg-dashboard/src/components/SecureReportsView.jsx`):** Added report type toggle (Summary vs Full Explainable with 1,000-pt Grad-CAM), live round-trip metric measurements, live adversarial attack buttons (ciphertext bit-flip and message replay), and verified empirical benchmark stat cards. Clean build verified via `npm run build`.

**2. Benchmark Execution Configuration:**
- **Runner:** `ml/security/benchmark_transmission.py`
- **Network Architecture:** Separate client and uvicorn receiver server processes communicating over HTTP loopback (`http://127.0.0.1:8000`).
- **Iterations:** 50 warm-up iterations + 500 timed trials per configuration (2,000 trials total) interleaved randomly to eliminate ordering bias + 500 adversarial tamper/replay injection trials.
- **Raw Data Artifacts:**
  - `reports/transmission_benchmark_raw.json`: 2,000 raw per-trial transmission records.
  - `reports/transmission_tamper_raw.json`: 500 raw per-trial adversarial attack records.
  - `reports/transmission_benchmark_summary.json`: Aggregated descriptive statistics.
- **Hardware/Software Environment:** Windows 11 AMD64 (12 logical processors), Python 3.12.0, FastAPI 0.143.0, Uvicorn 0.54.0, PyTorch 2.14.1+cu126.

**3. Metric Definitions & Non-Overlapping Timing Methodology:**
- **Application-Layer Payload Size:** Represents the exact UTF-8 byte count of the serialized HTTP JSON request body (`content=...`). It does **not** include HTTP headers, TCP/IP headers, or link-layer/loopback framing.
- **Application-Payload Overhead (%):** Calculated strictly as:
  $$\text{Overhead \%} = \frac{\text{Encrypted Envelope Body Bytes} - \text{Plaintext Body Bytes}}{\text{Plaintext Body Bytes}} \times 100$$
- **Report Serialization ($t_{\text{ser\_rep}}$):** Time to serialize the structured report dictionary into canonical UTF-8 JSON bytes (`plaintext_bytes`). Performed **exactly once** and reused directly during encryption with zero duplicate serialization.
- **Pure Cryptographic Operation ($t_{\text{enc\_crypto}}$):** Time to execute pure AES-256-GCM AEAD operations on the client: 96-bit CSPRNG nonce generation (`os.urandom(12)`), compact AAD serialization, `AESGCM(key).encrypt()`, and Base64 encoding. Does **not** re-serialize the report payload ($0.0\text{ ms}$ for plaintext).
- **Envelope Wire Serialization ($t_{\text{ser\_env}}$):** Time to serialize the encrypted envelope dictionary into wire JSON bytes ($0.0\text{ ms}$ for plaintext).
- **Client HTTP Round-Trip Time ($t_{\text{http\_rtt}}$):** Measured on the client side immediately before and after `http_client.post()`. **Receiver endpoint processing time ($t_{\text{proc}}$) is an internal component already included in $t_{\text{http\_rtt}}$.**
- **Receiver Processing Time ($t_{\text{proc}}$):** Measured independently on the server side inside the FastAPI endpoint handler (includes base64 decoding, AEAD decryption, replay check, semantic cross-validation, and schema validation).
- **RTT Excluding Measured Handler ($t_{\text{http\_rtt}} - t_{\text{proc}}$):** Represents client HTTP RTT minus server endpoint handler duration. **This is NOT pure network wire transit alone**; it encompasses client and server socket operations, TCP buffering, and ASGI framework layers outside the endpoint function.
- **Directly Observed Total E2E Latency ($t_{\text{e2e\_observed}}$):** Measured on the client with a **single continuous monotonic timer** spanning the entire transmission transaction from initial report dictionary to completed receipt response.
- **Derived Component Sum ($t_{\text{e2e\_component\_sum}}$):** The mathematical sum of the non-overlapping pre-dispatch and dispatch stages:
  $$t_{\text{e2e\_component\_sum}} = t_{\text{ser\_rep}} + t_{\text{enc\_crypto}} + t_{\text{ser\_env}} + t_{\text{http\_rtt}}$$
  *(Empirical verification confirms $t_{\text{e2e\_observed}} \approx t_{\text{e2e\_component\_sum}}$ within microseconds).*

**4. Empirical Application-Layer Payload and Overhead:**
| Report Type | Plaintext App Payload | Encrypted App Payload | Application Payload Overhead | Overhead (%) |
| :--- | :---: | :---: | :---: | :---: |
| **Summary Report** | 650 B | 1,218 B | +568 B | **+87.38%** (87.3846%) |
| **Full Explainable (1,000-pt Grad-CAM)** | 5,561 B | 7,762 B | +2,201 B | **+39.58%** (39.5792%) |

*Overhead Source:* The +568 B (summary) and +2,201 B (full) overheads originate from Base64 encoding of the 12-byte nonce, the ciphertext with embedded 16-byte authentication tag, the Base64 AAD string, and the JSON envelope field keys.

**5. Empirical Timing Distributions (500 Timed Trials per Configuration):**

*A. Directly Observed End-to-End Latency:*
| Configuration | Observed E2E Mean ± Std [ms] | Observed E2E Median [ms] | Observed E2E p95 [ms] | Encryption Delta (Mean) | Overhead (%) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Summary Plaintext** | 3.0511 ± 0.3212 | 2.9587 | 3.5951 | Baseline | Baseline |
| **Summary Encrypted** | 3.2779 ± 0.6384 | 3.1441 | 3.8232 | **+0.2268 ms** | **+7.43%** |
| **Full Plaintext** | 3.9337 ± 0.4581 | 3.7932 | 4.7953 | Baseline | Baseline |
| **Full Encrypted** | 4.2558 ± 0.6910 | 4.0889 | 5.1394 | **+0.3221 ms** | **+8.19%** |

*B. Non-Overlapping Component Breakdown (Mean ± Std [p95], in ms):*
| Metric | Summary Plaintext | Summary Encrypted | Full Plaintext | Full Encrypted |
| :--- | :---: | :---: | :---: | :---: |
| **Report Serialization ($t_{\text{ser\_rep}}$)** | 0.0478 ± 0.0125 [0.0718] | 0.0475 ± 0.0121 [0.0699] | 0.3186 ± 0.0827 [0.4905] | 0.3181 ± 0.0841 [0.4856] |
| **Pure Encryption Crypto ($t_{\text{enc\_crypto}}$)** | 0.0000 ± 0.0000 [0.0000] | 0.0618 ± 0.0192 [0.0892] | 0.0000 ± 0.0000 [0.0000] | 0.0969 ± 0.0242 [0.1359] |
| **Envelope Serialization ($t_{\text{ser\_env}}$)** | 0.0000 ± 0.0000 [0.0000] | 0.0199 ± 0.0051 [0.0298] | 0.0000 ± 0.0000 [0.0000] | 0.0446 ± 0.0121 [0.0664] |
| **Client HTTP RTT ($t_{\text{http\_rtt}}$)\*** | 2.9753 ± 0.3172 [3.5113] | 3.1163 ± 0.6358 [3.6698] | 3.5867 ± 0.4491 [4.4447] | 3.7630 ± 0.6872 [4.6468] |
| **Receiver Endpoint Handler ($t_{\text{proc}}$)\*\*** | 0.0887 ± 0.0198 [0.1170] | 0.1890 ± 0.0381 [0.2600] | 0.3597 ± 0.0792 [0.5050] | 0.7436 ± 0.1412 [1.0261] |
| **RTT Excl. Measured Handler\*\*\*** | 2.8866 ± 0.3164 [3.4206] | 2.9272 ± 0.6343 [3.4862] | 3.2269 ± 0.4475 [4.0722] | 3.0194 ± 0.6860 [3.9066] |
| **Derived Component Sum ($t_{\text{sum}}$)** | 3.0231 ± 0.3178 [3.5601] | 3.2454 ± 0.6368 [3.7997] | 3.9053 ± 0.4578 [4.7672] | 4.2226 ± 0.6908 [5.1054] |

*\*Client HTTP RTT inherently subsumes Receiver Endpoint Handler duration ($t_{\text{proc}}$).*  
*\*\*Receiver Endpoint Handler duration is measured independently inside the server endpoint handler.*  
*\*\*\*RTT Excl. Measured Handler is $(t_{\text{http\_rtt}} - t_{\text{proc}})$; it includes socket, network stack, and ASGI middleware overhead.*

**Plaintext vs. Encrypted Latency Analysis:**
- **Summary Report:** Directly observed mean E2E latency increases from $3.0511\text{ ms}$ to $3.2779\text{ ms}$ (delta = **+0.2268 ms**, **+7.43%**).
- **Full Explainable Report:** Directly observed mean E2E latency increases from $3.9337\text{ ms}$ to $4.2558\text{ ms}$ (delta = **+0.3221 ms**, **+8.19%**).
- **Cryptographic Efficiency:** Pure client-side AES-256-GCM encryption takes **0.0618 ms** for summary reports and **0.0969 ms** for full 1,000-point explainable reports. Even with receiver authentication, total security overhead on the loopback network is less than **0.35 ms**.

**6. Adversarial Integrity & Anti-Replay Evaluation (500 Executed Attack Trials):**
| Attack Vector | Injected Modification | Executed Trials | Rejection Rate (%) | Mean Rejection Latency (ms) | Median Latency (ms) | p95 Latency (ms) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `ciphertext_bit_flip` | Single bit flipped in Base64 ciphertext | 100 | **100.0%** (100/100) | 2.959 ms | 2.775 ms | 3.655 ms |
| `aad_bit_flip` | Single bit flipped in Base64 AAD | 100 | **100.0%** (100/100) | 2.762 ms | 2.686 ms | 3.324 ms |
| `nonce_truncation` | Nonce truncated to 8 bytes (< 12 bytes) | 100 | **100.0%** (100/100) | 2.874 ms | 2.809 ms | 3.486 ms |
| `message_replay` | Duplicate report ID submitted within window | 100 | **100.0%** (100/100) | 3.088 ms | 2.981 ms | 3.864 ms |
| `expired_timestamp` | Timestamp skewed > 300s into past | 100 | **100.0%** (100/100) | 3.168 ms | 3.076 ms | 3.904 ms |
| **Overall** | **Evaluated Attack Scenarios** | **500** | **100.0%** (500/500) | **2.970 ms** | **2.865 ms** | **3.647 ms** |

*Integrity Invariant & Scope Boundary:* Rejection rate was 100.0% **strictly for these 500 evaluated synthetic attack instances across 5 error/attack classes**. This does not constitute a proof of universal security against arbitrary theoretical, physical, side-channel, or network-layer attacks. In 100% of rejected trials, **zero plaintext was leaked**.

**7. Explicit Cryptographic Boundaries & Assumptions:**
- **Origin Field in AAD:** The inclusion of `"origin": "ECG-Capstone-Sender"` in AAD provides **domain separation and structural integrity binding**, NOT sender endpoint identity authentication. Because AES-256-GCM uses a symmetric pre-shared key (PSK), any entity holding the key could construct identical AAD. Asymmetric authentication (e.g., mTLS, digital signatures) is required for client identity verification.
- **Replay Protection Scope:** Replay defense uses an in-memory sliding-window cache (`ReplayProtectionCache`) protected by a thread lock. This implementation assumes a **single-process receiver instance**. In a multi-worker (e.g. Uvicorn `--workers > 1`) or multi-server distributed deployment, a centralized atomic store (e.g., Redis cluster) is required to prevent replays across separate worker processes.
- **Transport Security:** Loopback HTTP without TLS was used solely for controlled comparative benchmark isolation. Production deployment requires TLS 1.3.

**8. Verification and Regression:**
- Full repository test suite: **80 / 80 passed** in 55.78s (`pytest tests/`).
- Frontend production build: **Passed cleanly** (`npm run build` in 2.46s, 0 errors).
- Test fold 10: **100% untouched and preserved**.
- Checkpoints: `checkpoints/baseline_1dcnn_best.pt` **preserved intact**.






