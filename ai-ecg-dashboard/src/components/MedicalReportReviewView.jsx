import { useState, useEffect, useCallback } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  CheckCircle2,
  Download,
  FileCheck2,
  Info,
  Lock,
  RefreshCw,
  Save,
  Send,
  ShieldAlert,
  ShieldOff,
} from "lucide-react";
import { api } from "../services/api";
import PageHeader from "./ui/PageHeader";
import SectionCard from "./ui/SectionCard";
import { EmptyState, ErrorState, LoadingState } from "./ui/StateFeedback";

function createIdempotencyKey() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `shr-${crypto.randomUUID()}`;
  }
  return `shr-${Math.random().toString(36).slice(2, 14)}`;
}

const PROBABILITY_CLASSES = [
  { code: "NORM", label: "Normal ECG" },
  { code: "MI", label: "Myocardial Infarction" },
  { code: "STTC", label: "ST/T-wave Change" },
  { code: "CD", label: "Conduction Disturbance" },
  { code: "HYP", label: "Hypertrophy" },
];

export default function MedicalReportReviewView() {
  const { reportId } = useParams();
  const navigate = useNavigate();

  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [conflictError, setConflictError] = useState(null);
  const [statusMsg, setStatusMsg] = useState(null);

  const [reportScope, setReportScope] = useState("full_explainable");
  const [clinicalInterpretation, setClinicalInterpretation] = useState("");
  const [recommendations, setRecommendations] = useState("");
  const [doctorNotes, setDoctorNotes] = useState("");
  const [reviewAttestation, setReviewAttestation] = useState(false);

  const [saving, setSaving] = useState(false);
  const [confirmFinalize, setConfirmFinalize] = useState(false);
  const [finalizing, setFinalizing] = useState(false);
  const [downloadingPdf, setDownloadingPdf] = useState(false);

  // Phase 6C: Share with Doctor state (only active when FINALIZED)
  const [reportShares, setReportShares] = useState([]);
  const [loadingShares, setLoadingShares] = useState(false);
  const [recipientEmail, setRecipientEmail] = useState("");
  const [shareNote, setShareNote] = useState("");
  const [includePdf, setIncludePdf] = useState(true);
  const [expiresInHours, setExpiresInHours] = useState("72");
  const [shareIdempotencyKey, setShareIdempotencyKey] = useState(() => createIdempotencyKey());
  const [sharing, setSharing] = useState(false);
  const [shareError, setShareError] = useState(null);
  const [shareSuccess, setShareSuccess] = useState(null);
  const [revokingShareId, setRevokingShareId] = useState(null);

  const syncFormFromReport = (data) => {
    setReport(data);
    setReportScope(data.report_scope || "full_explainable");
    setClinicalInterpretation(data.clinical_interpretation || "");
    setRecommendations(data.recommendations || "");
    setDoctorNotes(data.doctor_notes || "");
    setReviewAttestation(false);
    setConfirmFinalize(false);
  };

  const loadShares = useCallback(async () => {
    setLoadingShares(true);
    try {
      const list = await api.getReportShares(reportId);
      setReportShares(list);
    } catch {
      setReportShares([]);
    } finally {
      setLoadingShares(false);
    }
  }, [reportId]);

  const loadReport = useCallback(async () => {
    setLoading(true);
    setError(null);
    setConflictError(null);
    try {
      const data = await api.getMedicalReport(reportId);
      syncFormFromReport(data);
      if (data.status === "FINALIZED") {
        await loadShares();
      } else {
        setReportShares([]);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [reportId, loadShares]);

  useEffect(() => {
    const t = setTimeout(() => {
      loadReport();
    }, 0);
    return () => clearTimeout(t);
  }, [loadReport]);

  const handleSave = async ({ markReviewed = false } = {}) => {
    if (!report) return;
    setSaving(true);
    setError(null);
    setConflictError(null);
    setStatusMsg(null);
    try {
      const payload = {
        expected_version: report.version,
        report_scope: reportScope,
        clinical_interpretation: clinicalInterpretation,
        recommendations,
        doctor_notes: doctorNotes,
      };
      if (markReviewed) {
        payload.target_status = "REVIEWED";
        payload.review_attestation = reviewAttestation;
      }
      const updated = await api.updateMedicalReport(report.id, payload);
      syncFormFromReport(updated);
      setStatusMsg(
        markReviewed
          ? "Report attested and marked REVIEWED."
          : updated.status === "DRAFT" && report.status === "REVIEWED"
            ? "Draft updated. Prior review attestation was invalidated; please re-review before finalizing."
            : "Report draft saved."
      );
    } catch (err) {
      if (err.status === 409) {
        setConflictError(err.message);
      } else {
        setError(err.message);
      }
    } finally {
      setSaving(false);
    }
  };

  const handleFinalize = async () => {
    if (!report) return;
    setFinalizing(true);
    setError(null);
    setConflictError(null);
    setStatusMsg(null);
    try {
      const finalized = await api.finalizeMedicalReport(report.id, report.version);
      syncFormFromReport(finalized);
      setStatusMsg("Report finalized and official PDF generated.");
      await loadShares();
    } catch (err) {
      if (err.status === 409) {
        setConflictError(err.message);
      } else {
        setError(err.message);
      }
    } finally {
      setFinalizing(false);
      setConfirmFinalize(false);
    }
  };

  const handleDownloadPdf = async () => {
    if (!report) return;
    setDownloadingPdf(true);
    setError(null);
    try {
      await api.downloadMedicalReportPdf(report.id);
    } catch (err) {
      setError(err.message);
    } finally {
      setDownloadingPdf(false);
    }
  };

  const handleCreateShare = async (e) => {
    e.preventDefault();
    if (sharing || !report || report.status !== "FINALIZED" || !recipientEmail.trim()) return;
    setSharing(true);
    setShareError(null);
    setShareSuccess(null);
    try {
      const payload = {
        recipient_email: recipientEmail.trim(),
        include_pdf: includePdf,
        idempotency_key: shareIdempotencyKey,
      };
      if (shareNote.trim()) {
        payload.share_note = shareNote.trim();
      }
      if (expiresInHours !== "none") {
        payload.expires_in_hours = Number(expiresInHours);
      }
      const created = await api.createReportShare(report.id, payload);
      setShareSuccess(
        `Shared finalized report with ${created.recipient_name || created.recipient_email} (Share ID: ${created.share_id}).`
      );
      setRecipientEmail("");
      setShareNote("");
      setShareIdempotencyKey(createIdempotencyKey());
      await loadShares();
    } catch (err) {
      setShareError(err.message);
    } finally {
      setSharing(false);
    }
  };

  const handleRevokeShare = async (share) => {
    setRevokingShareId(share.share_id);
    setShareError(null);
    setShareSuccess(null);
    try {
      await api.revokeShare(share.share_id, share.version);
      setShareSuccess(`Revoked access for ${share.recipient_email || share.recipient_doctor_id}.`);
      await loadShares();
    } catch (err) {
      if (err.status === 409) {
        setShareError(`${err.message} Share list has been refreshed.`);
        await loadShares();
      } else {
        setShareError(err.message);
      }
    } finally {
      setRevokingShareId(null);
    }
  };

  if (loading) {
    return <LoadingState message="Loading medical report..." />;
  }

  if (error && !report) {
    return (
      <div>
        <div style={{ marginBottom: 14 }}>
          <button type="button" className="btn btn-outline btn-sm" onClick={() => navigate("/patients")}>
            <ArrowLeft size={13} />
            Back to Patients
          </button>
        </div>
        <ErrorState title="Unable to Load Medical Report" description={error} />
      </div>
    );
  }

  if (!report) return null;

  const isFinalized = report.status === "FINALIZED";
  const isReviewed = report.status === "REVIEWED";
  const ai = report.ai_analysis_summary;

  return (
    <div>
      <div style={{ marginBottom: 14, display: "flex", gap: 10, flexWrap: "wrap" }}>
        <button
          type="button"
          className="btn btn-outline btn-sm"
          onClick={() => navigate(`/patients/${encodeURIComponent(report.patient_id)}`)}
        >
          <ArrowLeft size={13} />
          Back to Patient Profile
        </button>
      </div>

      <PageHeader
        title={`Medical Report · ${report.id}`}
        description={`Author: ${report.author_doctor_name || report.author_doctor_id} · Version v${report.version} · Created ${new Date(report.created_at_utc).toLocaleString()}`}
        actions={
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <span className={`status-pill ${isFinalized || isReviewed ? "ok" : "pending"}`}>
              {report.status}
            </span>
            {isFinalized && report.has_pdf && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={downloadingPdf}
                onClick={handleDownloadPdf}
              >
                <Download size={14} />
                {downloadingPdf ? "Downloading..." : "Download PDF"}
              </button>
            )}
          </div>
        }
      />

      {conflictError && (
        <div
          style={{
            marginBottom: 16,
            padding: "12px 14px",
            borderRadius: "var(--radius-md)",
            border: "1px solid #f59e0b",
            background: "#fffbeb",
            color: "#92400e",
          }}
        >
          <div style={{ fontWeight: 700, display: "flex", alignItems: "center", gap: 6 }}>
            <ShieldAlert size={15} />
            Concurrent Modification Conflict (HTTP 409)
          </div>
          <div style={{ fontSize: 13, marginTop: 4 }}>{conflictError}</div>
          <div style={{ marginTop: 8 }}>
            <button type="button" className="btn btn-outline btn-sm" onClick={loadReport}>
              <RefreshCw size={13} />
              Reload Latest Report
            </button>
          </div>
        </div>
      )}

      {error && (
        <div style={{ marginBottom: 16 }}>
          <ErrorState title="Medical Report Action Failed" description={error} />
        </div>
      )}

      {statusMsg && (
        <div
          style={{
            marginBottom: 16,
            padding: "10px 12px",
            borderRadius: "var(--radius-md)",
            border: "1px solid var(--status-normal-border)",
            background: "var(--status-normal-bg)",
            color: "var(--status-normal-text)",
            fontSize: 13,
            display: "flex",
            alignItems: "center",
            gap: 6,
          }}
        >
          <CheckCircle2 size={14} />
          {statusMsg}
        </div>
      )}

      <div className="two-col-grid">
        {/* Section 1: AI Research / Decision-Support Output (Read-Only) */}
        <SectionCard
          title="1. AI Research / Decision-Support Output (Read-Only)"
          subtitle="Persisted model probabilities & Grad-CAM summary — not a confirmed clinical diagnosis"
        >
          {ai ? (
            <div>
              <div
                style={{
                  marginBottom: 14,
                  padding: "10px 12px",
                  borderRadius: "var(--radius-md)",
                  border: "1px solid #fcd34d",
                  background: "#fef3c7",
                  color: "#92400e",
                  fontSize: 12.5,
                  display: "flex",
                  gap: 8,
                  alignItems: "flex-start",
                }}
              >
                <Info size={15} style={{ flexShrink: 0, marginTop: 2 }} />
                <span>{ai.disclaimer}</span>
              </div>

              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
                  gap: 10,
                  marginBottom: 14,
                }}
              >
                <div className="metric-card" style={{ padding: 10 }}>
                  <div className="metric-label">Highest Calibrated Class</div>
                  <div className="metric-value" style={{ fontSize: 20 }}>
                    {ai.predicted_class || "—"}
                  </div>
                  <div className="metric-sub">
                    {ai.predicted_class_probability != null
                      ? `${(ai.predicted_class_probability * 100).toFixed(1)}% score`
                      : "—"}
                  </div>
                </div>
                <div className="metric-card" style={{ padding: 10 }}>
                  <div className="metric-label">Model &amp; Calibration</div>
                  <div className="metric-value" style={{ fontSize: 14 }}>{ai.model_name}</div>
                  <div className="metric-sub">
                    {ai.model_version} · T={ai.temperature ?? "1.113"}
                  </div>
                </div>
              </div>

              <div style={{ display: "grid", gap: 8, marginBottom: 14 }}>
                {PROBABILITY_CLASSES.map(({ code, label }) => {
                  const prob = Number(ai.probabilities?.[code] ?? 0);
                  const pct = Math.max(0, Math.min(100, prob * 100));
                  const isTop = ai.predicted_class === code;
                  return (
                    <div
                      key={code}
                      style={{
                        display: "grid",
                        gridTemplateColumns: "165px 1fr 58px",
                        alignItems: "center",
                        gap: 8,
                        fontSize: 12.5,
                      }}
                    >
                      <span style={{ fontWeight: isTop ? 700 : 500 }}>
                        <code>{code}</code> · {label}
                      </span>
                      <div
                        style={{
                          height: 9,
                          borderRadius: 999,
                          background: "var(--surface-muted, #e2e8f0)",
                          overflow: "hidden",
                        }}
                      >
                        <div
                          style={{
                            width: `${pct.toFixed(1)}%`,
                            height: "100%",
                            background: isTop ? "var(--accent, #2563eb)" : "#64748b",
                          }}
                        />
                      </div>
                      <span style={{ textAlign: "right", fontWeight: 600 }}>{pct.toFixed(1)}%</span>
                    </div>
                  );
                })}
              </div>

              <div style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
                {ai.has_explanation ? (
                  <div>
                    <strong>Grad-CAM Attribution:</strong> Target {ai.explanation_target_class} · Peak{" "}
                    {ai.peak_activation_time_s}s · Top leads:{" "}
                    {ai.top_activating_leads
                      ?.map((item) => `${item.lead} (${item.energy_score})`)
                      .join(", ")}
                  </div>
                ) : (
                  <div>No Grad-CAM explanation attached to this report.</div>
                )}
              </div>
            </div>
          ) : (
            <div style={{ fontSize: 13, color: "var(--text-secondary)" }}>
              No persisted AI analysis summary linked to this report.
            </div>
          )}
        </SectionCard>

        {/* Section 2: Physician Clinical Interpretation (Doctor-Authored) */}
        <SectionCard
          title="2. Physician Clinical Interpretation (Doctor-Authored)"
          subtitle={
            isFinalized
              ? "Finalized and locked — immutable clinical record"
              : "Document your independent clinical interpretation, recommendations, and review attestation"
          }
        >
          {isFinalized && (
            <div
              style={{
                marginBottom: 14,
                padding: "10px 12px",
                borderRadius: "var(--radius-md)",
                border: "1px solid #93c5fd",
                background: "#eff6ff",
                color: "#1e3a8a",
                fontSize: 12.5,
                display: "flex",
                alignItems: "center",
                gap: 8,
              }}
            >
              <Lock size={14} />
              <span>
                Finalized by <strong>{report.finalized_by_doctor_name || report.finalized_by_doctor_id}</strong>{" "}
                on {new Date(report.finalized_at_utc).toLocaleString()}.
                {report.pdf_checksum_sha256 && ` PDF SHA-256: ${report.pdf_checksum_sha256.slice(0, 16)}...`}
              </span>
            </div>
          )}

          <div className="auth-stack">
            <div className="auth-field">
              <label htmlFor="report-scope">Report Scope</label>
              <select
                id="report-scope"
                className="select-input"
                value={reportScope}
                disabled={isFinalized || saving || finalizing}
                onChange={(e) => setReportScope(e.target.value)}
              >
                <option value="full_explainable">Full Explainable (with Grad-CAM summary)</option>
                <option value="summary">Summary Only</option>
              </select>
            </div>

            <div className="auth-field">
              <label htmlFor="clinical-interpretation">
                Clinical Interpretation (Required for Review &amp; Finalization)
              </label>
              <textarea
                id="clinical-interpretation"
                rows={4}
                className="select-input"
                value={clinicalInterpretation}
                disabled={isFinalized || saving || finalizing}
                placeholder="Enter your clinical ECG interpretation..."
                onChange={(e) => setClinicalInterpretation(e.target.value)}
              />
            </div>

            <div className="auth-field">
              <label htmlFor="report-recommendations">Recommendations</label>
              <textarea
                id="report-recommendations"
                rows={3}
                className="select-input"
                value={recommendations}
                disabled={isFinalized || saving || finalizing}
                placeholder="Follow-up or clinical correlation recommendations..."
                onChange={(e) => setRecommendations(e.target.value)}
              />
            </div>

            <div className="auth-field">
              <label htmlFor="report-doctor-notes">Doctor Notes</label>
              <textarea
                id="report-doctor-notes"
                rows={2}
                className="select-input"
                value={doctorNotes}
                disabled={isFinalized || saving || finalizing}
                placeholder="Additional clinician notes..."
                onChange={(e) => setDoctorNotes(e.target.value)}
              />
            </div>

            {!isFinalized && (
              <>
                {isReviewed && (
                  <div style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
                    Reviewed by{" "}
                    <strong>{report.reviewed_by_doctor_name || report.reviewed_by_doctor_id}</strong> on{" "}
                    {new Date(report.reviewed_at_utc).toLocaleString()}. Editing content without
                    re-attesting returns this report to <code>DRAFT</code>.
                  </div>
                )}

                {!isReviewed && (
                  <label
                    style={{
                      display: "flex",
                      alignItems: "flex-start",
                      gap: 8,
                      fontSize: 12.5,
                      cursor: "pointer",
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={reviewAttestation}
                      disabled={saving || finalizing}
                      onChange={(e) => setReviewAttestation(e.target.checked)}
                    />
                    <span>
                      I attest that I have independently reviewed the ECG tracing, AI decision-support
                      output, and documented my own clinical interpretation above.
                    </span>
                  </label>
                )}

                <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
                  <button
                    type="button"
                    className="btn btn-outline"
                    disabled={saving || finalizing}
                    onClick={() => handleSave({ markReviewed: false })}
                  >
                    <Save size={14} />
                    {saving ? "Saving..." : isReviewed ? "Save Changes" : "Save Draft"}
                  </button>

                  {!isReviewed && (
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={saving || finalizing || !reviewAttestation || !clinicalInterpretation.trim()}
                      onClick={() => handleSave({ markReviewed: true })}
                    >
                      <FileCheck2 size={14} />
                      Mark Reviewed
                    </button>
                  )}

                  {isReviewed && !confirmFinalize && (
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={saving || finalizing}
                      onClick={() => setConfirmFinalize(true)}
                    >
                      <Lock size={14} />
                      Finalize &amp; Generate PDF
                    </button>
                  )}
                </div>

                {isReviewed && confirmFinalize && (
                  <div
                    style={{
                      padding: "12px 14px",
                      borderRadius: "var(--radius-md)",
                      border: "1px solid #93c5fd",
                      background: "#eff6ff",
                      fontSize: 13,
                    }}
                  >
                    <div style={{ fontWeight: 700, marginBottom: 6 }}>
                      Confirm Permanent Report Finalization
                    </div>
                    <div style={{ marginBottom: 10 }}>
                      Finalizing locks this clinical interpretation permanently and generates the
                      official PDF in private storage. This action cannot be undone.
                    </div>
                    <div style={{ display: "flex", gap: 8 }}>
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        disabled={finalizing}
                        onClick={handleFinalize}
                      >
                        {finalizing ? "Finalizing & Generating PDF..." : "Confirm Finalize"}
                      </button>
                      <button
                        type="button"
                        className="btn btn-outline btn-sm"
                        disabled={finalizing}
                        onClick={() => setConfirmFinalize(false)}
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        </SectionCard>
      </div>

      {isFinalized && (
        <div style={{ marginTop: 18 }}>
          <SectionCard
            title="Share Finalized Report with Doctor"
            subtitle="Encrypted immutable snapshot sharing — only FINALIZED reports can be shared"
          >
            {shareError && (
              <div style={{ marginBottom: 12 }}>
                <ErrorState title="Share Action Failed" description={shareError} />
              </div>
            )}

            {shareSuccess && (
              <div
                style={{
                  marginBottom: 12,
                  padding: "10px 12px",
                  borderRadius: "var(--radius-md)",
                  border: "1px solid var(--status-normal-border)",
                  background: "var(--status-normal-bg)",
                  color: "var(--status-normal-text)",
                  fontSize: 13,
                  display: "flex",
                  alignItems: "center",
                  gap: 6,
                }}
              >
                <CheckCircle2 size={14} />
                {shareSuccess}
              </div>
            )}

            <form onSubmit={handleCreateShare} className="auth-stack" style={{ marginBottom: 18 }}>
              <div className="two-col-grid">
                <div className="auth-field">
                  <label htmlFor="share-recipient-email">Recipient Doctor Email</label>
                  <input
                    id="share-recipient-email"
                    type="email"
                    className="select-input"
                    placeholder="colleague@clinic.org"
                    value={recipientEmail}
                    disabled={sharing}
                    onChange={(e) => {
                      setRecipientEmail(e.target.value);
                      setShareIdempotencyKey(createIdempotencyKey());
                    }}
                    required
                  />
                </div>

                <div className="auth-field">
                  <label htmlFor="share-expiration">Access Expiration</label>
                  <select
                    id="share-expiration"
                    className="select-input"
                    value={expiresInHours}
                    disabled={sharing}
                    onChange={(e) => {
                      setExpiresInHours(e.target.value);
                      setShareIdempotencyKey(createIdempotencyKey());
                    }}
                  >
                    <option value="1">1 Hour</option>
                    <option value="24">24 Hours</option>
                    <option value="72">72 Hours (3 Days)</option>
                    <option value="168">7 Days</option>
                    <option value="720">30 Days</option>
                    <option value="none">No Expiration</option>
                  </select>
                </div>
              </div>

              <div className="auth-field">
                <label htmlFor="share-note">Optional Referral Note</label>
                <textarea
                  id="share-note"
                  rows={2}
                  maxLength={1000}
                  className="select-input"
                  placeholder="Optional clinical context for the consulting doctor..."
                  value={shareNote}
                  disabled={sharing}
                  onChange={(e) => {
                    setShareNote(e.target.value);
                    setShareIdempotencyKey(createIdempotencyKey());
                  }}
                />
              </div>

              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
                <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13, cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={includePdf}
                    disabled={sharing}
                    onChange={(e) => {
                      setIncludePdf(e.target.checked);
                      setShareIdempotencyKey(createIdempotencyKey());
                    }}
                  />
                  <span>Include encrypted finalized PDF snapshot</span>
                </label>

                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={sharing || !recipientEmail.trim()}
                >
                  <Send size={14} />
                  {sharing ? "Encrypting & Sharing..." : "Share Finalized Report"}
                </button>
              </div>
            </form>

            <h4 style={{ margin: "0 0 10px", fontSize: 14 }}>
              Existing Report Shares ({reportShares.length})
            </h4>
            {loadingShares ? (
              <LoadingState message="Loading report shares..." />
            ) : reportShares.length === 0 ? (
              <EmptyState
                icon={Send}
                title="Not Shared Yet"
                description="Use the form above to share this finalized report with another registered doctor."
              />
            ) : (
              <div style={{ overflowX: "auto" }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Share ID</th>
                      <th>Recipient</th>
                      <th>Status</th>
                      <th>Expires</th>
                      <th>Acknowledged</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {reportShares.map((s) => {
                      const canRevoke = s.status === "sent" || s.status === "acknowledged";
                      return (
                        <tr key={s.share_id}>
                          <td><code>{s.share_id}</code></td>
                          <td>
                            <div style={{ fontWeight: 600 }}>{s.recipient_name || "Doctor"}</div>
                            <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                              {s.recipient_email}
                            </div>
                          </td>
                          <td>
                            <span
                              className={`status-pill ${
                                s.status === "acknowledged" || s.status === "sent" ? "ok" : "pending"
                              }`}
                            >
                              {s.status}
                            </span>
                          </td>
                          <td style={{ fontSize: 12 }}>
                            {s.expires_at_utc ? new Date(s.expires_at_utc).toLocaleString() : "No expiration"}
                          </td>
                          <td style={{ fontSize: 12 }}>
                            {s.acknowledged_at_utc
                              ? new Date(s.acknowledged_at_utc).toLocaleString()
                              : "Pending"}
                          </td>
                          <td>
                            {canRevoke ? (
                              <button
                                type="button"
                                className="btn btn-outline btn-sm"
                                disabled={revokingShareId === s.share_id}
                                onClick={() => handleRevokeShare(s)}
                              >
                                <ShieldOff size={13} />
                                {revokingShareId === s.share_id ? "Revoking..." : "Revoke Access"}
                              </button>
                            ) : (
                              <span style={{ fontSize: 12, color: "var(--text-secondary)" }}>—</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </SectionCard>
        </div>
      )}
    </div>
  );
}
