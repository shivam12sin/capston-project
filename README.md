# ECG Intelligence — Explainable Deep Learning for ECG Analysis & Secure Medical Data Transmission

[![Python 3.12](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/)
[![PyTorch](https://img.shields.io/badge/PyTorch-2.0+-ee4c2c.svg)](https://pytorch.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-009688.svg)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-19-61dafb.svg)](https://react.dev/)
[![Tests](https://img.shields.io/badge/Tests-80%20Passed-brightgreen.svg)]()

A full-stack healthcare AI capstone framework (**ECG Intelligence**) that couples multi-label 12-lead electrocardiogram (ECG) deep learning classification with class-specific 1D Grad-CAM explainability, temperature-scaled calibration, and cryptographically secure report transmission using AES-256-GCM authenticated encryption.

> **Disclaimer**: Research and educational use only. Not intended for clinical diagnosis.

---

## Table of Contents

- [Project Overview](#project-overview)
- [Frontend Dashboard (`ECG Intelligence`)](#frontend-dashboard-ecg-intelligence)
- [System Architecture & Repository Structure](#system-architecture--repository-structure)
- [Dataset & Diagnostic Superclasses](#dataset--diagnostic-superclasses)
- [Deep Learning Models](#deep-learning-models)
- [Cryptographic Security & Threat Model](#cryptographic-security--threat-model)
- [Empirical Research Findings](#empirical-research-findings)
- [Quick Start Guide](#quick-start-guide)
  - [Prerequisites](#prerequisites)
  - [Option A: Single-Command Launcher (Recommended)](#option-a-single-command-launcher-recommended)
  - [Option B: Manual Two-Terminal Setup](#option-b-manual-two-terminal-setup)
  - [Running Tests](#running-tests)
  - [Benchmarks & Verification](#benchmarks--verification)
- [Documentation & Audit Trail](#documentation--audit-trail)
- [Security Disclosures & Operational Constraints](#security-disclosures--operational-constraints)

---

## Project Overview

Modern deep learning models achieve strong diagnostic accuracy on 12-lead ECGs, but practical medical deployment requires two essential capabilities:
1. **Explainability & Reliability**: Clinicians must understand which waveform regions drive model predictions, accompanied by calibrated confidence estimates.
2. **Confidentiality & Integrity in Transmission**: Explainable reports containing diagnostic predictions and 1,000-point saliency arrays must be securely transmitted between acquisition endpoints, backend services, and clinician dashboards without risking eavesdropping or undetected tampering.

This project implements an end-to-end framework addressing both challenges on the PTB-XL dataset:
- **Diagnostic Classification**: Multi-label classification across 5 clinical superclasses (`NORM`, `MI`, `STTC`, `CD`, `HYP`).
- **Temporal Explainability**: Class-specific 1D Grad-CAM generating saliency heatmaps across all 1,000 time steps of 10-second ECG recordings.
- **Model Calibration & Robustness**: Temperature scaling post-processing ($T = 1.1126$ for the deployed Baseline 1D CNN) reducing Expected Calibration Error (ECE), evaluated under Gaussian noise and baseline wander.
- **Secure Encrypted Transmission**: AES-256-GCM AEAD encryption with canonical JSON serialization, Authenticated Additional Data (AAD) binding, and sliding-window replay defense.
- **Healthcare SaaS Dashboard**: React 19 + Vite workspace (**ECG Intelligence**) integrating live backend inference, 12-lead waveform visualization, Grad-CAM overlays, structured reports, and interactive tamper/replay demonstrations.

---

## Frontend Dashboard (`ECG Intelligence`)

The frontend (`ai-ecg-dashboard/`) is structured as a doctor-facing healthcare SaaS workspace with five views:

1. **Overview**: Workspace landing page with quick-start actions, sample PTB-XL validation records loaded live from `/records/demo`, quick-access navigation, and compact system status.
2. **ECG Analysis**: Full-width 12-lead ECG waveform visualization with sample selection or validated ECG JSON upload, 5-class AI prediction, calibrated vs. raw probability toggle, and class-specific 1D Grad-CAM heatmap overlay.
3. **Reports**: Structured medical report view (`ExplainableECGReport v2.0.0` schema) with 5-class diagnostic findings, Grad-CAM summary, print/JSON export, and separate **Doctor's Review Notes** (kept outside the encrypted report payload).
4. **Secure Sharing**: 5-step cryptographic workflow (`Prepare Report → Encrypt Report → Transmit to Receiver → Verify Integrity & Auth → Decrypt & Inspect`), separated **Security & Tamper Demonstrations** (ciphertext bit-flip, replay attack, invalid envelope, plaintext baseline), and Phase 2 transmission benchmark comparison.
5. **System & Research**: Full academic capstone reference, model/calibration/robustness metrics, transmission benchmark methodology, and documented limitations.

---

## System Architecture & Repository Structure

```
Capston-project/
├── backend/                        # FastAPI REST API Service
│   ├── app.py                      # Application endpoints (/health, /metadata, /records/demo, /predict, /explain, /reports/...)
│   ├── config.py                   # Central server, calibration, and model settings
│   ├── model_service.py            # Model loading, inference, preprocessing parity, 1D Grad-CAM
│   └── schemas.py                  # Pydantic request/response schemas
├── checkpoints/                    # Trained Model Checkpoints
│   ├── baseline_1dcnn_best.pt      # Deployed Baseline 1D CNN weights (Fold 9 Val Macro-AUC: 0.9295)
│   ├── resnet_best.pt              # 1D Residual Network weights
│   └── attention_best.pt           # Attention-augmented 1D CNN weights
├── data/                           # Data Directory
│   ├── demo_records.json           # Standardized validation records for deterministic demo/testing
│   ├── processed/                  # Cached tensor splits (folds 1-8 train, fold 9 val)
│   └── raw/ptb-xl/                 # PTB-XL v1.0.3 database records and annotations (100 Hz)
├── docs/                           # Documentation & Audit Artifacts
│   ├── data_card.md                # PTB-XL dataset specification and split definitions
│   ├── experiment_log.md           # Full audit trail across Milestones 0 through 5 + Phase 2
│   └── ECG_Capstone_Master_Implementation_Plan.docx  # Master project blueprint
├── ml/                             # Machine Learning & Cryptographic Core
│   ├── data_pipeline/              # Dataset loading, label mapping, normalization stats
│   ├── evaluation/                 # Metrics, temperature calibration, robustness testing
│   ├── explainability/             # 1D Grad-CAM implementation for 12-lead time series
│   ├── models/                     # PyTorch architectures (Baseline CNN, ResNet-1D, Attention-1DCNN)
│   ├── security/                   # AES-256-GCM, envelope schemas, replay protection, benchmark
│   └── training/                   # Model training loops with deterministic seeding
├── reports/                        # Empirical Research Results & Benchmark Artifacts
│   ├── model_comparison.json       # Comparative evaluation of the 3 architectures
│   ├── calibration_benchmarks.json # ECE and temperature scaling results
│   ├── robustness_benchmarks.json  # Noise & baseline drift evaluations
│   ├── transmission_benchmark_raw.json     # 2,000 raw secure transmission trials
│   ├── transmission_benchmark_summary.json # Audited empirical timing distributions
│   └── transmission_tamper_raw.json        # 500 adversarial attack test trials
├── scripts/                        # Standalone Verification Utilities
│   └── verify_transmission_benchmarks.py  # Independent verification of transmission metrics
├── tests/                          # Automated Pytest Suite (80 test cases)
├── ai-ecg-dashboard/               # React 19 + Vite UI ("ECG Intelligence")
├── run.py                          # Single-command launcher for FastAPI backend + Vite frontend
├── .env.example                    # Environment variable template
├── pytest.ini                      # Pytest discovery and directory configuration
└── requirements.txt                # Python dependencies
```

---

## Dataset & Diagnostic Superclasses

- **Source**: PTB-XL v1.0.3 (PhysioNet), 100 Hz sampling rate, 12 standard leads ($I, II, III, aVR, aVL, aVF, V1, V2, V3, V4, V5, V6$).
- **Signal Dimension**: Shape `(12, 1000)` representing 10.0 seconds of recording.
- **Preprocessing**: Channel-wise z-score normalization using fixed statistics computed strictly over training folds 1–8 (`norm_stats.json`).
- **Target Superclasses** (Fixed canonical order):
  1. `NORM`: Normal ECG
  2. `MI`: Myocardial Infarction
  3. `STTC`: ST/T Change
  4. `CD`: Conduction Disturbance
  5. `HYP`: Hypertrophy
- **Partitioning Protocol** (21,799 total records across 18,869 patients):
  - Training: Folds 1–8 (17,418 records)
  - Validation: Fold 9 (2,183 records)
  - Protected Test: Fold 10 (2,198 records) — **strictly preserved and unaccessed**.

---

## Deep Learning Models

Evaluated on PTB-XL Fold 9 validation (`reports/model_comparison.json`):

1. **Baseline 1D CNN** *(Active Deployed Model)*:
   - 4 convolutional blocks with batch normalization, ReLU activation, max-pooling, and global average pooling.
   - Trainable Parameters: `186,693`.
   - Validation Macro-AUC: **0.9295** | Macro-F1: **0.7244** | Micro-F1: **0.7746**.
   - Optimal Temperature: $T = 1.1126$ (ECE reduced from `0.0240` to `0.0207`).
2. **ResNet-1D**:
   - Residual 1D convolutional network with skip connections for deeper feature propagation.
   - Trainable Parameters: `413,093`.
   - Validation Macro-AUC: **0.9140** | Macro-F1: **0.7012** | Micro-F1: **0.7541**.
   - Optimal Temperature: $T = 1.6563$ (ECE reduced from `0.0570` to `0.0361`).
3. **Attention-1DCNN**:
   - Multi-head self-attention layer integrated into the feature extractor to capture non-local temporal dependencies.
   - Trainable Parameters: `121,413`.
   - Validation Macro-AUC: **0.9219** | Macro-F1: **0.7252** | Micro-F1: **0.7612**.
   - Optimal Temperature: $T = 1.2150$ (ECE reduced from `0.0287` to `0.0188`).

---

## Cryptographic Security & Threat Model

The research focus includes secure transmission of explainable clinical reports over untrusted channels:
- **Cipher**: AES-256 in Galois/Counter Mode (`AES-256-GCM`), providing Authenticated Encryption with Associated Data (AEAD).
- **Nonce/IV**: 96-bit cryptographically secure pseudorandom nonce generated fresh per message (`os.urandom(12)`).
- **Authenticated Additional Data (AAD)**: Canonical JSON binding critical metadata (`sender_id`, `receiver_id`, `record_id`, `schema_version`, and ISO-8601 UTC `timestamp`) to the ciphertext. Any modification to AAD aborts decryption.
- **Replay Protection**: Receiver enforces an in-memory sliding window cache tracking nonces with timestamp validation (max allowed skew: 300 seconds).
- **Adversarial Evaluation**: Tested against 500 adversarial attack trials (100 ciphertext bit-flips, 100 AAD bit-flips, 100 nonce truncations, 100 replay attacks, 100 expired timestamps) with **100.0% rejection rate** and 0 bytes of plaintext leaked.

---

## Empirical Research Findings

Evaluated over $N = 2,000$ transmission trials (500 per configuration) on Windows 11 (AMD64, 12 cores):

| Report Content | Mode | App Payload Size | Pure Crypto Latency | Directly Observed E2E Latency | Latency Delta vs Plaintext |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Summary Report** | Plaintext | 650 B | — | 3.051 ms ± 0.321 | — |
| | **AES-256-GCM** | 1,218 B | **0.062 ms** | 3.278 ms ± 0.638 | **+0.227 ms (+7.4%)** |
| **Full Explainable** (1,000 floats) | Plaintext | 5,561 B | — | 3.934 ms ± 0.458 | — |
| | **AES-256-GCM** | 7,762 B | **0.097 ms** | 4.256 ms ± 0.691 | **+0.322 ms (+8.2%)** |

**Key Takeaways**:
- Full 1,000-point explainable report encryption adds less than **0.10 ms** of pure cryptographic processing time.
- End-to-end latency overhead across local HTTP loopback is only **+8.2% (+0.32 ms)**.
- Application-layer payload size increases by **+39.58%** due to Base64 encoding and cryptographic envelope metadata.

---

## Quick Start Guide

### Prerequisites
- Python 3.10+ (Python 3.12 recommended)
- Node.js 18+ and npm
- NVIDIA GPU with CUDA support (optional, falls back gracefully to CPU)

First-time dependency setup:
```bash
git clone <repo-url>
cd Capston-project

# Create and activate Python virtual environment
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env

# Install frontend dependencies
npm --prefix ai-ecg-dashboard install
```

### Option A: Single-Command Launcher (Recommended)

From the repository root, `run.py` launches both the FastAPI backend (`http://127.0.0.1:8000`) and Vite frontend (`http://localhost:5173`), and shuts both down cleanly on `Ctrl+C`:

```bash
# Windows (without activating .venv):
.venv\Scripts\python run.py

# Or with .venv activated (Windows / Linux / macOS):
python run.py
```

- **Dashboard**: `http://localhost:5173`
- **API Docs**: `http://127.0.0.1:8000/docs`

### Option B: Manual Two-Terminal Setup

Terminal 1 (Backend):
```bash
.venv\Scripts\python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload
```

Terminal 2 (Frontend):
```bash
cd ai-ecg-dashboard
npm run dev
```

### Running Tests

Run the full automated backend & ML test suite (80 tests):
```bash
.venv\Scripts\pytest
```

Run frontend lint and production build checks:
```bash
npm --prefix ai-ecg-dashboard run lint
npm --prefix ai-ecg-dashboard run build
```

### Benchmarks & Verification

To run the complete 2,000-trial transmission benchmark and 500-trial adversarial suite:
```bash
python ml/security/benchmark_transmission.py
```

To run the independent statistical verification script:
```bash
python scripts/verify_transmission_benchmarks.py
```

---

## Documentation & Audit Trail

- [docs/data_card.md](docs/data_card.md): Dataset origin, fold assignments, signal processing parameters, and diagnostic label taxonomy.
- [docs/experiment_log.md](docs/experiment_log.md): Exhaustive engineering audit trail, calibration curves, hyperparameter audits, and Phase 2 timing methodologies.
- [docs/ECG_Capstone_Master_Implementation_Plan.docx](docs/ECG_Capstone_Master_Implementation_Plan.docx): Master capstone implementation blueprint.

---

## Security Disclosures & Operational Constraints

1. **Transport Security**: The prototype benchmarks use local HTTP loopback. In clinical production, transmission MUST occur over **TLS 1.3** to provide channel binding and protect transport headers.
2. **Key Management**: Symmetric key distribution is simulated using a pre-shared 256-bit key. Production clinical systems require asymmetric Public Key Infrastructure (PKI / X.509) or HSM-backed key exchange.
3. **Replay Cache Scope**: The anti-replay sliding window operates in-memory within a single process. Multi-instance load-balanced deployments require centralized state stores (e.g., Redis) or database sequence numbers.
4. **Data Isolation**: Held-out Fold 10 remains strictly reserved for final blinded evaluation and is never accessed during training, validation, or benchmarking.
