# ECG Intelligence — Project Architecture & Feature Guide

> **Purpose**: Codebase-accurate technical reference for **ECG Intelligence** (Phases 1–7A), designed for live faculty demonstration and architectural walkthroughs.

---

## 1. System Overview

ECG Intelligence is a full-stack web application that combines a **1D Convolutional Neural Network (1D-CNN)** for 12-lead ECG classification and **Grad-CAM1D** explainability with a **clinic-scoped clinical workflow**: doctor authentication, clinic/role management, patient management, multi-format ECG ingestion, persistent AI analysis, physician-authored medical report review & PDF finalization, and **AES-256-GCM envelope-encrypted doctor-to-doctor report sharing**.

### High-Level Stack Summary
- **Frontend (`ai-ecg-dashboard/`)**: React 19 + Vite 8 SPA (`src/App.jsx`, `src/services/api.js`) communicating via `fetch(..., { credentials: "include" })` and `X-CSRF-Token` headers.
- **Backend (`backend/`)**: FastAPI (`backend/app.py`) with 11 routers, service layer (`backend/services/`), security layer (`backend/security/`), and storage layer (`backend/storage/private_storage.py`).
- **Database**: SQLite (`data/ecg_sharing.db`, WAL mode, `PRAGMA foreign_keys = ON`) via SQLAlchemy 2.0 ORM (`backend/models/`) and Alembic migrations (`0001`–`0008`).
- **AI & Explainability (`ml/`, `backend/model_service.py`)**: PyTorch `Baseline1DCNN` trained on PTB-XL (`checkpoints/baseline_1dcnn_best.pt`), lead-wise z-score normalization (`ml/data_pipeline/norm_stats.json`), post-hoc temperature calibration (`T = 1.113`), and `GradCAM1D` (`ml/explainability/gradcam.py`).
- **Private Storage (`data/private_storage/`)**: `LocalPrivateStorage` (or `S3PrivateStorage` when configured) storing `.npy` normalized waveforms, original uploaded files, Grad-CAM `.npy` heatmaps, finalized PDFs, and encrypted shared PDF snapshots.

---

## 2. Complete Feature Inventory

| Feature | Frontend Location | Backend Location | API Endpoint(s) | Database Tables | Status |
|---|---|---|---|---|---|
| **Doctor Registration & Login** | `LoginPage.jsx`, `RegisterPage.jsx` | `routers/auth.py`, `security/authentication.py` | `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, `GET /auth/csrf` | `doctors`, `sessions`, `audit_events` | Implemented |
| **Clinic & Role Management** | `ClinicsView.jsx` | `routers/clinics.py`, `services/clinic_service.py` | `POST /clinics`, `GET /clinics`, `GET /clinics/{id}`, `PATCH /clinics/{id}`, `GET/POST/DELETE /clinics/{id}/members` | `clinics`, `clinic_memberships`, `audit_events` | Implemented |
| **Patient Management** | `PatientsView.jsx`, `PatientProfileView.jsx` | `routers/patients.py`, `services/patient_service.py` | `POST /clinics/{id}/patients`, `GET /clinics/{id}/patients`, `GET/PATCH /patients/{id}`, `POST /patients/{id}/archive` | `patients`, `audit_events` | Implemented |
| **ECG Upload & Ingestion** | `PatientProfileView.jsx` | `routers/studies.py`, `services/study_service.py`, `services/ecg_ingestion.py` | `POST /patients/{id}/studies/upload`, `GET /patients/{id}/studies`, `GET /studies/{id}`, `GET /studies/{id}/download` | `ecg_studies`, `audit_events` | Implemented |
| **Persistent AI Analysis** | `PatientProfileView.jsx`, `RealECGChart.jsx` | `routers/analyses.py`, `services/analysis_service.py`, `model_service.py` | `POST /studies/{id}/analyses`, `GET /studies/{id}/analyses`, `GET /patients/{id}/analyses`, `GET /analyses/{id}`, `GET /studies/{id}/waveform` | `predictions`, `explanations`, `audit_events` | Implemented |
| **Grad-CAM1D Explainability** | `PatientProfileView.jsx`, `RealECGChart.jsx` | `routers/analyses.py`, `services/analysis_service.py`, `ml/explainability/gradcam.py` | `GET /analyses/{id}/explanation` | `explanations` | Implemented |
| **Medical Report Lifecycle & PDF** | `MedicalReportReviewView.jsx`, `PatientProfileView.jsx` | `routers/medical_reports.py`, `services/report_service.py`, `services/pdf_report_service.py` | `POST /analyses/{id}/reports`, `GET /reports/{id}`, `PATCH /reports/{id}`, `POST /reports/{id}/finalize`, `GET /reports/{id}/pdf` | `medical_reports`, `audit_events` | Implemented |
| **Doctor-to-Doctor Encrypted Sharing** | `MedicalReportReviewView.jsx`, `SharedReportsView.jsx` | `routers/report_shares.py`, `services/share_service.py`, `security/keyring.py` | `POST /reports/{id}/shares`, `GET /reports/{id}/shares`, `GET /shares/inbox`, `GET /shares/sent`, `POST /shares/{id}/open`, `POST /shares/{id}/acknowledge`, `POST /shares/{id}/revoke`, `GET /shares/{id}/pdf` | `report_shares`, `audit_events` | Implemented |
| **Audit Trail** | `SecureReportsView.jsx` (`/security-audit`) | `routers/sharing.py`, `database.py`, service `_audit()` helpers | `GET /sharing/audit` (plus DB `audit_events` table) | `audit_events` | Implemented |
| **Demo Environment & Seeder** | `App.jsx` (`/studies` → `/patients`), `OverviewView.jsx` | `scripts/seed_demo.py`, `demo_samples/` | CLI script (`scripts/seed_demo.py`) | All core tables | Implemented |
| **Legacy Research Prototype** | `ECGAnalysisView.jsx`, `ReportsView.jsx`, `SecureReportsView.jsx` | `routers/research.py`, `routers/reports.py`, `routers/sharing.py` | `POST /predict`, `POST /explain`, `POST /reports/encrypt`, `POST /reports/decrypt`, `POST /sharing/send` | `encrypted_reports`, `audit_events` | Legacy / Preserved |
| **Password Reset / Email Verification** | — | `routers/auth.py` (`email_verified: False` stub) | — | — | Not Implemented |

---

## 3. Feature-by-Feature Deep Dive

### A. Doctor Authentication
- **Problem Solved**: Ensures only registered doctors can access clinical data and ties every action to an accountable actor.
- **Simple Explanation**: When a doctor logs in, the server verifies their password, creates a random session ID, stores a hashed copy in the database, and sets two browser cookies: an `HttpOnly` session cookie (inaccessible to JavaScript) and a CSRF cookie.
- **Technical Flow**:
  1. **UI**: `LoginPage.jsx` / `RegisterPage.jsx` submits to `api.loginDoctor()` / `api.registerDoctor()`.
  2. **Router & Security**: `backend/routers/auth.py` validates password strength (`validate_password_strength`, ≥ 8 chars with letter + digit) and enforces sliding-window rate limiting (`InMemoryRateLimiter`, default 10 attempts / 60s).
  3. **Password Hashing**: `backend/security/authentication.py` uses **Argon2id** (`argon2.PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2, hash_len=32, salt_len=16)`), with transparent upgrade from legacy `pbkdf2_sha256$` (`600,000` iterations) on login.
  4. **Sessions & Cookies**: `create_session_token()` generates 32 random URL-safe bytes; only the **SHA-256 hex digest** (`hash_token()`) is stored in `sessions`. `set_auth_cookies()` sets `ecg_session` (`HttpOnly=True`, `SameSite=lax`) and `ecg_csrf` (`HttpOnly=False`, HMAC-SHA256 signed and bound to `session_token_hash[:16]`).
  5. **CSRF & Origin Validation**: `verify_csrf()` checks `Origin`/`Referer` against `CORS_ORIGINS` and performs constant-time `hmac.compare_digest` between `ecg_csrf` cookie and `X-CSRF-Token` header on all state-changing requests.
  6. **Logout & Inactive Doctors**: `POST /auth/logout` sets `sessions.revoked = 1` and clears cookies. `get_current_doctor()` (`backend/security/authorization.py`) checks `doctors.status == "active"` on every authenticated request, blocking deactivated accounts with `HTTP 403`.

### B. Clinic Management
- **Problem Solved**: Isolates patient records, ECG studies, and reports per clinic so doctors in Clinic B cannot browse Clinic A's patients.
- **Flow**: `ClinicsView.jsx` → `backend/routers/clinics.py` → `backend/services/clinic_service.py` → `clinics` & `clinic_memberships` tables.
- **Roles & Permissions**:
  - `OWNER`: Full clinic control, can add/remove `ADMIN` and `DOCTOR` members, cannot be removed.
  - `ADMIN`: Can manage `DOCTOR` members and clinic metadata, cannot remove `OWNER` or other `ADMIN`s.
  - `DOCTOR`: Clinical access to clinic patients, studies, AI analyses, and medical reports.

### C. Patient Management
- **Problem Solved**: Organizes ECG studies under clinic-scoped, uniquely coded patient profiles with safe archival instead of destructive deletion.
- **Flow**: `PatientsView.jsx` & `PatientProfileView.jsx` → `backend/routers/patients.py` → `backend/services/patient_service.py` → `patients` table (`uq_clinic_patient_code(clinic_id, patient_code)`).
- **Capabilities**: Search (`q` filter on `full_name` / `patient_code`), pagination (`page`, `page_size`), demographic updates (`PATCH /patients/{id}`), and soft-archival (`POST /patients/{id}/archive` sets `is_archived=True`, `archived_at_utc`, blocking new edits or uploads).

### D. ECG Upload and Ingestion
- **Problem Solved**: Clinical ECG files arrive in heterogeneous formats, lead orders, sampling rates, and units, whereas the 1D-CNN requires a strict canonical tensor.
- **Supported Formats** (`backend/services/ecg_ingestion.py`):
  1. **WFDB (`.hea` + `.dat` pair or `.zip`)**: Parses headers/signals via `wfdb`; enforces zip-slip path checks and `.hea`/`.dat`-only extensions.
  2. **DICOM (`.dcm`)**: Parses 12-lead ECG waveforms via `pydicom`, validating sample count, lead labels, and units.
  3. **CSV (`.csv`)**: Requires explicit `# sampling_rate_hz: <Hz>` and `# units: <mV|uV|V>` headers plus 12 named lead columns.
  4. **JSON (`.json`)**: Requires explicit `waveform`/`signal`, `sampling_rate_hz`, `units`, and `leads` metadata.
  5. **PDF (`.pdf`)**: Stored as a **reference document only** (`ai_analyzable=False`, `validation_status="document_only"`).
- **Canonical Output Format**:
  - **12 leads** in strict order: `I, II, III, aVR, aVL, aVF, V1, V2, V3, V4, V5, V6`
  - **Sampling rate**: `100 Hz` (resampled via `scipy.signal.resample` if different)
  - **Duration & Samples**: `10.0 seconds` (`1000 samples`)
  - **Units**: Millivolts (`mV`, scaled from `V` or `uV` when needed)
  - **Shape & Dtype**: `(12, 1000)` `float32`, stored via `np.save(..., allow_pickle=False)` in `data/private_storage/`.

### E. AI-Based ECG Analysis
- **How it Works**:
  1. Clicking **Analyze** on `PatientProfileView.jsx` calls `POST /studies/{study_id}/analyses`.
  2. `analysis_service.run_study_analysis()` acquires a per-study lock and creates a `Prediction` row (`status="PENDING"` → `"PROCESSING"`), protected across concurrent requests by DB partial unique index `uq_predictions_active_study`.
  3. The normalized `(12, 1000)` `float32` waveform is loaded from private storage (`np.load(..., allow_pickle=False)`), validated for finiteness, and passed to `model_service.validate_and_preprocess_signal()`.
  4. **Preprocessing**: Applies lead-wise z-score normalization using training Fold 1–8 statistics (`ml/data_pipeline/norm_stats.json`): `(x - mean) / (std + 1e-6)`.
  5. **1D-CNN Architecture (`ml/models/baseline_1dcnn.py`)**: Four `Conv1DBlock` stages (`Conv1d -> BatchNorm1d -> ReLU -> MaxPool1d`) expanding channels `12 -> 32 -> 64 -> 128 -> 256` and downsampling length `1000 -> 500 -> 250 -> 125 -> 125`, followed by `AdaptiveAvgPool1d(1)` and a two-layer MLP classifier (`256 -> 128 -> 5` logits, ~187k parameters).
  6. **Five Multi-Label Classes**: `NORM` (Normal ECG), `MI` (Myocardial Infarction), `STTC` (ST/T Change), `CD` (Conduction Disturbance), `HYP` (Hypertrophy).
  7. **Sigmoid + Calibration**: Because a patient can have **multiple concurrent cardiac conditions**, the model applies **independent sigmoid** functions (`σ(logit / T)`) rather than softmax; therefore probabilities **do not sum to 100%**. Post-hoc **temperature calibration (`T = 1.113`)** softens overconfident logits. Binary flags are thresholded at `DECISION_THRESHOLD = 0.5`.
  8. **Persistence**: Saves `Prediction` (`status="COMPLETED"`) and `Explanation` (`GradCAM1D` `.npy` heatmap), or `status="FAILED"` with error metadata if inference fails.

### F. Grad-CAM Explainability
- **What & Why**: `GradCAM1D` (`ml/explainability/gradcam.py`) computes the gradient of the top predicted class logit $y^c$ with respect to the final convolutional stage (`model.stage4`) feature maps $A \in \mathbb{R}^{256 \times 125}$, global-average-pools gradients to weights $\alpha_k^c$, computes $\text{ReLU}(\sum_k \alpha_k^c A_k)$, linearly interpolates back to `1000` samples, and min-max normalizes to `[0, 1]`.
- **Storage & Display**: Saved as a `(1000,)` `float32` `.npy` array in private storage (`explanations.saliency_storage_key`) and overlaid onto the 12-lead ECG chart in `RealECGChart.jsx`.
- **Limitations**: Indicates **where in time** the CNN was most sensitive for that class; it is **not** causal proof or clinical diagnostic validation.

### G. Medical Report Generation
- **Lifecycle** (`MedicalReportReviewView.jsx` → `report_service.py` → `medical_reports`):
  1. **Create Draft (`DRAFT`)**: `POST /analyses/{analysis_id}/reports` links a `COMPLETED` AI analysis (enforced 1-to-1 by `uq_medical_reports_prediction`).
  2. **Doctor Authoring & Review (`REVIEWED`)**: Physician enters `clinical_interpretation`, `recommendations`, and `doctor_notes`, checks the explicit **physician attestation** box, and clicks **Mark Reviewed** (`PATCH /reports/{id}`).
  3. **Finalization & PDF (`FINALIZED`)**: Clicking **Finalize & Generate PDF** (`POST /reports/{id}/finalize`) renders a structured ReportLab PDF (`pdf_report_service.py`) that visually separates **Section B (AI Decision-Support Summary)** from **Section C (Physician Clinical Interpretation)**, stores it in private storage, records its **SHA-256 checksum**, and locks the report permanently.
  4. **Concurrency**: Optimistic locking (`MedicalReport.version` / `version_id_col`) rejects stale updates with `HTTP 409 Conflict`.

### H. Secure Doctor-to-Doctor Report Sharing
- **Why Only Finalized Reports**: `share_service.create_report_share()` rejects `DRAFT`/`REVIEWED` reports with `HTTP 409` so unreviewed or mutable records are never shared.
- **Envelope Encryption (`share_service.py` + `backend/security/keyring.py`)**:
  1. Generates a fresh **256-bit Data Encryption Key (DEK)** per share (`generate_dek()`).
  2. Wraps the DEK with the active **Key Encryption Key (KEK)** (`ACTIVE_KEK_VERSION` from `AES_KEYRING_JSON` / `AES_KEY_B64`) using AES-256-GCM bound to `{share_id, kek_version}`.
  3. Builds an immutable, PII-minimized JSON snapshot (`patient_code` + `sex` only, omitting full name/DOB) and encrypts it with the DEK, a fresh 12-byte nonce, and canonical sorted-JSON **AAD** (`share_id`, `medical_report_id`, `sender_doctor_id`, `recipient_doctor_id`, `report_version_snapshot`, `artifact="snapshot_json"`).
  4. If `include_pdf=True`, verifies the finalized PDF's SHA-256 checksum, encrypts the PDF bytes with the same DEK, a **separate** fresh 12-byte nonce, and `artifact="snapshot_pdf"` AAD, and stores the ciphertext in private storage.
- **Lifecycle & Controls**:
  - **Idempotency**: Mandatory `idempotency_key` (≥ 8 chars) + canonical SHA-256 `request_hash` (`uq_report_shares_sender_idempotency`). Retries with identical payload return the original share; mismatched payloads return `HTTP 409`.
  - **Recipient Access**: `POST /shares/{id}/open` & `GET /shares/{id}/pdf` verify the caller is the active recipient doctor, check expiration (`HTTP 410`) and revocation (`HTTP 403`), unwrap the DEK, verify GCM tags + PDF SHA-256 checksum, and return the read-only snapshot/PDF.
  - **Acknowledgment & Revocation**: Recipient clicks **Acknowledge** (`POST /shares/{id}/acknowledge`); sender can click **Revoke Access** (`POST /shares/{id}/revoke` with optimistic `expected_version`), immediately denying future opens/downloads (`HTTP 403`).

### I. Audit Logging
- Services append immutable records to `audit_events` (`backend/models/audit.py`) for auth (`REGISTER`, `LOGIN`, `LOGOUT`), clinic/patient actions, study uploads, AI runs (`ANALYSIS_STARTED`, `ANALYSIS_COMPLETED`, `ANALYSIS_FAILED`), report lifecycle (`REPORT_CREATED`, `REPORT_REVIEWED`, `REPORT_FINALIZED`), and sharing (`SHARE_CREATED`, `SHARE_OPENED`, `SHARE_PDF_DOWNLOADED`, `SHARE_ACKNOWLEDGED`, `SHARE_REVOKED`, `SHARE_ACCESS_DENIED`).
- `detail` strings record entity IDs (e.g., `patient.id`, `share_id`) rather than patient names, DOBs, waveforms, or decrypted clinical text.

---

## 4. Internal Architecture Diagrams

### 1. Overall System Architecture
```mermaid
flowchart LR
    B["React + Vite SPA\n(localhost:5173)"] -->|"HTTP + Cookies + X-CSRF-Token"| API["FastAPI Backend\n(127.0.0.1:8000)"]
    API --> AUTH["Security Layer\n(Argon2id, Sessions, CSRF, Keyring)"]
    API --> SVC["Service Layer\n(Clinics, Patients, Studies, AI, Reports, Shares)"]
    SVC --> DB[("SQLite DB\ndata/ecg_sharing.db")]
    SVC --> ST[("Local Private Storage\ndata/private_storage/")]
    SVC --> ML["PyTorch ModelService\nBaseline1DCNN + GradCAM1D"]
```

### 2. ECG Upload & Ingestion Flow
```mermaid
sequenceDiagram
    participant Doc as Doctor Browser
    participant API as studies.py
    participant Ing as ecg_ingestion.py
    participant Store as LocalPrivateStorage
    participant DB as SQLite (ecg_studies)

    Doc->>API: POST /patients/{id}/studies/upload (WFDB/DICOM/CSV/JSON/PDF)
    API->>Ing: Detect format, validate headers/units, reorder 12 leads, resample 100Hz (1000 samples)
    Ing-->>API: Normalized (12, 1000) float32 waveform
    API->>Store: put_bytes(raw_key) & put_bytes(normalized.npy)
    API->>DB: Insert ECGStudy + AuditEvent
    API-->>Doc: 201 ECGStudyResponse (ai_analyzable, validation_status)
```

### 3. AI Inference & Grad-CAM Flow
```mermaid
flowchart TD
    A["POST /studies/{id}/analyses"] --> B["Reserve Prediction\n(PENDING -> PROCESSING)"]
    B --> C["Load (12, 1000) float32 .npy\nfrom Private Storage"]
    C --> D["Z-Score Normalize\n(ml/data_pipeline/norm_stats.json)"]
    D --> E["Baseline1DCNN Forward\n-> 5 Raw Logits"]
    E --> F["Temperature Scaling (T=1.113)\n+ Sigmoid -> 5 Probabilities"]
    E --> G["GradCAM1D Backward on stage4\n-> (1000,) Heatmap [0,1]"]
    F --> H["Persist Prediction (COMPLETED)"]
    G --> I["Store Saliency .npy + Explanation Row"]
```

### 4. Medical Report Lifecycle
```mermaid
stateDiagram-v2
    [*] --> DRAFT: Create from COMPLETED Analysis
    DRAFT --> DRAFT: Save Draft (clinical_interpretation, recommendations)
    DRAFT --> REVIEWED: Mark Reviewed (requires interpretation + attestation)
    REVIEWED --> REVIEWED: Save Changes (optimistic version check)
    REVIEWED --> FINALIZED: Finalize & Generate PDF (ReportLab + SHA-256)
    FINALIZED --> [*]: Immutable (unlocks Doctor-to-Doctor Sharing)
```

### 5. Secure Report Sharing & Envelope Encryption Flow
```mermaid
flowchart LR
    R["FINALIZED Report + PDF"] --> DEK["Generate Fresh 256-bit DEK"]
    DEK -->|"Wrap with Active KEK\n(AES-256-GCM)"| WDEK["wrapped_dek_b64\n(stored in report_shares)"]
    DEK -->|"Encrypt JSON Snapshot\n+ Nonce1 + Canonical AAD"| JCT["ciphertext_b64\n(stored in report_shares)"]
    DEK -->|"Encrypt Verified PDF\n+ Nonce2 + PDF AAD"| PCT["Encrypted PDF Blob\n(stored in Private Storage)"]
```

### 6. Authentication & Authorization Flow
```mermaid
sequenceDiagram
    participant U as Doctor Browser
    participant Auth as auth.py
    participant Guard as authorization.py
    participant DB as SQLite (doctors, sessions)

    U->>Auth: POST /auth/login (email, password)
    Auth->>DB: Verify Argon2id hash, create SHA-256(token) session
    Auth-->>U: Set-Cookie: ecg_session (HttpOnly) + ecg_csrf (HMAC-signed)
    U->>Guard: State-changing API request (Cookie + X-CSRF-Token)
    Guard->>Guard: Validate Origin/Referer + HMAC CSRF + Session TTL + doctor.status == 'active'
    Guard->>DB: Check ClinicMembership / Patient / Share authorization
    Guard-->>U: Authorized Response or 401/403
```
