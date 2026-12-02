import { useState, useEffect, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import {
  CheckCircle2,
  Download,
  Eye,
  Inbox,
  Info,
  RefreshCw,
  Send,
  ShieldCheck,
  ShieldOff,
} from "lucide-react";
import { api } from "../services/api";
import PageHeader from "./ui/PageHeader";
import SectionCard from "./ui/SectionCard";
import { EmptyState, ErrorState, LoadingState } from "./ui/StateFeedback";

const PROBABILITY_CLASSES = [
  { code: "NORM", label: "Normal ECG" },
  { code: "MI", label: "Myocardial Infarction" },
  { code: "STTC", label: "ST/T-wave Change" },
  { code: "CD", label: "Conduction Disturbance" },
  { code: "HYP", label: "Hypertrophy" },
];

export default function SharedReportsView({ initialTab = "inbox", currentDoctor }) {
  const navigate = useNavigate();
  const activeTab = initialTab;
  const [inbox, setInbox] = useState([]);
  const [sent, setSent] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [statusMsg, setStatusMsg] = useState(null);

  const [openingId, setOpeningId] = useState(null);
  const [downloadingId, setDownloadingId] = useState(null);
  const [acknowledgingId, setAcknowledgingId] = useState(null);
  const [revokingId, setRevokingId] = useState(null);
  const [openedPayload, setOpenedPayload] = useState(null);

  const loadShares = useCallback(async ({ preserveError = false } = {}) => {
    if (!currentDoctor) return;
    setLoading(true);
    if (!preserveError) {
      setError(null);
    }
    try {
      const [inboxData, sentData] = await Promise.all([
        api.getShareInbox(),
        api.getSentShares(),
      ]);
      setInbox(inboxData);
      setSent(sentData);
    } catch (err) {
      if (!preserveError) {
        setError(err.message);
      }
    } finally {
      setLoading(false);
    }
  }, [currentDoctor]);

  useEffect(() => {
    const t = setTimeout(() => {
      loadShares();
    }, 0);
    return () => clearTimeout(t);
  }, [loadShares]);

  const handleOpenShare = async (share) => {
    setOpeningId(share.share_id);
    setError(null);
    setStatusMsg(null);
    try {
      const res = await api.openShare(share.share_id);
      setOpenedPayload(res);
      await loadShares();
    } catch (err) {
      setOpenedPayload(null);
      setError(err.message);
      if (err.status === 403 || err.status === 410 || err.status === 409) {
        await loadShares({ preserveError: true });
      }
    } finally {
      setOpeningId(null);
    }
  };

  const handleDownloadPdf = async (share) => {
    setDownloadingId(share.share_id);
    setError(null);
    try {
      await api.downloadSharePdf(share.share_id);
    } catch (err) {
      setError(err.message);
      if (err.status === 403 || err.status === 410) {
        await loadShares({ preserveError: true });
      }
    } finally {
      setDownloadingId(null);
    }
  };

  const handleAcknowledge = async (share) => {
    setAcknowledgingId(share.share_id);
    setError(null);
    setStatusMsg(null);
    try {
      await api.acknowledgeShare(share.share_id);
      setStatusMsg(`Acknowledged share ${share.share_id}.`);
      await loadShares();
    } catch (err) {
      setError(err.message);
      if (err.status === 403 || err.status === 409 || err.status === 410) {
        await loadShares({ preserveError: true });
      }
    } finally {
      setAcknowledgingId(null);
    }
  };

  const handleRevoke = async (share) => {
    setRevokingId(share.share_id);
    setError(null);
    setStatusMsg(null);
    try {
      await api.revokeShare(share.share_id, share.version);
      setStatusMsg(`Revoked share ${share.share_id}.`);
      await loadShares();
    } catch (err) {
      setError(err.message);
      if (err.status === 409) {
        await loadShares({ preserveError: true });
      }
    } finally {
      setRevokingId(null);
    }
  };

  const switchTab = (tab) => {
    setError(null);
    setStatusMsg(null);
    navigate(tab === "sent" ? "/sent-reports" : "/shared-with-me");
  };

  const ai = openedPayload?.snapshot?.ai_analysis_summary;
  const clin = openedPayload?.snapshot?.clinician_review;

  return (
    <div>
      <PageHeader
        title={activeTab === "sent" ? "Sent Finalized Reports" : "Shared With Me"}
        description="Encrypted doctor-to-doctor finalized ECG report sharing with per-share envelope keys"
        actions={
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="btn btn-outline btn-sm" onClick={loadShares} disabled={loading}>
              <RefreshCw size={13} />
              Refresh
            </button>
            <button
              type="button"
              className="btn btn-outline btn-sm"
              onClick={() => navigate("/security-audit")}
            >
              <ShieldCheck size={13} />
              Legacy Research Transmission &amp; Audit
            </button>
          </div>
        }
      />

      <div className="chart-pills" style={{ marginBottom: 16 }}>
        <button
          type="button"
          className={`pill-btn ${activeTab === "inbox" ? "active" : ""}`}
          onClick={() => switchTab("inbox")}
        >
          <Inbox size={13} style={{ marginRight: 5 }} />
          Shared With Me ({inbox.length})
        </button>
        <button
          type="button"
          className={`pill-btn ${activeTab === "sent" ? "active" : ""}`}
          onClick={() => switchTab("sent")}
        >
          <Send size={13} style={{ marginRight: 5 }} />
          Sent Reports ({sent.length})
        </button>
      </div>

      {error && (
        <div style={{ marginBottom: 16 }}>
          <ErrorState title="Sharing Request Failed" description={error} />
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

      {loading ? (
        <LoadingState message="Loading encrypted shares..." />
      ) : activeTab === "inbox" ? (
        <SectionCard
          title={`Incoming Shared Reports (${inbox.length})`}
          subtitle="Verify cryptographic authenticity, inspect the immutable report snapshot, or download the finalized PDF"
        >
          {inbox.length === 0 ? (
            <EmptyState
              icon={Inbox}
              title="No Incoming Shared Reports"
              description="Finalized reports shared with you by consulting doctors will appear here."
            />
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Share ID</th>
                    <th>Sender</th>
                    <th>Report ID</th>
                    <th>Status</th>
                    <th>Sent (UTC)</th>
                    <th>Expires</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {inbox.map((s) => {
                    const isActive = s.status === "sent" || s.status === "acknowledged";
                    return (
                      <tr key={s.share_id}>
                        <td><code>{s.share_id}</code></td>
                        <td>
                          <div style={{ fontWeight: 600 }}>{s.sender_name || "Doctor"}</div>
                          <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                            {s.sender_email}
                          </div>
                        </td>
                        <td><code>{s.medical_report_id || "—"}</code></td>
                        <td>
                          <span className={`status-pill ${isActive ? "ok" : "pending"}`}>
                            {s.status}
                          </span>
                        </td>
                        <td style={{ fontSize: 12 }}>{new Date(s.sent_at_utc).toLocaleString()}</td>
                        <td style={{ fontSize: 12 }}>
                          {s.expires_at_utc ? new Date(s.expires_at_utc).toLocaleString() : "No expiration"}
                        </td>
                        <td>
                          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                            <button
                              type="button"
                              className="btn btn-primary btn-sm"
                              disabled={!isActive || openingId === s.share_id}
                              onClick={() => handleOpenShare(s)}
                            >
                              <Eye size={13} />
                              {openingId === s.share_id ? "Opening..." : "Open Report"}
                            </button>
                            {s.include_pdf && (
                              <button
                                type="button"
                                className="btn btn-outline btn-sm"
                                disabled={!isActive || downloadingId === s.share_id}
                                onClick={() => handleDownloadPdf(s)}
                              >
                                <Download size={13} />
                                {downloadingId === s.share_id ? "Downloading..." : "Download PDF"}
                              </button>
                            )}
                            {s.status === "sent" && (
                              <button
                                type="button"
                                className="btn btn-outline btn-sm"
                                disabled={acknowledgingId === s.share_id}
                                onClick={() => handleAcknowledge(s)}
                              >
                                <CheckCircle2 size={13} />
                                {acknowledgingId === s.share_id ? "Saving..." : "Acknowledge"}
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </SectionCard>
      ) : (
        <SectionCard
          title={`Sent Shared Reports (${sent.length})`}
          subtitle="Track recipient acknowledgments, expiration windows, and revoke access at any time"
        >
          {sent.length === 0 ? (
            <EmptyState
              icon={Send}
              title="No Sent Shares Yet"
              description="Open any finalized medical report on a patient profile to share it securely with another doctor."
            />
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Share ID</th>
                    <th>Recipient</th>
                    <th>Report ID</th>
                    <th>Status</th>
                    <th>Sent (UTC)</th>
                    <th>Expires</th>
                    <th>Acknowledged</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {sent.map((s) => {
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
                        <td><code>{s.medical_report_id || "—"}</code></td>
                        <td>
                          <span className={`status-pill ${canRevoke ? "ok" : "pending"}`}>
                            {s.status}
                          </span>
                        </td>
                        <td style={{ fontSize: 12 }}>{new Date(s.sent_at_utc).toLocaleString()}</td>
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
                              disabled={revokingId === s.share_id}
                              onClick={() => handleRevoke(s)}
                            >
                              <ShieldOff size={13} />
                              {revokingId === s.share_id ? "Revoking..." : "Revoke Access"}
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
      )}

      {openedPayload && activeTab === "inbox" && (
        <div style={{ marginTop: 18 }}>
          <SectionCard
            title={`Decrypted Immutable Report Snapshot · ${openedPayload.share.share_id}`}
            subtitle={`Sender: ${openedPayload.share.sender_name || openedPayload.share.sender_email} · Patient Code: ${openedPayload.snapshot?.patient?.patient_code || "—"} · Study: ${openedPayload.snapshot?.study?.record_label || "—"}`}
            actions={
              openedPayload.share.include_pdf && (
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={downloadingId === openedPayload.share.share_id}
                  onClick={() => handleDownloadPdf(openedPayload.share)}
                >
                  <Download size={13} />
                  Download Shared PDF
                </button>
              )
            }
          >
            {openedPayload.share.share_note && (
              <div
                style={{
                  marginBottom: 14,
                  padding: "10px 12px",
                  borderRadius: "var(--radius-md)",
                  border: "1px solid #cbd5e1",
                  background: "#f8fafc",
                  fontSize: 13,
                }}
              >
                <strong>Referral Note:</strong> {openedPayload.share.share_note}
              </div>
            )}

            <div className="two-col-grid">
              <div>
                <h4 style={{ margin: "0 0 8px", fontSize: 14 }}>
                  AI Research / Decision-Support Output (Read-Only)
                </h4>
                {ai ? (
                  <>
                    <div
                      style={{
                        marginBottom: 10,
                        padding: "8px 10px",
                        borderRadius: "var(--radius-md)",
                        border: "1px solid #fcd34d",
                        background: "#fef3c7",
                        color: "#92400e",
                        fontSize: 12,
                        display: "flex",
                        gap: 6,
                      }}
                    >
                      <Info size={14} style={{ flexShrink: 0, marginTop: 1 }} />
                      <span>{ai.disclaimer}</span>
                    </div>
                    <div style={{ fontSize: 13, marginBottom: 8 }}>
                      Highest Calibrated Class: <strong>{ai.predicted_class || "—"}</strong> (
                      {ai.model_name} · {ai.model_version})
                    </div>
                    <div style={{ display: "grid", gap: 6 }}>
                      {PROBABILITY_CLASSES.map(({ code, label }) => {
                        const prob = Number(ai.probabilities?.[code] ?? 0);
                        return (
                          <div
                            key={code}
                            style={{
                              display: "flex",
                              justifyContent: "space-between",
                              fontSize: 12.5,
                              borderBottom: "1px solid #e2e8f0",
                              paddingBottom: 3,
                            }}
                          >
                            <span>
                              <code>{code}</code> · {label}
                            </span>
                            <strong>{(prob * 100).toFixed(1)}%</strong>
                          </div>
                        );
                      })}
                    </div>
                  </>
                ) : (
                  <p style={{ fontSize: 13, color: "var(--text-secondary)" }}>
                    No AI summary in snapshot.
                  </p>
                )}
              </div>

              <div>
                <h4 style={{ margin: "0 0 8px", fontSize: 14 }}>
                  Physician Clinical Interpretation (Doctor-Authored, Read-Only)
                </h4>
                <div style={{ display: "grid", gap: 10, fontSize: 13 }}>
                  <div>
                    <div style={{ fontWeight: 600 }}>Clinical Interpretation</div>
                    <div>{clin?.clinical_interpretation || "—"}</div>
                  </div>
                  <div>
                    <div style={{ fontWeight: 600 }}>Recommendations</div>
                    <div>{clin?.recommendations || "None recorded"}</div>
                  </div>
                  <div>
                    <div style={{ fontWeight: 600 }}>Doctor Notes</div>
                    <div>{clin?.doctor_notes || "None recorded"}</div>
                  </div>
                  <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                    Reviewed by {clin?.reviewed_by_doctor_name || "—"} · Finalized by{" "}
                    {clin?.finalized_by_doctor_name || "—"}
                  </div>
                </div>
              </div>
            </div>
          </SectionCard>
        </div>
      )}
    </div>
  );
}
