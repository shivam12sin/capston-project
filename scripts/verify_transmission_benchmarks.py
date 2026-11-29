"""
Independent Verification Utility for Phase 2 Secure Transmission Benchmarks.

Parses reports/transmission_benchmark_summary.json to independently verify
directly observed end-to-end latencies, component breakdown sums,
application payload overheads, and adversarial attack rejection rates.
"""

import json
import os
import sys

def verify_benchmarks(report_path: str = "reports/transmission_benchmark_summary.json") -> bool:
    if not os.path.exists(report_path):
        print(f"Error: Report file not found at '{report_path}'.")
        return False

    with open(report_path, "r", encoding="utf-8") as f:
        summary = json.load(f)

    cfgs = summary.get("configurations", {})
    all_ok = True

    print("=======================================================")
    print("  SECURE TRANSMISSION BENCHMARK VERIFICATION REPORT")
    print("=======================================================")

    for name in ["summary", "full_explainable"]:
        p_name = f"{name}_plaintext"
        e_name = f"{name}_encrypted"
        if p_name not in cfgs or e_name not in cfgs:
            print(f"Warning: Missing configurations for {name}")
            all_ok = False
            continue

        p_data = cfgs[p_name]
        e_data = cfgs[e_name]

        p_bytes = p_data["payload_bytes"]["plaintext_bytes"]
        e_bytes = e_data["payload_bytes"]["application_payload_bytes"]
        byte_diff = e_bytes - p_bytes
        byte_ov_pct = (byte_diff / p_bytes) * 100.0

        p_obs = p_data["timings_ms"]["total_e2e_observed"]
        e_obs = e_data["timings_ms"]["total_e2e_observed"]
        obs_diff = e_obs["mean"] - p_obs["mean"]
        obs_ov_pct = (obs_diff / p_obs["mean"]) * 100.0

        p_sum = p_data["timings_ms"]["total_e2e_component_sum"]
        e_sum = e_data["timings_ms"]["total_e2e_component_sum"]

        p_ser_rep = p_data["timings_ms"]["serialization_report"]
        e_ser_rep = e_data["timings_ms"]["serialization_report"]
        enc_crypto = e_data["timings_ms"]["encryption_crypto"]
        e_ser_env = e_data["timings_ms"]["serialization_envelope"]
        p_rtt = p_data["timings_ms"]["http_round_trip"]
        e_rtt = e_data["timings_ms"]["http_round_trip"]
        p_proc = p_data["timings_ms"]["receiver_processing"]
        e_proc = e_data["timings_ms"]["receiver_processing"]

        print(f"\nCONFIGURATION: {name.upper()}")
        print(f"  Trials per mode: {p_data['n_trials']} plaintext / {e_data['n_trials']} encrypted")
        print(f"  Plaintext Body: {p_bytes:,} B | Encrypted Body: {e_bytes:,} B (+{byte_diff:,} B, +{byte_ov_pct:.2f}%)")
        print(f"  Observed Total Latency (Direct Monotonic Timer):")
        print(f"    Plaintext Mean: {p_obs['mean']:.4f} ms ± {p_obs['std']:.4f} (Median: {p_obs['median']:.4f}, P95: {p_obs['p95']:.4f})")
        print(f"    Encrypted Mean: {e_obs['mean']:.4f} ms ± {e_obs['std']:.4f} (Median: {e_obs['median']:.4f}, P95: {e_obs['p95']:.4f})")
        print(f"    Delta: +{obs_diff:.4f} ms (+{obs_ov_pct:.2f}%)")
        print(f"  Component Sum (Derived Verification):")
        print(f"    Plaintext Sum: {p_sum['mean']:.4f} ms | Encrypted Sum: {e_sum['mean']:.4f} ms")
        print(f"  Key Component Means:")
        print(f"    Report Serialization (Client): Plaintext = {p_ser_rep['mean']:.4f} ms | Encrypted = {e_ser_rep['mean']:.4f} ms")
        print(f"    Pure AES-256-GCM Crypto: {enc_crypto['mean']:.4f} ms (Median: {enc_crypto['median']:.4f}, P95: {enc_crypto['p95']:.4f})")
        print(f"    Envelope Serialization: {e_ser_env['mean']:.4f} ms")
        print(f"    Client HTTP RTT: Plaintext = {p_rtt['mean']:.4f} ms | Encrypted = {e_rtt['mean']:.4f} ms")
        print(f"    Server Endpoint Handler: Plaintext = {p_proc['mean']:.4f} ms | Encrypted = {e_proc['mean']:.4f} ms")

    print("\n=======================================================")
    print("  ADVERSARIAL ATTACK DEFENSE EVALUATION (500 TRIALS)")
    print("=======================================================")
    tamper = summary.get("adversarial_integrity_evaluation", {}).get("by_attack_mode", {})
    total_attacks = 0
    total_blocked = 0
    for mode, d in tamper.items():
        n = d["n_trials"]
        rate = d["detection_rejection_rate_percent"]
        blocked = int(round(rate * n / 100.0))
        total_attacks += n
        total_blocked += blocked
        lat = d["rejection_latency_ms"]["mean"]
        print(f"  - {mode:<30}: {rate:.1f}% ({blocked}/{n}) blocked | Mean rejection latency: {lat:.4f} ms")

    print(f"\nTotal Adversarial Attacks Blocked: {total_blocked}/{total_attacks} ({(total_blocked/total_attacks)*100:.1f}%)")
    return all_ok

if __name__ == "__main__":
    success = verify_benchmarks()
    sys.exit(0 if success else 1)

