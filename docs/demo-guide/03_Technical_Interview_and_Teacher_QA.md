# ECG Intelligence — Technical Interview & Teacher Q&A (42 Questions)

> **Note**: Every answer below is grounded in the actual codebase. Where a capability is not implemented or not clinically validated, this is stated explicitly.

---

## 1. Project Overview & Motivation

**Q1. What problem does ECG Intelligence solve?**  
It bridges two gaps: (1) raw deep-learning ECG classifiers lack clinical workflow, explainability, and accountability, and (2) sharing ECG reports between doctors often lacks cryptographic confidentiality, integrity verification, and access revocation. ECG Intelligence unifies 12-lead ECG ingestion, calibrated 1D-CNN inference, Grad-CAM1D explainability, physician-reviewed PDF reporting, and AES-256-GCM doctor-to-doctor sharing.

**Q2. Is this system clinically validated or ready for hospital deployment?**  
**No.** As stated in `backend/services/analysis_service.py`, `pdf_report_service.py`, and the UI footers, ECG Intelligence is an **academic/research and decision-support prototype**. The codebase does not contain prospective clinical trial validation, regulatory clearance (FDA/CE), or HIPAA/GDPR legal certification.

**Q3. Why separate AI output from physician-authored interpretation?**  
AI models can produce false positives/negatives or rely on spurious correlations. Enforcing `clinical_interpretation` and an explicit physician attestation (`review_attestation=True`) before `FINALIZED` ensures a human doctor remains the clinical decision-maker (`backend/services/report_service.py`).

---

## 2. Frontend & Backend Architecture

**Q4. How do the React frontend and FastAPI backend communicate?**  
`ai-ecg-dashboard/src/services/api.js` wraps `fetch` with `credentials: "include"` (sending `HttpOnly` session cookies) and automatically attaches `X-CSRF-Token` from the `ecg_csrf` cookie (or `GET /auth/csrf`) on all `POST`, `PUT`, `PATCH`, and `DELETE` requests.

**Q5. Why did you structure the backend into Routers, Services, Models, and Storage?**  
- **Routers (`backend/routers/`)**: HTTP parsing, auth dependencies, response schemas.
- **Services (`backend/services/`)**: Business rules, clinic/IDOR authorization, locking, encryption, audit logging.
- **Models (`backend/models/`)**: SQLAlchemy ORM tables, foreign keys, partial unique indexes.
- **Storage (`backend/storage/private_storage.py`)**: Abstracted `LocalPrivateStorage` / `S3PrivateStorage` so binary blobs stay out of the database.

**Q6. Why are there both `/studies` and `/patients/:id` routes?**  
ECG studies belong to a patient inside a clinic. Studies are uploaded, listed, and analyzed inside `PatientProfileView.jsx` (`/patients/:patientId`), while `/studies` cleanly redirects to `/patients` (`App.jsx`) so users always land in the patient-scoped workflow.

---

## 3. Database Design

**Q7. Why use SQLite for local demo, and can it move to PostgreSQL?**  
SQLite (`data/ecg_sharing.db`) requires zero external server setup for a single-laptop academic demo and runs in WAL mode with `PRAGMA foreign_keys = ON`. `backend/database.py` and Alembic migrations (`0001`–`0008`) also support `DATABASE_URL` with PostgreSQL partial unique index syntax (`postgresql_where`).

**Q8. How do you prevent race conditions on concurrent analysis or sharing requests?**  
In addition to in-process locks, the database enforces **partial unique indexes**:
- `uq_predictions_active_study`: at most one `PENDING`/`PROCESSING` analysis per study (`backend/models/prediction.py`).
- `uq_medical_reports_prediction`: at most one `MedicalReport` per AI prediction (`backend/models/report.py`).
- `uq_report_shares_active_recipient`: at most one active (`sent`/`acknowledged`) share per `(medical_report_id, recipient_doctor_id)` (`backend/models/sharing.py`).
- `uq_report_shares_sender_idempotency`: sender-wide unique `(sender_doctor_id, idempotency_key)`.

**Q9. How does optimistic locking prevent lost updates on medical reports and shares?**  
`MedicalReport` and `ReportShare` have an integer `version` column mapped via SQLAlchemy `version_id_col`. Update, finalize, acknowledge, and revoke endpoints require `expected_version`; stale versions raise `StaleDataError` or fail the version check and return `HTTP 409 Conflict`.

---

## 4. Authentication & Authorization

**Q10. Why store `HttpOnly` session cookies instead of JWTs in `localStorage`?**  
`localStorage` is readable by any JavaScript (vulnerable to XSS). `ecg_session` is `HttpOnly`, so browser JS cannot read it, and the backend stores only its **SHA-256 hash** (`sessions.token_hash`), allowing instant server-side revocation on logout (`sessions.revoked = 1`).

**Q11. How does CSRF protection work?**  
State-changing cookie-authenticated requests must pass `verify_csrf()` (`backend/security/authentication.py`), which validates `Origin`/`Referer` against `CORS_ORIGINS` and performs constant-time `hmac.compare_digest` on an HMAC-SHA256 signed `ecg_csrf` token bound to the current session hash.

**Q12. How do you prevent unauthorized report access (IDOR)?**  
Every service checks authorization against the authenticated `current_doctor.id`:
- Clinic/patient/study/analysis/report routes call `require_clinic_membership()` / `require_patient_access()` (`backend/security/authorization.py`).
- Share open/PDF/acknowledge routes call `_authorize_recipient_share()` (`share_service.py`), verifying `share.recipient_doctor_id == doctor_id`.

**Q13. What happens if a doctor is removed from a clinic or deactivated?**  
- Removing a `ClinicMembership` (`DELETE /clinics/{id}/members/{doctor_id}`) immediately revokes access to that clinic's patients, studies, analyses, and reports.
- Setting `doctors.status = "inactive"` causes `get_current_doctor()` to reject all requests with `HTTP 403` and blocks them from receiving new shares.

**Q14. Are password reset and email verification implemented?**  
**No.** In `backend/routers/auth.py`, `email_verified` is a `False` placeholder and no password-reset email flow exists yet; this is a documented future improvement.

---

## 5. ECG Processing & Ingestion

**Q15. What canonical format does the AI model expect?**  
12 leads in order `[I, II, III, aVR, aVL, aVF, V1, V2, V3, V4, V5, V6]`, sampled at **100 Hz** for **10.0 seconds** (`1000` samples), in **millivolts (`mV`)**, shape `(12, 1000)` `float32` (`backend/config.py`, `backend/services/ecg_ingestion.py`).

**Q16. Why require explicit metadata (`sampling_rate_hz`, `units`, `leads`) on CSV and JSON uploads?**  
Assuming units (e.g., `uV` vs `mV`) or lead order silently corrupts signal amplitudes by 1000x or swaps anatomical leads. `ecg_ingestion.py` rejects CSV/JSON files lacking explicit metadata.

**Q17. How do you protect against path traversal and unsafe deserialization during upload?**  
- ZIP uploads (`_ingest_wfdb_zip`) reject `..`, leading `/` or `\`, and non-`.hea`/`.dat` entries.
- `.npy` waveforms are saved and loaded with `allow_pickle=False` (`np.load(..., allow_pickle=False)`), blocking arbitrary Python object deserialization.
- Storage keys are validated against `^[a-zA-Z0-9][a-zA-Z0-9/_\-.]{1,240}$` (`validate_storage_key`).

---

## 6. Deep Learning, PTB-XL, Sigmoid & Calibration

**Q18. Why did you choose a 1D CNN instead of a 2D CNN?**  
A 12-lead ECG is a multichannel 1D time series `(12, 1000)` where all 12 leads are synchronized in time. 1D convolutions (`Conv1d`) slide along the time axis while mixing across all 12 lead channels natively—preserving temporal morphology without converting waveforms into images (which loses resolution and adds rendering overhead). `Baseline1DCNN` uses only ~187k parameters, making CPU/low-VRAM inference fast.

**Q19. Why did you choose the PTB-XL dataset?**  
PTB-XL is a large, publicly available, well-curated 12-lead clinical ECG dataset with standardized diagnostic superclasses and recommended patient-stratified folds (Folds 1–8 train, 9 val, 10 test), preventing patient leakage.

**Q20. Why are there five output classes?**  
The model predicts the five standard PTB-XL diagnostic superclasses (`TARGET_LABELS` in `backend/config.py`): `NORM` (Normal ECG), `MI` (Myocardial Infarction), `STTC` (ST/T Change), `CD` (Conduction Disturbance), and `HYP` (Hypertrophy).

**Q21. Why use Sigmoid instead of Softmax?**  
ECG diagnoses are **multi-label**, not mutually exclusive: a single patient can have both Myocardial Infarction (`MI`) and Conduction Disturbance (`CD`) simultaneously. Softmax forces probabilities to compete and sum to 1.0, whereas independent Sigmoid functions (`σ(z_i / T)`) evaluate each class independently.

**Q22. Why do the probabilities not add up to 100%?**  
Because each of the 5 classes uses an independent Sigmoid output (`0` to `1`), not a Softmax distribution. Five independent probabilities can sum to less than 100% (e.g., low confidence across all) or more than 100% (co-occurring conditions).

**Q23. What is the purpose of temperature calibration (`T = 1.113`)?**  
Neural networks trained with binary cross-entropy can become overconfident. Post-hoc temperature scaling divides raw logits by `T = 1.113` (`backend/config.py:18`) before applying Sigmoid, improving probability calibration (Expected Calibration Error) without changing class ranking.

**Q24. How is normalization consistency guaranteed between training and inference?**  
`backend/model_service.py:41` loads `ml/data_pipeline/norm_stats.json` (lead-wise means and standard deviations computed strictly on PTB-XL Folds 1–8) and applies `(signal - mean) / (std + 1e-6)` identically to training.

---

## 7. Grad-CAM Explainability

**Q25. How does Grad-CAM identify important ECG regions?**  
`GradCAM1D` (`ml/explainability/gradcam.py`) registers forward and backward hooks on `model.stage4` (the final `Conv1DBlock` with `256` channels and length `125`). It computes $\alpha_k^c = \frac{1}{125}\sum_t \frac{\partial y^c}{\partial A_{k,t}}$, takes $\text{ReLU}(\sum_k \alpha_k^c A_k)$, linearly interpolates to `1000` samples, and normalizes to `[0, 1]`.

**Q26. Does Grad-CAM prove that the model is correct?**  
**No.** Grad-CAM shows **which temporal regions positively influenced the target class logit**, not whether the underlying prediction is clinically accurate or causally valid. A model can attend to the right region and still misclassify, or attend to artifacts.

**Q27. Why store the Grad-CAM heatmap in private storage instead of recomputing it every time?**  
Persisting the `(1000,)` `float32` `.npy` array (`explanations.saliency_storage_key`) makes reopening past analyses instant (`GET /analyses/{id}/explanation`) and ensures the explanation attached to a historical report remains reproducible.

---

## 8. Medical Report Generation

**Q28. Why is a physician required to review the AI report?**  
Automated AI probabilities are decision-support only. `report_service.py` requires non-empty `clinical_interpretation` and `review_attestation=True` before transitioning `DRAFT -> REVIEWED`, ensuring clinical accountability.

**Q29. How do you ensure report integrity once finalized?**  
On `POST /reports/{id}/finalize`, `report_service.py` generates the PDF, computes its **SHA-256 checksum** (`pdf_checksum_sha256`), stores it in private storage, sets `status = "FINALIZED"`, and blocks any future `PATCH` edits (`HTTP 409`).

**Q30. Why escape text in `pdf_report_service.py`?**  
`xml.sax.saxutils.escape` escapes `<`, `>`, and `&` in doctor-authored notes and patient metadata before passing strings to ReportLab `Paragraph`, preventing XML markup injection or PDF rendering crashes.

---

## 9. Encryption & Secure Doctor-to-Doctor Sharing

**Q31. Why use AES-256-GCM instead of AES-CBC?**  
AES-256-GCM is an **Authenticated Encryption with Associated Data (AEAD)** mode: it provides both confidentiality and cryptographic integrity/authenticity (16-byte authentication tag). AES-CBC only provides confidentiality and is vulnerable to padding-oracle/tampering attacks unless paired with a separate HMAC.

**Q32. What is the difference between a DEK and a KEK?**  
- **DEK (Data Encryption Key)**: A fresh random 256-bit key generated **per share** (`generate_dek()`) to encrypt that share's JSON snapshot and PDF.
- **KEK (Key Encryption Key)**: A versioned master key (`ACTIVE_KEK_VERSION`, e.g., `v1` in `AES_KEYRING_JSON` / `AES_KEY_B64`) used solely to **wrap (encrypt)** and **unwrap** DEKs (`backend/security/keyring.py`).

**Q33. Why use envelope encryption (DEK + KEK) instead of encrypting everything directly with one key?**  
Envelope encryption isolates each share with its own unique DEK and enables **KEK rotation** (`rewrap_dek()`) without re-encrypting large report/PDF ciphertexts.

**Q34. Why does AES-GCM require a unique nonce?**  
Reusing a `(key, nonce)` pair in AES-GCM is catastrophic: it leaks the XOR of plaintexts and allows an attacker to recover the authentication key and forge ciphertexts. `share_service.py` generates a fresh `os.urandom(12)` nonce for the JSON snapshot (`nonce_b64`) and a **separate** fresh `os.urandom(12)` nonce for the PDF (`pdf_nonce_b64`).

**Q35. What is AAD (Additional Authenticated Data)?**  
AAD is metadata authenticated by the GCM tag without being encrypted. `share_service.py:_build_share_aad()` binds `share_id`, `medical_report_id`, `sender_doctor_id`, `recipient_doctor_id`, `report_version_snapshot`, and `artifact` (`"snapshot_json"` or `"snapshot_pdf"`) into canonical sorted JSON, preventing ciphertext swapping across shares, users, or artifacts.

**Q36. How do you prevent duplicate sharing requests?**  
`POST /reports/{id}/shares` requires a mandatory `idempotency_key` (≥ 8 chars) and computes a canonical SHA-256 `request_hash` (`compute_share_request_hash`). Retrying with the same key and same payload returns the original share; reusing the key with a different payload returns `HTTP 409`.

**Q37. What happens if a shared report expires or is revoked?**  
- **Expired**: `open_share` / `download_share_pdf` / `acknowledge_share` detect `expires_at_utc <= now`, transition `status` to `"expired"`, and return `HTTP 410 Gone`.
- **Revoked**: `revoke_share` sets `status = "revoked"`; any subsequent open, PDF download, or acknowledgment is rejected with `HTTP 403 Forbidden` (both disabled in UI and enforced on backend).

**Q38. Why create an immutable snapshot instead of reading the live `MedicalReport` when Doctor B opens it?**  
Clinical records or storage references might be updated or archived later. Encrypting a point-in-time JSON snapshot and PDF copy guarantees Doctor B sees the exact finalized artifact Doctor A attested to at share creation time.

---

## 10. Audit Logging, Testing & Future Improvements

**Q39. What does the audit trail record, and how does it protect privacy?**  
`audit_events` records `event_type`, `actor_doctor_id`, `report_id`, `created_at_utc`, and `detail` using internal IDs—excluding patient names, DOBs, waveforms, and decrypted clinical text.

**Q40. How is the codebase tested?**  
The `tests/` directory contains 21 test files (`157` passing pytest tests) covering ML architectures, preprocessing parity, calibration, Grad-CAM, AES-GCM tamper detection, Alembic migrations, auth/CSRF/rate-limiting, clinic/patient isolation, ECG ingestion, persistent analysis, PDF reports, and sharing/KEK rotation—plus live Chrome browser QA.

**Q41. What are the main limitations of the current prototype?**  
1. No email-based password reset or email verification.
2. In-memory rate limiting (`InMemoryRateLimiter`) is single-process only.
3. No automated background storage garbage collector for crash-orphaned blobs.
4. No clinical validation or regulatory certification (research/academic prototype only).

**Q42. What future improvements would you prioritize for a real clinic?**  
Migrating to managed PostgreSQL + S3, Redis-backed multi-worker rate limiting, startup secret enforcement for `APP_ENV=production`, password-reset workflows, and formal clinical validation studies.
