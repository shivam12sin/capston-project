# Explainable Deep Learning Framework for ECG-Based Cardiovascular Disease Detection with Secure Medical Data Transmission

[![Python 3.12](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/)
[![PyTorch](https://img.shields.io/badge/PyTorch-2.0+-ee4c2c.svg)](https://pytorch.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-009688.svg)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-19-61dafb.svg)](https://react.dev/)
[![Tests](https://img.shields.io/badge/Tests-80%20Passed-brightgreen.svg)]()

A comprehensive, clinical-grade capstone framework that couples multi-label 12-lead electrocardiogram (ECG) deep learning classification with class-specific temporal Grad-CAM explainability, model calibration, and cryptographically secure report transmission using AES-256-GCM authenticated encryption.

---

## Table of Contents

- [Project Overview](#project-overview)
- [System Architecture & Repository Structure](#system-architecture--repository-structure)
- [Dataset & Diagnostic Superclasses](#dataset--diagnostic-superclasses)
- [Deep Learning Models](#deep-learning-models)
- [Cryptographic Security & Threat Model](#cryptographic-security--threat-model)
- [Empirical Research Findings](#empirical-research-findings)
- [Quick Start Guide](#quick-start-guide)
  - [Prerequisites](#prerequisites)
  - [1. Backend Setup](#1-backend-setup)
  - [2. Frontend Dashboard Setup](#2-frontend-dashboard-setup)
  - [3. Running Tests](#3-running-tests)
  - [4. Benchmarks & Verification](#4-benchmarks--verification)
- [Documentation & Audit Trail](#documentation--audit-trail)
- [Security Disclosures & Operational Constraints](#security-disclosures--operational-constraints)

---

## Project Overview

Modern deep learning models achieve high diagnostic accuracy on 12-lead ECGs, but clinical deployment requires two essential capabilities:
1. **Explainability & Reliability**: Clinicians must understand which waveform regions drive model predictions, accompanied by well-calibrated confidence estimates.
2. **Confidentiality & Integrity in Transmission**: Explainable medical reports containing sensitive diagnostic predictions and 1,000-point saliency arrays must be securely transmitted between edge acquisition devices, hospital servers, and clinician dashboards without risking eavesdropping or undetected tampering.

This project implements an end-to-end framework addressing both challenges using the benchmark PTB-XL dataset:
- **Diagnostic Classification**: Multi-label classification across 5 clinical superclasses (`NORM`, `MI`, `STTC`, `CD`, `HYP`).
- **Temporal Explainability**: Class-specific 1D Grad-CAM generating saliency heatmaps along the 1,000 time steps of 10-second ECG recordings.
- **Model Calibration & Robustness**: Temperature scaling post-processing ($T=1.113$) reducing Expected Calibration Error (ECE) and testing under Gaussian noise and baseline wander.
- **Secure Encrypted Transmission**: AES-256-GCM AEAD encryption with canonical JSON serialization, authenticated additional data (AAD) binding, and sliding-window replay defense.
- **Interactive Clinical Dashboard**: Full-stack Vite + React UI integrating real-time inference, waveform visualization, heatmaps, and adversarial defense simulation.

---

## System Architecture & Repository Structure

```
Capston-project/
├── backend/                        # FastAPI REST API Service
│   ├── app.py                      # Application endpoints (/predict, /explain, /transmission/...)
│   ├── config.py                   # Central server and model settings
│   ├── model_service.py            # Model loading, inference, preprocessing parity, Grad-CAM
│   └── schemas.py                  # Pydantic request/response schemas
├── checkpoints/                    # Trained Model Checkpoints
│   ├── baseline_1dcnn_best.pt      # Best baseline 1D CNN weights (Fold 9 Val Macro-AUC: 0.893)
│   ├── resnet_best.pt              # 1D Residual Network weights
│   └── attention_best.pt           # Attention-augmented 1D CNN weights
├── data/                           # Data Directory
│   ├── demo_records.json           # Standardized validation records for deterministic demo/testing
│   ├── processed/                  # Cached tensor caches (folds 1-8 train, fold 9 val)
│   └── raw/ptb-xl/                 # PTB-XL v1.0.3 database records and annotations (100 Hz)
├── docs/                           # Documentation & Audit Artifacts
│   ├── data_card.md                # PTB-XL dataset specification and split definitions
│   ├── experiment_log.md           # Full audit trail across Milestones 0 through 5 + Phase 2
│   └── ECG_Capstone_Master_Implementation_Plan.docx  # Master project blueprint
├── ml/                             # Machine Learning & Cryptographic Core
│   ├── data_pipeline/              # Dataset loading, label mapping, normalization stats
│   ├── evaluation/                 # Metrics, temperature calibration, robustness testing
│   ├── explainability/             # 1D Grad-CAM implementation for 12-lead time series
│   ├── models/                     # PyTorch architectures (Baseline CNN, ResNet-1D, Attention)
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
├── ai-ecg-dashboard/               # React + Vite Clinical Decision Support UI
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
- **Partitioning Protocol**:
  - Training: Folds 1–8 (17,441 records)
  - Validation: Fold 9 (2,193 records)
  - Protected Test: Fold 10 (2,203 records) — **strictly preserved and unaccessed**.

---

## Deep Learning Models

1. **Baseline 1D CNN**:
   - 4 convolutional blocks with batch normalization, ReLU activation, max-pooling, and global average pooling.
   - Parameters: ~561K.
   - Validation Macro-AUC: **0.8930** | Micro-F1: **0.7746**.
2. **ResNet-1D**:
   - Residual 1D convolutional network with skip connections for deeper feature propagation.
   - Parameters: ~1.25M.
   - Validation Macro-AUC: **0.8998** | Micro-F1: **0.7831**.
3. **Attention-Augmented 1D CNN**:
   - Multi-head self-attention layer integrated into the feature extractor to capture non-local temporal lead dependencies.
   - Parameters: ~367K.
   - Validation Macro-AUC: **0.8973** | Micro-F1: **0.7792**.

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

### 1. Backend Setup

```bash
# Clone the repository
git clone <repo-url>
cd Capston-project

# Create and activate virtual environment
python -m venv .venv
# On Windows:
.venv\Scripts\activate
# On Linux/macOS:
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Create environment configuration
cp .env.example .env

# Start FastAPI server
uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload
```
API Documentation will be accessible at: `http://127.0.0.1:8000/docs`

### 2. Frontend Dashboard Setup

```bash
# In a separate terminal, navigate to the frontend directory:
cd ai-ecg-dashboard

# Install dependencies
npm install

# Start Vite development server
npm run dev
```
Dashboard will be accessible at: `http://localhost:5173`

### 3. Running Tests

Run the full automated test suite (80 tests covering architectures, backend, explainability, security, and transmission):
```bash
pytest
```

### 4. Benchmarks & Verification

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

- [docs/data_card.md](file:///c:/Users/ganst/OneDrive/Desktop/Capston-project/docs/data_card.md): Dataset origin, fold assignments, signal processing parameters, and diagnostic label taxonomy.
- [docs/experiment_log.md](file:///c:/Users/ganst/OneDrive/Desktop/Capston-project/docs/experiment_log.md): Exhaustive engineering audit trail, calibration curves, hyperparameter audits, and Phase 2 timing methodologies.
- [docs/ECG_Capstone_Master_Implementation_Plan.docx](file:///c:/Users/ganst/OneDrive/Desktop/Capston-project/docs/ECG_Capstone_Master_Implementation_Plan.docx): Master capstone implementation blueprint.

---

## Security Disclosures & Operational Constraints

1. **Transport Security**: The prototype benchmarks use local HTTP loopback. In clinical production, transmission MUST occur over **TLS 1.3** to provide channel binding and protect transport headers.
2. **Key Management**: Symmetric key distribution is simulated using a pre-shared 256-bit key. Production clinical systems require asymmetric Public Key Infrastructure (PKI / X.509) or HSM-backed key exchange.
3. **Replay Cache Scope**: The anti-replay sliding window operates in-memory within a single process. Multi-instance load-balanced deployments require centralized state stores (e.g., Redis) or database sequence numbers.
4. **Data Isolation**: Held-out Fold 10 remains strictly reserved for final blinded evaluation and is never accessed during training, validation, or benchmarking.

