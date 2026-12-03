# ECG Intelligence — Demo Preparation & Troubleshooting Guide

---

## 1. Pre-Demo Verification Checklist

Run through this checklist **15 minutes before** your faculty presentation:

- [ ] **Environment File (`.env`)**: Confirm `.env` exists in the repo root with `APP_ENV=development`, `COOKIE_SECURE=false`, `STORAGE_BACKEND=local`, and a valid 32-byte `AES_KEY_B64`.
- [ ] **Model Checkpoint**: Confirm `checkpoints/baseline_1dcnn_best.pt` and `ml/data_pipeline/norm_stats.json` exist.
- [ ] **ECG Demo Samples**: Confirm `demo_samples/sample_wfdb_12lead.zip` and `demo_samples/sample_12lead.csv` exist.
- [ ] **Database Migrations**: Run `.venv\Scripts\alembic.exe upgrade head` (expects `0008_share_sender_idempotency_index`).
- [ ] **Demo Data Seeded**: Run `.venv\Scripts\python.exe scripts\seed_demo.py` (safe & idempotent; verify `DEMO-PAT-001` & `DEMO-PAT-002` output).
- [ ] **Single-Command Startup**: Run `.venv\Scripts\python.exe run.py` and confirm both ports `8000` (FastAPI) and `5173` (Vite) are listening.
- [ ] **Browser URL**: Open **`http://localhost:5173`** (NOT `http://127.0.0.1:5173`).
- [ ] **Two-Account Check**: Confirm `alice.demo@ecg.local` and `bob.demo@ecg.local` can log in (`DemoPass123!` or your `DEMO_DOCTOR_PASSWORD`).
- [ ] **Offline / No-Internet**: Confirm demo works with Wi-Fi disabled (100% local).
- [ ] **PDF Viewer**: Confirm Chrome/Edge or system PDF reader opens downloaded `.pdf` files cleanly.

---

## 2. Optional Clean Reset Command (Before Class)

If you practiced earlier and want a fresh database before the teacher arrives:

```powershell
# Stop run.py (Ctrl+C) first!
Remove-Item -Force -ErrorAction SilentlyContinue data\ecg_sharing.db, data\ecg_sharing.db-shm, data\ecg_sharing.db-wal
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue data\private_storage\*
.venv\Scripts\alembic.exe upgrade head
.venv\Scripts\python.exe scripts\seed_demo.py
.venv\Scripts\python.exe run.py
```

---

## 3. Likely Failure Points & Safe Recovery

| Failure Symptom | Root Cause | Immediate Recovery |
|---|---|---|
| **Login succeeds, then next click logs out or returns `401`/`403`** | Opened `http://127.0.0.1:5173` instead of `http://localhost:5173` (`SameSite=lax` cookie mismatch with `localhost:8000`) | Switch browser tab to **`http://localhost:5173`**. |
| **`AES_KEY_B64` / `KeyConfigError` when sharing** | `.env` missing `AES_KEY_B64` or placeholder `REPLACE_WITH_GENERATED_KEY` | Generate key: `.venv\Scripts\python.exe -c "import os, base64; print(base64.b64encode(os.urandom(32)).decode())"`, paste into `.env`, restart `run.py`. |
| **`429 Too Many Requests` during login** | Exceeded 10 login attempts in 60 seconds (`InMemoryRateLimiter`) | Wait 60 seconds or restart `run.py` (resets in-memory window). |
| **`Share` button says `409 Conflict` when sharing `DEMO-PAT-001` again** | Doctor B already has an active (`sent`/`acknowledged`) share for that exact report | Revoke the existing share in **Sent Reports** first, or demonstrate sharing on `DEMO-PAT-002` after finalizing its new report. |
| **Live upload fails or takes too long during demo** | Wrong file selected or missing `# sampling_rate_hz` / `# units` headers | Use `demo_samples/sample_12lead.csv` or `sample_wfdb_12lead.zip`, OR fall back to pre-seeded `DEMO-PAT-001` (`Alex Mercer`). |
| **Port `8000` or `5173` already in use** | Leftover Python/Node process from an earlier run | Close old terminal or stop lingering `uvicorn`/`node` processes, then re-run `.venv\Scripts\python.exe run.py`. |

---

## 4. Timed Demonstration Scripts

### A. 5-Minute Quick Demonstration
1. **Login as Doctor A** (`alice.demo@ecg.local`) → click **Patients & Clinical Workflow**.
2. Open **`DEMO-PAT-001` (`Alex Mercer`)** → show pre-seeded WFDB study, **5-class Sigmoid probabilities**, and **Grad-CAM1D** heatmap.
3. Open its **`FINALIZED` report** → briefly show separated AI vs Physician sections and existing share to Doctor B.
4. **Logout** → **Login as Doctor B** (`bob.demo@ecg.local`) → **Shared With Me** → **Open Report** → **Download PDF** → **Acknowledge**.

### B. 10-Minute Recommended Demonstration
1. **Login as Doctor A** → show **Clinics** (`/clinics`) and **Patients** (`/patients`).
2. Open **`DEMO-PAT-002` (`Maya Lin`)** → upload `demo_samples/sample_12lead.csv` → show canonical `(12, 1000)` 100 Hz validation.
3. Click **Analyze** → explain 1D-CNN, 5 multi-label Sigmoid probabilities (`T=1.113`), and **Grad-CAM1D** temporal sensitivity.
4. Click **Create Medical Report** → enter interpretation & recommendations → **Mark Reviewed** (with attestation) → **Finalize & Generate PDF** → **Download Official PDF**.
5. Share with `bob.demo@ecg.local` → **Logout**.
6. **Login as Doctor B** → **Shared With Me** → **Open Report** → **Download Shared PDF** → **Acknowledge**.
7. Log back in as Doctor A → **Sent Reports** → **Revoke Access**.

### C. 15-Minute Detailed Demonstration
Follow the full **25-step script** in `02_Live_Demonstration_Step_by_Step.md`, plus:
- Show `GET /health` and Swagger UI at `http://127.0.0.1:8000/docs`.
- Walk through **Security & Audit** (`/security-audit`) to explain the audit trail and cryptographic tamper/AAD demonstrations.
- Briefly open `ml/models/baseline_1dcnn.py`, `ml/explainability/gradcam.py`, and `backend/services/share_service.py` in the IDE to connect UI actions to actual code.
