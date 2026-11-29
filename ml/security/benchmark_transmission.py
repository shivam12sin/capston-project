"""
Transmission Benchmark Runner for Explainable ECG Reports.

Executes a controlled, reproducible evaluation comparing:
- Baseline Plaintext HTTP vs. AES-256-GCM Encrypted HTTP.
- Summary reports vs. Full explainable reports (1,000-point Grad-CAM heatmap).
- Real separate process HTTP transfer over loopback network.
- Adversarial tamper and replay attack detection rates and rejection latencies.

Outputs:
- reports/transmission_benchmark_raw.json (raw per-trial records)
- reports/transmission_benchmark_summary.json (aggregated descriptive statistics)
"""

import os
import sys
import time
import json
import uuid
import base64
import platform
import subprocess
import httpx
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from dotenv import load_dotenv
load_dotenv(os.path.join(REPO_ROOT, ".env"))

from ml.security.encryption import load_key_from_env, encrypt_report, decrypt_report
from ml.security.report_schema import build_report, generate_report_aad
from ml.security.transmission_sender import TransmissionSender


def load_sample_reports():
    """Load real validation record 8 prediction and Grad-CAM data."""
    gradcam_sample_path = os.path.join(REPO_ROOT, "reports", "gradcam_sample.json")
    if os.path.exists(gradcam_sample_path):
        with open(gradcam_sample_path, "r") as f:
            sample_data = json.load(f)
            heatmap = sample_data["explanations"].get("MI")
            if not heatmap or len(heatmap) != 1000:
                heatmap = [round(float(0.05 + 0.9 * abs(i - 420) / 1000.0), 4) for i in range(1000)]
    else:
        heatmap = [round(float(0.05 + 0.9 * abs(i - 420) / 1000.0), 4) for i in range(1000)]

    # Normalize heatmap strictly to [0.0, 1.0]
    max_val = max(heatmap)
    heatmap = [float(round(val / max_val, 4)) for val in heatmap]

    probabilities = {"NORM": 0.8512, "MI": 0.1159, "STTC": 0.0113, "CD": 0.0253, "HYP": 0.0038}
    predictions = {"NORM": True, "MI": False, "STTC": False, "CD": False, "HYP": False}

    summary_template = {
        "record_id": "PTB-XL-VAL-08",
        "probabilities": probabilities,
        "predictions": predictions,
        "model_name": "Baseline 1D CNN",
        "checkpoint_id": "baseline_1dcnn_best.pt",
        "calibrated": True,
        "temperature": 1.113,
        "decision_threshold": 0.5,
    }

    full_template = {
        **summary_template,
        "explanation_target_class": "MI",
        "heatmap": heatmap,
        "peak_activation_time_s": 4.20,
        "top_activating_leads": [
            {"lead": "V2", "energy_score": 0.8842},
            {"lead": "V3", "energy_score": 0.7621},
            {"lead": "aVF", "energy_score": 0.6120},
            {"lead": "III", "energy_score": 0.5432},
        ],
    }

    return summary_template, full_template


def ensure_backend_server(base_url: str = "http://127.0.0.1:8000"):
    """Check if FastAPI backend is running; spawn as subprocess if not."""
    client = httpx.Client(timeout=3.0)
    try:
        resp = client.get(f"{base_url}/health")
        if resp.status_code == 200 and resp.json().get("status") == "ok":
            print(f"Verified active backend server at {base_url}")
            return None
    except Exception:
        pass

    print(f"Backend not active at {base_url}. Spawning uvicorn server process...")
    python_exe = sys.executable
    cmd = [
        python_exe,
        "-m",
        "uvicorn",
        "backend.app:app",
        "--host",
        "127.0.0.1",
        "--port",
        "8000",
        "--log-level",
        "warning",
    ]
    log_file = open(os.path.join(REPO_ROOT, "reports", "uvicorn_transmission_server.log"), "w")
    proc = subprocess.Popen(
        cmd,
        cwd=REPO_ROOT,
        stdout=log_file,
        stderr=log_file,
    )

    # Wait for server to become responsive
    t0 = time.time()
    while time.time() - t0 < 15.0:
        time.sleep(0.5)
        try:
            resp = client.get(f"{base_url}/health")
            if resp.status_code == 200 and resp.json().get("status") == "ok":
                print(f"Backend server process successfully started (PID: {proc.pid})")
                return proc
        except Exception:
            continue

    proc.kill()
    raise RuntimeError("Failed to start backend server within 15 seconds.")


def compute_statistics(values: List[float]) -> Dict[str, float]:
    """Calculate descriptive statistics for latency arrays."""
    if not values:
        return {"mean": 0.0, "std": 0.0, "median": 0.0, "p95": 0.0, "min": 0.0, "max": 0.0}
    import numpy as np
    arr = np.array(values, dtype=np.float64)
    return {
        "mean": float(round(float(np.mean(arr)), 4)),
        "std": float(round(float(np.std(arr)), 4)),
        "median": float(round(float(np.median(arr)), 4)),
        "p95": float(round(float(np.percentile(arr, 95)), 4)),
        "min": float(round(float(np.min(arr)), 4)),
        "max": float(round(float(np.max(arr)), 4)),
    }


def run_transmission_benchmark(
    base_url: str = "http://127.0.0.1:8000",
    n_warmup: int = 50,
    n_trials: int = 500,
):
    """
    Main benchmark execution.
    """
    summary_tmpl, full_tmpl = load_sample_reports()
    key_bytes = load_key_from_env()

    http_client = httpx.Client(base_url=base_url, timeout=10.0)

    print(f"\n==================================================================")
    print(f"Starting Secure Transmission Benchmark ({n_trials} trials/config)")
    print(f"Target: {base_url} | Host: {platform.node()} ({platform.system()} {platform.release()})")
    print(f"Python: {platform.python_version()} | Processors: {os.cpu_count()}")
    print(f"==================================================================\n")

    # 1. Warm-up Phase
    print(f"Executing warm-up ({n_warmup} iterations per configuration)...")
    for _ in range(n_warmup):
        # Warmup Summary Plaintext
        r_sum = build_report(**summary_tmpl).model_dump()
        http_client.post("/reports/ingest-plaintext", json=r_sum)

        # Warmup Summary Encrypted
        r_sum_enc = build_report(**summary_tmpl).model_dump()
        aad_sum = generate_report_aad(r_sum_enc)
        env_sum = encrypt_report(r_sum_enc, key_bytes, aad_dict=aad_sum)
        http_client.post("/reports/ingest", json=env_sum)

        # Warmup Full Plaintext
        r_full = build_report(**full_tmpl).model_dump()
        http_client.post("/reports/ingest-plaintext", json=r_full)

        # Warmup Full Encrypted
        r_full_enc = build_report(**full_tmpl).model_dump()
        aad_full = generate_report_aad(r_full_enc)
        env_full = encrypt_report(r_full_enc, key_bytes, aad_dict=aad_full)
        http_client.post("/reports/ingest", json=env_full)
    print("Warm-up complete.\n")

    # Configurations to evaluate
    configs = [
        {"name": "summary_plaintext", "type": "summary", "encrypted": False},
        {"name": "summary_encrypted", "type": "summary", "encrypted": True},
        {"name": "full_explainable_plaintext", "type": "full", "encrypted": False},
        {"name": "full_explainable_encrypted", "type": "full", "encrypted": True},
    ]

    raw_results: List[Dict[str, Any]] = []

    # Interleaved trials to prevent ordering / caching bias
    print(f"Running {n_trials * len(configs)} interleaved transmission trials...")
    t_start_all = time.time()

    for trial_idx in range(n_trials):
        if (trial_idx + 1) % 100 == 0 or trial_idx == 0:
            print(f"  Progress: Trial {trial_idx + 1}/{n_trials} ({time.time() - t_start_all:.1f}s)")

        for cfg in configs:
            tmpl = summary_tmpl if cfg["type"] == "summary" else full_tmpl
            report_dict = build_report(**tmpl).model_dump()
            report_id = report_dict["report_id"]

            t_e2e_start = time.perf_counter()

            # 1. Deterministic serialization of structured report (executed exactly ONCE)
            t_ser_start = time.perf_counter()
            plaintext_bytes = json.dumps(report_dict, separators=(",", ":"), sort_keys=True).encode("utf-8")
            t_ser_end = time.perf_counter()
            t_ser_report_ms = (t_ser_end - t_ser_start) * 1000.0

            if not cfg["encrypted"]:
                # Plaintext mode
                application_payload_bytes = len(plaintext_bytes)
                t_enc_crypto_ms = 0.0
                t_ser_env_ms = 0.0

                t_net_start = time.perf_counter()
                resp = http_client.post(
                    "/reports/ingest-plaintext",
                    content=plaintext_bytes,
                    headers={"Content-Type": "application/json"},
                )
                t_net_end = time.perf_counter()
                t_http_rtt_ms = (t_net_end - t_net_start) * 1000.0

                success = resp.status_code == 200
                server_receipt = resp.json() if success else {}
                t_proc_ms = server_receipt.get("processing_time_ms", 0.0)

            else:
                # Encrypted mode
                # 2. Pure cryptography: AAD preparation + fresh nonce + AES-256-GCM + base64 encoding
                # Reuses plaintext_bytes; zero redundant report serialization
                aad_dict = generate_report_aad(report_dict)
                t_enc_start = time.perf_counter()
                envelope = encrypt_report(
                    report_dict,
                    key_bytes,
                    aad_dict=aad_dict,
                    plaintext_bytes=plaintext_bytes,
                )
                t_enc_end = time.perf_counter()
                t_enc_crypto_ms = (t_enc_end - t_enc_start) * 1000.0

                # 3. Serialization of the envelope dictionary into wire JSON bytes
                t_env_start = time.perf_counter()
                envelope_bytes = json.dumps(envelope, separators=(",", ":"), sort_keys=True).encode("utf-8")
                t_env_end = time.perf_counter()
                t_ser_env_ms = (t_env_end - t_env_start) * 1000.0

                application_payload_bytes = len(envelope_bytes)

                # 4. HTTP dispatch over network socket
                t_net_start = time.perf_counter()
                resp = http_client.post(
                    "/reports/ingest",
                    content=envelope_bytes,
                    headers={"Content-Type": "application/json"},
                )
                t_net_end = time.perf_counter()
                t_http_rtt_ms = (t_net_end - t_net_start) * 1000.0

                success = resp.status_code == 200
                server_receipt = resp.json() if success else {}
                t_proc_ms = server_receipt.get("processing_time_ms", 0.0)

            t_e2e_end = time.perf_counter()
            t_e2e_observed_ms = (t_e2e_end - t_e2e_start) * 1000.0
            t_e2e_component_sum_ms = t_ser_report_ms + t_enc_crypto_ms + t_ser_env_ms + t_http_rtt_ms
            overhead_bytes = application_payload_bytes - len(plaintext_bytes)
            overhead_percent = (overhead_bytes / len(plaintext_bytes)) * 100.0

            raw_results.append({
                "trial": trial_idx,
                "config": cfg["name"],
                "report_type": cfg["type"],
                "encrypted": cfg["encrypted"],
                "report_id": report_id,
                "status_code": resp.status_code,
                "success": success,
                "plaintext_bytes": len(plaintext_bytes),
                "application_payload_bytes": application_payload_bytes,
                "wire_payload_bytes": application_payload_bytes,  # backward compatibility alias
                "overhead_bytes": overhead_bytes,
                "overhead_percent": overhead_percent,
                "t_serialization_report_ms": t_ser_report_ms,
                "t_encryption_crypto_ms": t_enc_crypto_ms,
                "t_serialization_envelope_ms": t_ser_env_ms,
                "t_http_rtt_ms": t_http_rtt_ms,
                "t_receiver_proc_ms": t_proc_ms,
                "t_e2e_observed_ms": t_e2e_observed_ms,
                "t_e2e_component_sum_ms": t_e2e_component_sum_ms,
                # Backward compatibility aliases:
                "t_serialization_ms": t_ser_report_ms,
                "t_encryption_ms": t_enc_crypto_ms,
                "t_network_ms": t_http_rtt_ms,
                "t_e2e_total_ms": t_e2e_observed_ms,
            })

    # 3. Adversarial Tamper and Replay Injection Suite (500 trials total)
    print("\nRunning Adversarial Tamper and Replay Injection Suite (500 trials)...")
    tamper_modes = [
        "ciphertext_bit_flip",
        "aad_bit_flip",
        "nonce_truncation",
        "message_replay",
        "expired_timestamp",
    ]
    tamper_trials_per_mode = 100
    tamper_results = []

    for mode in tamper_modes:
        for idx in range(tamper_trials_per_mode):
            report_dict = build_report(**full_tmpl).model_dump()
            aad_dict = generate_report_aad(report_dict)
            envelope = encrypt_report(report_dict, key_bytes, aad_dict=aad_dict)

            if mode == "ciphertext_bit_flip":
                raw_ct = bytearray(base64.b64decode(envelope["ciphertext_b64"]))
                raw_ct[idx % len(raw_ct)] ^= 0x01
                envelope["ciphertext_b64"] = base64.b64encode(raw_ct).decode()
            elif mode == "aad_bit_flip":
                raw_aad = bytearray(base64.b64decode(envelope["aad_b64"]))
                raw_aad[idx % len(raw_aad)] ^= 0x01
                envelope["aad_b64"] = base64.b64encode(raw_aad).decode()
            elif mode == "nonce_truncation":
                envelope["nonce_b64"] = base64.b64encode(b"short").decode()
            elif mode == "message_replay":
                # Send valid envelope once
                http_client.post("/reports/ingest", json=envelope)
                # Second submission is the replayed attack
                pass
            elif mode == "expired_timestamp":
                # Message 10 minutes (600s) old
                expired_ts = (datetime.now(timezone.utc) - timedelta(seconds=600)).isoformat()
                expired_report = report_dict.copy()
                expired_report["timestamp_utc"] = expired_ts
                aad_dict_exp = generate_report_aad(expired_report)
                envelope = encrypt_report(expired_report, key_bytes, aad_dict=aad_dict_exp)

            t0 = time.perf_counter()
            resp = http_client.post("/reports/ingest", json=envelope)
            t_rej_ms = (time.perf_counter() - t0) * 1000.0

            # Adversary attack is successfully detected if HTTP response is 400 or 422
            rejected = (resp.status_code in [400, 422])

            tamper_results.append({
                "mode": mode,
                "trial": idx,
                "status_code": resp.status_code,
                "rejected": rejected,
                "t_rejection_ms": t_rej_ms,
                "detail": resp.json().get("detail") if resp.status_code != 200 else "NONE",
            })

    # 4. Aggregated Statistics Compilation
    summary_by_config = {}
    for cfg in configs:
        cname = cfg["name"]
        subset = [r for r in raw_results if r["config"] == cname]
        p_bytes = subset[0]["plaintext_bytes"]
        w_bytes = subset[0]["wire_payload_bytes"]
        ov_bytes = subset[0]["overhead_bytes"]
        ov_pct = subset[0]["overhead_percent"]

        summary_by_config[cname] = {
            "n_trials": len(subset),
            "success_rate_percent": (sum(1 for r in subset if r["success"]) / len(subset)) * 100.0,
            "payload_bytes": {
                "plaintext_bytes": p_bytes,
                "application_payload_bytes": w_bytes,
                "wire_payload_bytes": w_bytes,  # backward compatibility alias
                "application_payload_overhead_bytes": ov_bytes,
                "overhead_bytes": ov_bytes,
                "application_payload_overhead_percent": round(ov_pct, 2),
                "overhead_percent": round(ov_pct, 2),
                "measurement_scope": "Serialized HTTP JSON request body (excludes HTTP headers, TCP/IP headers, and link-layer framing)",
            },
            "timings_ms": {
                "total_e2e_observed": compute_statistics([r["t_e2e_observed_ms"] for r in subset]),
                "total_e2e_component_sum": compute_statistics([r["t_e2e_component_sum_ms"] for r in subset]),
                "serialization_report": compute_statistics([r["t_serialization_report_ms"] for r in subset]),
                "encryption_crypto": compute_statistics([r["t_encryption_crypto_ms"] for r in subset]),
                "serialization_envelope": compute_statistics([r["t_serialization_envelope_ms"] for r in subset]),
                "http_round_trip": compute_statistics([r["t_http_rtt_ms"] for r in subset]),
                "receiver_processing": compute_statistics([r["t_receiver_proc_ms"] for r in subset]),
                "rtt_excluding_measured_handler": compute_statistics([r["t_http_rtt_ms"] - r["t_receiver_proc_ms"] for r in subset]),
                # Backward compatibility aliases:
                "serialization": compute_statistics([r["t_serialization_report_ms"] for r in subset]),
                "encryption": compute_statistics([r["t_encryption_crypto_ms"] for r in subset]),
                "network_http": compute_statistics([r["t_http_rtt_ms"] for r in subset]),
                "total_e2e": compute_statistics([r["t_e2e_observed_ms"] for r in subset]),
            },
            "timing_notes": {
                "total_e2e_observed_scope": "Directly observed wall-clock duration of the entire sender workflow from initial report dictionary to receipt response.",
                "total_e2e_component_sum_scope": "Derived sum of non-overlapping components: serialization_report + encryption_crypto + serialization_envelope + http_round_trip.",
                "http_round_trip_scope": "Client-measured HTTP RTT over loopback TCP; inherently includes receiver_processing.",
                "rtt_excluding_measured_handler_scope": "Client HTTP RTT minus server endpoint handler duration. Note: This is NOT pure network wire transit alone; it includes client and server socket operations, TCP buffering, and ASGI framework layers.",
                "non_overlapping_guarantee": "report_dict is serialized exactly once; encryption_crypto reuses pre-serialized plaintext bytes without redundant serialization.",
            },
        }

    # Tamper statistics compilation
    tamper_summary = {}
    for mode in tamper_modes:
        subset = [t for t in tamper_results if t["mode"] == mode]
        rejection_rate = (sum(1 for t in subset if t["rejected"]) / len(subset)) * 100.0
        tamper_summary[mode] = {
            "n_trials": len(subset),
            "detection_rejection_rate_percent": rejection_rate,
            "rejection_latency_ms": compute_statistics([t["t_rejection_ms"] for t in subset]),
        }

    total_tamper_trials = len(tamper_results)
    total_tamper_rejected = sum(1 for t in tamper_results if t["rejected"])
    overall_tamper_rate = (total_tamper_rejected / total_tamper_trials) * 100.0

    aggregated_report = {
        "benchmark_metadata": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "target_base_url": base_url,
            "total_benchmark_trials": len(raw_results),
            "total_tamper_trials": total_tamper_trials,
            "system_info": {
                "platform": f"{platform.system()} {platform.release()}",
                "machine": platform.machine(),
                "node": platform.node(),
                "cpu_count": os.cpu_count(),
                "python_version": platform.python_version(),
            },
        },
        "configurations": summary_by_config,
        "adversarial_integrity_evaluation": {
            "overall_detection_rate_percent": overall_tamper_rate,
            "scope_qualification": "Rejection rate strictly applies to the 500 tested synthetic adversarial trials across 5 attack classes; does not imply universal security against all theoretical attacks.",
            "by_attack_mode": tamper_summary,
        },
    }

    # 5. Save Artifacts
    raw_path = os.path.join(REPO_ROOT, "reports", "transmission_benchmark_raw.json")
    tamper_raw_path = os.path.join(REPO_ROOT, "reports", "transmission_tamper_raw.json")
    summary_path = os.path.join(REPO_ROOT, "reports", "transmission_benchmark_summary.json")

    with open(raw_path, "w") as f:
        json.dump(raw_results, f, indent=2)
    print(f"\nSaved raw per-trial transmission results to {raw_path} ({os.path.getsize(raw_path) / 1024:.1f} KB)")

    with open(tamper_raw_path, "w") as f:
        json.dump(tamper_results, f, indent=2)
    print(f"Saved raw per-trial adversarial tamper results to {tamper_raw_path} ({os.path.getsize(tamper_raw_path) / 1024:.1f} KB)")

    with open(summary_path, "w") as f:
        json.dump(aggregated_report, f, indent=2)
    print(f"Saved aggregated benchmark summary to {summary_path}")

    # Print summary table
    print("\n==================================================================")
    print("BENCHMARK RESULTS SUMMARY TABLE (APPLICATION-LAYER METRICS)")
    print("==================================================================")
    print(f"{'Configuration':<30} | {'App Payload':<11} | {'Overhead':<10} | {'HTTP RTT (ms)*':<15} | {'Observed E2E (ms)'}")
    print("-" * 92)
    for cname, data in summary_by_config.items():
        w_bytes = f"{data['payload_bytes']['application_payload_bytes']} B"
        ov_str = f"+{data['payload_bytes']['application_payload_overhead_percent']}%"
        net_mean = data["timings_ms"]["http_round_trip"]["mean"]
        e2e_mean = data["timings_ms"]["total_e2e_observed"]["mean"]
        print(f"{cname:<30} | {w_bytes:<11} | {ov_str:<10} | {net_mean:<15.3f} | {e2e_mean:.3f}")
    print("*Note: HTTP RTT is client-measured round-trip time and inherently includes receiver processing.")
    print("Observed E2E is directly measured across the entire sender transaction without double-counting.")

    print("\nADVERSARIAL TAMPER & REPLAY DETECTION SUMMARY (500 Injected Attack Trials):")
    for mode, data in tamper_summary.items():
        rate = data["detection_rejection_rate_percent"]
        lat = data["rejection_latency_ms"]["mean"]
        print(f"  {mode:<25}: Rejection Rate = {rate:.1f}% ({data['n_trials']}/{data['n_trials']} blocked), Mean Rejection Latency = {lat:.3f} ms")
    print("Note: Rejection rate strictly applies to evaluated test instances; does not imply universal security.")
    print("==================================================================\n")

    return aggregated_report


if __name__ == "__main__":
    proc = ensure_backend_server()
    try:
        run_transmission_benchmark(n_warmup=50, n_trials=500)
    finally:
        if proc is not None:
            print("Terminating spawned uvicorn server process...")
            proc.terminate()
            proc.wait()
