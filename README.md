# An Explainable Deep Learning Framework for ECG-Based Cardiovascular Disease Detection with Secure Encrypted Medical Data Transmission

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![PyTorch](https://img.shields.io/badge/PyTorch-2.0%2B-ee4c2c.svg)](https://pytorch.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-009688.svg)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-19-61dafb.svg)](https://react.dev/)

**GitHub Repository:** https://github.com/shivam12sin/capston-project

> **Academic & Research Prototype:** This project is developed strictly as a final-year B.Tech CSE capstone research and educational prototype. It is **not** clinical-grade software, **not** medically validated, and **not** intended for clinical diagnosis or patient care decisions.

---

## Table of Contents

- [Project Overview](#project-overview)
- [Key Features](#key-features)
- [Application Workflow](#application-workflow)
- [System Architecture](#system-architecture)
- [Technology Stack](#technology-stack)
- [Dataset Description](#dataset-description)
- [Model Architecture and Classification](#model-architecture-and-classification)
- [Explainability Using Grad-CAM](#explainability-using-grad-cam)
- [Secure Report Transmission](#secure-report-transmission)
- [API Documentation](#api-documentation)
- [Project Directory Structure](#project-directory-structure)
- [Installation and Setup](#installation-and-setup)
- [Environment Variables](#environment-variables)
- [Running the Application](#running-the-application)
- [Example Workflow](#example-workflow)
- [Research Results and Evaluation](#research-results-and-evaluation)
- [Limitations and Future Improvements](#limitations-and-future-improvements)
- [Disclaimer](#disclaimer)
- [Contributors & Academic Project Information](#contributors--academic-project-information)

---

## Project Overview

Deep learning models for 12-lead electrocardiogram (ECG) classification often operate as black boxes and transmit sensitive diagnostic outputs without end-to-end cryptographic integrity checks. This project implements **ECG Intelligence**, an academic research prototype that combines:

1. **Multi-label 12-lead ECG classification** across five PTB-XL diagnostic superclasses (`NORM`, `MI`, `STTC`, `CD`, `HYP`) with temperature-scaled probability calibration.
2. **Temporal explainability** using 1D Gradient-weighted Class Activation Mapping (Grad-CAM) aligned to the 10-second ECG waveform.
3. **Authenticated report transmission** using AES-256-GCM encryption, canonical Authenticated Additional Data (AAD), semantic cross-validation, and sliding-window replay protection.

---

## Key Features

- **5-Class Multi-Label ECG Classification:** Predicts probabilities and binary labels (`threshold = 0.5`) for `NORM`, `MI`, `STTC`, `CD`, and `HYP`.
- **Calibrated vs. Raw Probability Inspection:** Supports temperature scaling ($T = 1.113$ in backend config; optimal $T = 1.1126$ from Fold 9 calibration) with an interactive UI toggle.
- **12-Lead Waveform Viewer & JSON Upload:** Visualizes all 12 standard leads (`I, II, III, aVR, aVL, aVF, V1–V6`) from PTB-XL demo records or user-uploaded JSON signals of shape `(12, 1000)` or `(1000, 12)`.
- **Class-Specific 1D Grad-CAM:** Computes a 1,000-point normalized temporal activation heatmap in `[0.0, 1.0]`, peak activation timestamp, and per-lead activation energy ranking.
- **Structured Reports & Doctor Notes:** Generates summary or full explainable reports (`ExplainableECGReport` schema `v2.0.0`), supports JSON export and print summaries, and keeps manual doctor review notes separate from the encrypted report schema.
- **AES-256-GCM Secure Sharing & Attack Demos:** Provides a 5-step encryption, transmission, receiver verification, and decryption workflow alongside interactive ciphertext bit-flip, replay attack, invalid envelope, and plaintext baseline demonstrations.

---

## Application Workflow

The frontend (`ai-ecg-dashboard/`) implements a doctor-facing decision-support workflow across five views (**Overview**, **ECG Analysis**, **Reports**, **Secure Sharing**, and **System & Research**):

1. **Open the Dashboard:** Launch the web UI (`Overview` view) and verify backend connectivity via `GET /health` and `GET /metadata`.
2. **Select or Upload an ECG Record:** Choose a pre-extracted PTB-XL validation record from `/records/demo` or upload a validated JSON ECG file (`(12, 1000)` or `(1000, 12)` finite numeric values).
3. **Run ECG Prediction:** Submit the signal or `record_id` to `POST /predict` to compute raw and calibrated probabilities.
4. **Inspect Waveform & Predictions:** Review the 12-lead ECG chart and five-class diagnostic probabilities, toggling between calibrated and raw outputs.
5. **Generate a Grad-CAM Explanation:** Select a target superclass and call `POST /explain` to overlay the 1,000-point temporal activation heatmap onto the 12-lead waveform and inspect top-activating leads.
6. **Review Report & Add Doctor Notes:** Open the `Reports` view, choose **Summary** or **Full Explainable** scope, and optionally enter manual **Doctor's Review Notes** (stored outside the strict encrypted schema).
7. **Export or Print:** Download the structured report summary as JSON or trigger the browser print summary view.
8. **Encrypt and Transmit:** In `Secure Sharing`, construct the `ExplainableECGReport v2.0.0` payload and AAD, encrypt via `POST /reports/encrypt`, and transmit the envelope to `POST /reports/ingest`.
9. **Ingest and Decrypt:** Inspect the receiver verification receipt (cryptographic authentication, semantic consistency, and freshness checks) and decrypt the verified envelope via `POST /reports/decrypt`.

---

## System Architecture

```text
┌───────────────────────────────────────────────────────────────────────────┐
│                Frontend: ECG Intelligence (React 19 + Vite)               │
│  Overview │ ECG Analysis │ Reports │ Secure Sharing │ System & Research   │
└─────────────────────────────────────┬─────────────────────────────────────┘
                                      │ HTTP / JSON (REST)
                                      ▼
┌───────────────────────────────────────────────────────────────────────────┐
│                     Backend API Service (FastAPI)                         │
│  /health, /metadata, /records/demo, /predict, /explain, /reports/*        │
├─────────────────────────────────────┬─────────────────────────────────────┤
│         ML & Explainability         │         Security & Validation       │
│  - ModelService (Baseline 1D CNN)   │  - AES-256-GCM (cryptography AESGCM)│
│  - Train-fold z-score normalization │  - Canonical JSON AAD binding       │
│  - Temperature scaling (T = 1.113)  │  - ReplayProtectionCache (300s TTL) │
│  - GradCAM1D (1,000-pt heatmap)     │  - ExplainableECGReport v2.0.0      │
└─────────────────────────────────────┴─────────────────────────────────────┘
```

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 19 (`^19.2.8`), Vite (`^8.3.0`), `lucide-react` (`^1.55.0`), ESLint (`^10.10.0`) |
| **Backend API** | Python 3.10+ (tested on 3.12), FastAPI (`>=0.110`), Uvicorn (`>=0.29`), Pydantic v2, `python-dotenv` |
| **Machine Learning** | PyTorch (`2.0+`, CUDA optional), NumPy (`>=2.0`), Pandas (`>=2.0`), SciPy (`>=1.10`), scikit-learn (`>=1.4`), `wfdb` (`>=4.1`) |
| **Cryptography** | `cryptography` (`>=42.0`, `AESGCM`) |
| **Testing** | `pytest` (`>=8.0`), `pytest-cov` (`>=5.0`), `httpx` (`>=0.27`) |

---

## Dataset Description

This project uses **PTB-XL v1.0.3** (PhysioNet, CC BY 4.0) at a **100 Hz** sampling rate (`records100/`):

- **Total Dataset:** 21,799 12-lead ECG records from 18,869 unique patients (verified in [docs/data_card.md](docs/data_card.md)).
- **Signal Format:** 10.0 seconds per recording across 12 standard leads (`I, II, III, aVR, aVL, aVF, V1, V2, V3, V4, V5, V6`), yielding tensor shape `(12, 1000)`.
- **Preprocessing:** Channel-wise z-score normalization using fixed mean and standard deviation statistics computed strictly from training folds 1–8 (`norm_stats.json`).
- **Diagnostic Superclasses:** Five canonical multi-label targets: `NORM` (Normal ECG), `MI` (Myocardial Infarction), `STTC` (ST/T Change), `CD` (Conduction Disturbance), and `HYP` (Hypertrophy). Multi-label co-occurrence is preserved (including 411 records with all-zero diagnostic superclass vectors).

| Split | PTB-XL Folds | Records | Unique Patients | Leakage |
| :--- | :---: | :---: | :---: | :---: |
| **Training** | 1–8 | 17,418 | 15,023 | 0 |
| **Validation** | 9 | 2,183 | 1,942 | 0 |
| **Test (Frozen)** | 10 | 2,198 | 1,904 | 0 (never accessed during tuning) |
| **Total** | **1–10** | **21,799** | **18,869** | **0** |

---

## Model Architecture and Classification

Three 1D deep learning architectures are implemented in `ml/models/` and benchmarked offline on Fold 9:

1. **Baseline 1D CNN (`Baseline1DCNN`)** — 4 convolutional stages (`Conv1d -> BatchNorm1d -> ReLU -> MaxPool1d`) followed by global average pooling and a linear classification head (`186,693` trainable parameters).
2. **ResNet-1D (`ResNet1D`)** — 1D residual network with skip connections (`413,093` trainable parameters).
3. **Attention-Augmented 1D CNN (`Attention1DCNN`)** — 1D CNN with multi-head self-attention (`121,413` trainable parameters).

> **Important Inference Note:** Although all three architectures are implemented in `ml/models/` and have checkpoints in `checkpoints/`, the live FastAPI inference service (`backend/model_service.py`) currently loads **only `Baseline1DCNN`** (`checkpoints/baseline_1dcnn_best.pt`) for `/predict` and `/explain`. Model switching via API is not currently implemented.

---

## Explainability Using Grad-CAM

Temporal explainability is implemented in `ml/explainability/gradcam.py` (`GradCAM1D`):

1. Forward and full-backward hooks are registered on the final convolutional stage of `Baseline1DCNN`.
2. For a selected target class $c \in \{\text{NORM}, \text{MI}, \text{STTC}, \text{CD}, \text{HYP}\}$, channel importance weights are computed via global average pooling of the gradients $\frac{\partial y^c}{\partial A_{k,t}}$.
3. The weighted activation map passes through `ReLU`, is linearly interpolated to `1,000` time steps (10.0 s at 100 Hz), and is min-max normalized to `[0.0, 1.0]`.
4. The service also computes `peak_activation_time_s` and ranks leads by activation-weighted signal energy (`top_lead_summary`).

Grad-CAM outputs indicate regions of high model feature sensitivity and do not constitute clinical proof or diagnostic validation.

---

## Secure Report Transmission

The cryptographic pipeline in `ml/security/` protects structured `ExplainableECGReport` payloads (`schema_version: "2.0.0"`):

- **Symmetric Encryption:** `AES-256-GCM` (`cryptography.hazmat.primitives.ciphers.aead.AESGCM`) using a 256-bit (32-byte) key loaded from `AES_KEY_B64`.
- **Nonce & Tag:** Each encryption generates a fresh 96-bit (12-byte) nonce via `os.urandom(12)` and appends a 128-bit (16-byte) authentication tag.
- **Authenticated Additional Data (AAD):** Canonical sorted JSON binding `schema_version`, `report_id`, `record_id`, `target_class`, and `timestamp_utc`. Any ciphertext, nonce, or AAD modification causes `InvalidTag` authentication failure.
- **Semantic Cross-Validation:** On `/reports/ingest`, `validate_semantic_consistency()` verifies that AAD metadata fields match the decrypted JSON payload fields.
- **Replay & Freshness Protection:** `ReplayProtectionCache` tracks seen `report_id` values in a thread-safe in-memory cache (`max_entries = 10,000`), enforcing a 300-second message validity window (`max_age_seconds = 300.0`) and a 30-second future clock skew limit (`max_clock_skew_seconds = 30.0`).

### Prototype vs. Production Security Boundary

- **Transport Security:** Local benchmarks and dev runs use HTTP loopback. Production deployments must enforce **TLS 1.3** (HTTPS).
- **Key Management:** The prototype uses a single pre-shared Base64 key in `.env`. Production systems require PKI / X.509 certificates, key rotation, or HSM/KMS-backed key management.
- **Replay Cache Scope:** The current replay cache is single-process in-memory; multi-instance deployments require a shared store such as Redis or database-backed sequence tracking.

---

## API Documentation

All endpoints are defined in `backend/app.py` (interactive OpenAPI docs available at `/docs` when running):

| Method | Route | Request Purpose | Response Purpose |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | Check backend readiness | Returns `status`, `model_loaded`, `model_name`, `device`, and checkpoint filename |
| `GET` | `/metadata` | Fetch model & signal config | Returns `target_labels`, `lead_names`, `sampling_rate_hz`, `signal_length_samples`, `temperature`, `decision_threshold`, and disclaimer |
| `GET` | `/records/demo` | Retrieve sample validation ECGs | Returns pre-extracted PTB-XL Fold 9 demo records (`waveform`, `ground_truth`, metadata) |
| `POST` | `/predict` | Submit `(12,1000)`/`(1000,12)` signal or `record_id` | Returns `raw_probabilities`, `calibrated_probabilities`, binary `predictions`, and `latency_ms` |
| `POST` | `/explain` | Submit signal/`record_id` and `target_class` | Returns 1,000-point `heatmap`, `peak_activation_time_s`, and `top_lead_summary` |
| `POST` | `/reports/encrypt` | Submit `report` JSON and optional `aad` | Encrypts with server-side `AES_KEY_B64` and returns `nonce_b64`, `ciphertext_b64`, `aad_b64`, `schema_version` |
| `POST` | `/reports/decrypt` | Submit `nonce_b64`, `ciphertext_b64`, `aad_b64` | Authenticates and decrypts the envelope, returning the verified `report` JSON |
| `POST` | `/reports/ingest` | Submit encrypted envelope (`IngestEnvelopeRequest`) | Validates Base64/lengths, AEAD tag, replay/freshness, semantic consistency, and schema; returns `IngestReceiptResponse` |
| `POST` | `/reports/ingest-plaintext` | Submit unencrypted `ExplainableECGReport` | **Benchmarking baseline only** — validates schema & replay/freshness without AEAD auth |

---

## Project Directory Structure

```text
Capston-project/
├── ai-ecg-dashboard/               # React 19 + Vite frontend ("ECG Intelligence")
│   ├── src/
│   │   ├── components/             # OverviewView, ECGAnalysisView, ReportsView, SecureReportsView, SystemInfoView, RealECGChart, ui/
│   │   ├── constants/navigation.js # Sidebar navigation items
│   │   ├── services/api.js         # Fetch client for FastAPI endpoints
│   │   ├── App.jsx                 # App shell, state orchestration, backend health polling
│   │   ├── App.css                 # Healthcare SaaS theme styles
│   │   └── index.css               # Design tokens and base typography
│   └── package.json
├── backend/                        # FastAPI REST API
│   ├── app.py                      # Route definitions and middleware
│   ├── config.py                   # Environment-backed configuration
│   ├── model_service.py            # Model loading, preprocessing, inference, Grad-CAM
│   └── schemas.py                  # Pydantic request/response models
├── checkpoints/                    # Saved PyTorch checkpoints (baseline_1dcnn_best.pt, resnet_best.pt, attention_best.pt)
├── data/                           # PTB-XL raw data (if downloaded), processed caches, demo_records.json
├── docs/                           # data_card.md, experiment_log.md, capstone plan
├── ml/                             # Core ML & security modules
│   ├── data_pipeline/              # PTB-XL dataset loader and normalization stats
│   ├── evaluation/                 # Calibration, metrics, robustness evaluation
│   ├── explainability/             # GradCAM1D implementation
│   ├── models/                     # Baseline1DCNN, ResNet1D, Attention1DCNN
│   ├── security/                   # AES-256-GCM encryption, report_schema, replay_protection, benchmark_transmission
│   └── training/                   # Deterministic training scripts
├── reports/                        # JSON experiment & benchmark outputs
├── scripts/                        # verify_transmission_benchmarks.py
├── tests/                          # 10 pytest modules (80 automated tests)
├── .env.example                    # Environment template
├── pytest.ini                      # Pytest configuration
├── requirements.txt                # Python dependencies (PyTorch installed separately)
└── run.py                          # Single-command launcher for backend + frontend
```

---

## Installation and Setup

### Prerequisites
- **Python:** 3.10+ (3.12 recommended)
- **Node.js:** 18+ and `npm`
- **GPU (Optional):** NVIDIA CUDA-capable GPU (falls back to CPU automatically)

### 1. Clone and Set Up Python Environment

```bash
git clone https://github.com/shivam12sin/capston-project.git
cd capston-project

python -m venv .venv

# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate
```

### 2. Install PyTorch and Python Dependencies

`requirements.txt` intentionally excludes PyTorch so you can install the appropriate CUDA or CPU wheel first:

```bash
# Example for CUDA 12.6 (or use CPU wheel from https://pytorch.org/get-started/locally/):
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu126

# Install remaining backend, ML, cryptography, and test dependencies:
pip install -r requirements.txt
```

### 3. Configure Environment Variables

Copy `.env.example` to `.env` and generate a 256-bit (32-byte) Base64 AES key:

```bash
# Linux / macOS:
cp .env.example .env
# Windows PowerShell:
Copy-Item .env.example .env

# Generate AES_KEY_B64 value:
python -c "import os, base64; print(base64.b64encode(os.urandom(32)).decode())"
```

Paste the generated key into `.env` as `AES_KEY_B64=<generated-key>`.

### 4. Install Frontend Dependencies

```bash
npm --prefix ai-ecg-dashboard install
```

---

## Environment Variables

Defined in `.env.example` and `backend/config.py`:

| Variable | Required | Default | Description |
| :--- | :---: | :--- | :--- |
| `AES_KEY_B64` | Yes (for encryption) | `None` | Base64-encoded 32-byte (256-bit) key for AES-256-GCM |
| `API_HOST` | No | `127.0.0.1` | FastAPI bind host |
| `API_PORT` | No | `8000` | FastAPI bind port |
| `PTBXL_DATA_PATH` | No | `data/raw/ptb-xl` | Path to PTB-XL raw dataset (for training/data pipeline scripts) |
| `CHECKPOINT_PATH` | No | `checkpoints/baseline_1dcnn_best.pt` | Override path to Baseline 1D CNN checkpoint |
| `CALIBRATION_TEMPERATURE` | No | `1.113` | Temperature scaling factor used during `/predict` |
| `DECISION_THRESHOLD` | No | `0.5` | Binary classification probability threshold |

---

## Running the Application

### Option A: Single-Command Launcher (Recommended)

`run.py` starts both the FastAPI backend (`http://127.0.0.1:8000`) and Vite frontend (`http://localhost:5173`) from the repository root and stops both on `Ctrl+C`:

```bash
python run.py
```

### Option B: Manual Two-Terminal Startup

```bash
# Terminal 1 — FastAPI Backend
uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Vite Frontend
npm --prefix ai-ecg-dashboard run dev
```

- **Frontend URL:** `http://localhost:5173`
- **Backend API Base:** `http://127.0.0.1:8000`
- **Interactive API Docs (Swagger UI):** `http://127.0.0.1:8000/docs`

### Running Tests & Frontend Checks

```bash
# Backend, ML, Grad-CAM, and security test suite (80 tests collected):
pytest

# Frontend lint and production build:
npm --prefix ai-ecg-dashboard run lint
npm --prefix ai-ecg-dashboard run build
```

---

## Example Workflow

1. Open `http://localhost:5173` and confirm the sidebar status shows **Backend Connected**.
2. On **Overview** (or **ECG Analysis**), select sample record `PTB-XL-VAL-08`.
3. Click **Run AI Prediction** to inspect calibrated and raw probabilities across `NORM`, `MI`, `STTC`, `CD`, and `HYP`.
4. Select `MI` and click **Generate Grad-CAM** to view the 12-lead waveform overlay, peak activation time, and top-activating leads.
5. Open **Reports**, select **Full Explainable (Summary + Grad-CAM)**, optionally add a **Doctor's Review Note**, and export JSON or print.
6. Click **Proceed to Secure Sharing**, run **Encrypt & Transmit** (`POST /reports/encrypt` → `POST /reports/ingest`), then run **Decrypt & Inspect Verified Report** (`POST /reports/decrypt`) to verify the decrypted `ExplainableECGReport v2.0.0` payload.
7. Optionally run **Simulate Ciphertext Bit-Flip** or **Simulate Replay Attack** to observe receiver-side rejection.

---

## Research Results and Evaluation

All metrics below are verified directly from `reports/model_comparison.json`, `reports/robustness_benchmarks.json`, and `reports/transmission_benchmark_summary.json`.

### 1. Fold 9 Validation Classification & Calibration (`reports/model_comparison.json`)

| Model | Trainable Params | Val Macro-AUC | Val Macro-F1 | Val Micro-F1 | Optimal $T$ | Uncalibrated ECE | Calibrated ECE |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline 1D CNN** *(deployed)* | 186,693 | **0.9295** | 0.7244 | **0.7746** | 1.1126 | 0.0240 | 0.0207 |
| **Attention-1DCNN** | 121,413 | 0.9219 | **0.7252** | 0.7612 | 1.2150 | 0.0287 | **0.0188** |
| **ResNet-1D** | 413,093 | 0.9140 | 0.7012 | 0.7541 | 1.6563 | 0.0570 | 0.0361 |

### 2. Robustness Summary — Baseline 1D CNN (`reports/robustness_benchmarks.json`)

- **Clean Validation Macro-AUC:** `0.9295` (`Macro-F1: 0.7244`)
- **Gaussian Noise ($\sigma = 0.40\text{ mV}$):** Macro-AUC `0.9206` (`-0.0089` delta)
- **Baseline Wander ($A = 0.50\text{ mV}$):** Macro-AUC `0.9274` (`-0.0021` delta)

### 3. Secure Transmission Benchmarks (`reports/transmission_benchmark_summary.json`)

Evaluated across **2,000 transmission trials** (500 per configuration) over local HTTP loopback (`127.0.0.1:8000`, Windows 11 AMD64, 12 cores, Python 3.12):

| Report Type | Mode | App Payload Size | Pure Crypto Time | Mean Observed E2E Latency |
| :--- | :--- | :---: | :---: | :---: |
| **Summary Report** | Plaintext | 650 B | — | 3.051 ms |
| | **AES-256-GCM** | 1,218 B (+87.38%) | 0.062 ms | 3.278 ms |
| **Full Explainable** (1,000 floats) | Plaintext | 5,561 B | — | 3.934 ms |
| | **AES-256-GCM** | 7,762 B (+39.58%) | 0.097 ms | 4.256 ms |

- **Adversarial Integrity Evaluation:** Across **500 synthetic attack trials** (100 ciphertext bit-flips, 100 AAD bit-flips, 100 nonce truncations, 100 message replays, and 100 expired timestamps), the receiver achieved a **100.0% rejection rate** within the tested suite.

---

## Limitations and Future Improvements

- **Single-Center Dataset:** PTB-XL ECGs originate from a single clinical source in Germany; generalization to external devices, populations, or sampling environments is unverified.
- **Frozen Test Split:** Fold 10 (`2,198` records) remains held out and unaccessed; reported model metrics reflect Fold 9 validation only.
- **Single Deployed Model:** Only `Baseline1DCNN` is currently wired into `backend/model_service.py` for live inference.
- **Prototype Security Scope:** Requires TLS 1.3, PKI/HSM key management, user authentication/RBAC, and a distributed replay cache (e.g., Redis) before real-world deployment.
- **Future Work:** Multi-model inference selection in the backend, external dataset validation, DICOM/HL7 FHIR export compatibility, and persistent audit storage.

---

## Disclaimer

This software is an **academic research and educational prototype**. Model predictions, calibrated probabilities, and Grad-CAM heatmaps are experimental decision-support outputs and **must not** be used for clinical diagnosis, medical screening, or patient treatment decisions. Always consult a qualified healthcare professional for medical evaluation.

---

## Contributors & Academic Project Information

- **Project Type:** Final-Year B.Tech CSE Capstone Project
- **Repository:** https://github.com/shivam12sin/capston-project
- **Additional Documentation:** [docs/data_card.md](docs/data_card.md) | [docs/experiment_log.md](docs/experiment_log.md)
