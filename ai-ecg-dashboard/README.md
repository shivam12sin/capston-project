# AI ECG Dashboard — Clinical Decision Support & Secure Transmission Frontend

An interactive, responsive React application built with Vite and modern CSS for real-time 12-lead ECG analysis, deep learning diagnostic inference, temporal explainability visualization, and cryptographically secure report transmission.

---

## Key Features

1. **12-Lead Multi-Lead ECG Viewer**:
   - Interactive canvas-based rendering for standard 12-lead ECG recordings (Leads I, II, III, aVR, aVL, aVF, V1, V2, V3, V4, V5, V6).
   - Calibrated 100 Hz sampling rate, 10.0-second window (1,000 time steps per lead).
   - High-fidelity lead selection, amplitude scaling, and medical grid background.

2. **Multi-Label Diagnostic Inference**:
   - Live integration with the FastAPI backend and trained deep learning models (Baseline 1D CNN, ResNet-1D, Attention 1D CNN).
   - Real-time prediction across 5 PTB-XL diagnostic superclasses: `NORM` (Normal), `MI` (Myocardial Infarction), `STTC` (ST/T Change), `CD` (Conduction Disturbance), and `HYP` (Hypertrophy).
   - Calibrated probability outputs with temperature scaling ($T = 1.113$) and decision thresholds.

3. **Temporal Explainability (Grad-CAM 1D)**:
   - Dynamic class-specific 1D Grad-CAM saliency heatmaps overlaid directly on the ECG waveform.
   - Highlights morphology regions (e.g., ST elevation, Q-waves, inverted T-waves) that contributed to specific diagnostic classifications.

4. **Cryptographic Secure Report Transmission**:
   - End-to-end client/server payload transmission using AES-256-GCM AEAD encryption.
   - Interactive payload modes: Summary Report vs. Full 1,000-point Explainable Report.
   - Live measurement of client/server timings and application-layer payload sizes.
   - Interactive adversarial attack simulation: bit-flip ciphertext tampering, AAD modification, and replay attacks with real-time defense verification.

5. **Settings & Operational Configuration**:
   - Dynamic API endpoint configuration, active model selection, and decision threshold calibration.

---

## Tech Stack

- **Framework**: React 19 + Vite 8
- **Icons**: Lucide React
- **Styling**: Modern dark-mode clinical UI theme with CSS variables and responsive grid layouts
- **Networking**: Fetch API with streaming JSON and error handling

---

## Getting Started

### Prerequisites
- Node.js (v18+ recommended)
- Fast-API backend running on `http://127.0.0.1:8000` (see root README)

### Installation & Development

```bash
# Navigate to the dashboard directory
cd ai-ecg-dashboard

# Install dependencies
npm install

# Start development server (runs on http://localhost:5173 by default)
npm run dev

# Build for production
npm run build

# Preview production build
npm run preview
```
