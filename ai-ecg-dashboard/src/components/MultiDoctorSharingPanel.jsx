import { useState, useEffect, useCallback } from "react";
import {
  Send,
  Inbox,
  History,
  ShieldCheck,
  Unlock,
  CheckCircle2,
  RefreshCw,
  LogOut,
  FileCheck2,
  ClipboardList,
} from "lucide-react";
import { api } from "../services/api";
import SectionCard from "./ui/SectionCard";
import { EmptyState, ErrorState } from "./ui/StateFeedback";

export default function MultiDoctorSharingPanel({
  backendOnline,
  currentDoctor,
  onLogout,
  activeRecord,
  predictionResult,
  explainResult,
  reportType,
  canTransmit,
  createReportPayload,
  onNavigate,
}) {
  const [activeTab, setActiveTab] = useState("send"); // "send" | "inbox" | "sent" | "audit"
  const [doctors, setDoctors] = useState([]);
  const [recipientId, setRecipientId] = useState("");
  const [inbox, setInbox] = useState([]);
  const [sentList, setSentList] = useState([]);
  const [auditEvents, setAuditEvents] = useState([]);

  const [loadingLists, setLoadingLists] = useState(false);
  const [sending, setSending] = useState(false);
  const [sendReceipt, setSendReceipt] = useState(null);
  const [panelError, setPanelError] = useState(null);

  const [decryptingId, setDecryptingId] = useState(null);
  const [acknowledgingId, setAcknowledgingId] = useState(null);
  const [decryptedItem, setDecryptedItem] = useState(null);

  const loadSharingData = useCallback(async () => {
    if (!backendOnline || !currentDoctor) return;
    setLoadingLists(true);
    setPanelError(null);
    try {
      const [docsRes, inboxRes, sentRes, auditRes] = await Promise.all([
        api.getDoctors(),
        api.getInbox(),
        api.getSentReports(),
        api.getAuditEvents(),
      ]);
      setDoctors(docsRes);
      setRecipientId((prev) => {
        if (prev && docsRes.some((d) => d.id === prev)) return prev;
        const other = docsRes.find((d) => d.id !== currentDoctor.id);
        return other ? other.id : docsRes[0]?.id || "";
      });
      setInbox(inboxRes);
      setSentList(sentRes);
      setAuditEvents(auditRes);
    } catch (err) {
      setPanelError(err.message);
    } finally {
      setLoadingLists(false);
    }
  }, [backendOnline, currentDoctor]);

  useEffect(() => {
    const timerId = setTimeout(() => {
      loadSharingData();
    }, 0);
    return () => clearTimeout(timerId);
  }, [loadSharingData]);

  if (!currentDoctor) {
    return (
      <SectionCard title="Doctor Sign In Required" subtitle="Authenticate to share or decrypt reports">
        <EmptyState
          icon={ShieldCheck}
          title="Sign In Required"
          description="Please sign in from the login page to send or decrypt doctor-to-doctor reports."
        />
      </SectionCard>
    );
  }

  const handleSendToDoctor = async () => {
    if (!canTransmit || !recipientId) return;
    setSending(true);
    setPanelError(null);
    setSendReceipt(null);

    try {
      const reportPayload = createReportPayload({
        activeRecord,
        predictionResult,
        explainResult,
        reportType,
        isPreview: false,
      });
      const receipt = await api.sendSharedReport({
        recipient_doctor_id: recipientId,
        report: reportPayload,
      });
      setSendReceipt(receipt);
      await loadSharingData();
    } catch (err) {
      setPanelError(err.message);
    } finally {
      setSending(false);
    }
  };

  const handleDecryptInboxItem = async (reportId) => {
    setDecryptingId(reportId);
    setPanelError(null);
    try {
      const res = await api.decryptSharedReport(reportId);
      setDecryptedItem(res);
      await loadSharingData();
    } catch (err) {
      setPanelError(err.message);
    } finally {
      setDecryptingId(null);
    }
  };

  const handleAcknowledgeItem = async (reportId) => {
    setAcknowledgingId(reportId);
    setPanelError(null);
    try {
      await api.acknowledgeSharedReport(reportId);
      await loadSharingData();
      if (decryptedItem?.metadata?.report_id === reportId) {
        setDecryptedItem((prev) =>
          prev
            ? {
                ...prev,
                metadata: { ...prev.metadata, status: "acknowledged" },
              }
            : null
        );
      }
    } catch (err) {
      setPanelError(err.message);
    } finally {
      setAcknowledgingId(null);
    }
  };

  return (
    <SectionCard
      title="Doctor-to-Doctor Encrypted Report Sharing"
      subtitle={`Signed in as ${currentDoctor.full_name} (${currentDoctor.email}) · Server-mediated AES-256-GCM + SQLite`}
      action={
        <div className="btn-row">
          <button
            type="button"
            className="btn btn-outline btn-sm"
            onClick={loadSharingData}
            disabled={loadingLists || !backendOnline}
          >
            <RefreshCw size={13} />
            Refresh
          </button>
          <button type="button" className="btn btn-outline btn-sm" onClick={onLogout}>
            <LogOut size={13} />
            Logout
          </button>
        </div>
      }
    >
      <div className="seg-toggle" style={{ marginBottom: 16, flexWrap: "wrap" }}>
        <button
          type="button"
          className={activeTab === "send" ? "active" : ""}
          onClick={() => setActiveTab("send")}
        >
          <Send size={13} style={{ marginRight: 5, verticalAlign: "-2px" }} />
          Send Report
        </button>
        <button
          type="button"
          className={activeTab === "inbox" ? "active" : ""}
          onClick={() => setActiveTab("inbox")}
        >
          <Inbox size={13} style={{ marginRight: 5, verticalAlign: "-2px" }} />
          Recipient Inbox ({inbox.length})
        </button>
        <button
          type="button"
          className={activeTab === "sent" ? "active" : ""}
          onClick={() => setActiveTab("sent")}
        >
          <History size={13} style={{ marginRight: 5, verticalAlign: "-2px" }} />
          Sent History ({sentList.length})
        </button>
        <button
          type="button"
          className={activeTab === "audit" ? "active" : ""}
          onClick={() => setActiveTab("audit")}
        >
          <ClipboardList size={13} style={{ marginRight: 5, verticalAlign: "-2px" }} />
          Audit Trail ({auditEvents.length})
        </button>
      </div>

      {panelError && (
        <div style={{ marginBottom: 14 }}>
          <ErrorState title="Sharing Operation Failed" message={panelError} />
        </div>
      )}

      {activeTab === "send" && (
        <div>
          {!canTransmit ? (
            <EmptyState
              icon={FileCheck2}
              title="Analyze an ECG Before Sending"
              description={
                reportType === "full"
                  ? "Run AI Prediction and Generate Grad-CAM in ECG Analysis first (or switch to Summary scope below)."
                  : "Run AI Prediction in ECG Analysis first to send a structured report."
              }
              action={
                <button className="btn btn-primary btn-sm" onClick={() => onNavigate("analysis")}>
                  Go to ECG Analysis
                </button>
              }
            />
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div style={{ display: "flex", gap: 12, alignItems: "flex-end", flexWrap: "wrap" }}>
                <div style={{ flex: "1 1 260px" }}>
                  <label
                    htmlFor="recipient-select"
                    style={{ display: "block", fontSize: 12, fontWeight: 600, color: "var(--text-secondary)", marginBottom: 6 }}
                  >
                    Select Recipient Doctor
                  </label>
                  <select
                    id="recipient-select"
                    className="select-input"
                    style={{ width: "100%" }}
                    value={recipientId}
                    onChange={(e) => setRecipientId(e.target.value)}
                  >
                    {doctors.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.full_name} ({d.email})
                        {d.specialty ? ` — ${d.specialty}` : ""}
                        {d.id === currentDoctor.id ? " [You]" : ""}
                      </option>
                    ))}
                  </select>
                </div>

                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={handleSendToDoctor}
                  disabled={sending || !recipientId}
                >
                  <Send size={15} />
                  {sending ? "Encrypting & Sending..." : "Encrypt & Send to Recipient"}
                </button>
              </div>

              {sendReceipt && (
                <div
                  style={{
                    padding: "12px 14px",
                    borderRadius: "var(--radius-md)",
                    border: "1px solid var(--status-normal-border)",
                    background: "var(--status-normal-bg)",
                    fontSize: 13,
                  }}
                >
                  <div style={{ fontWeight: 700, color: "var(--status-normal-text)", display: "flex", alignItems: "center", gap: 6 }}>
                    <CheckCircle2 size={15} />
                    Encrypted Report Persisted &amp; Delivered to Recipient Inbox
                  </div>
                  <div style={{ marginTop: 6, color: "var(--text-secondary)", fontSize: 12 }}>
                    Report ID: <code>{sendReceipt.report_id}</code> · Recipient:{" "}
                    <strong>{sendReceipt.recipient_name}</strong> · Status:{" "}
                    <strong>{sendReceipt.status}</strong>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {activeTab === "inbox" && (
        <div>
          {inbox.length === 0 ? (
            <EmptyState
              icon={Inbox}
              title="Recipient Inbox Empty"
              description="Encrypted ECG reports addressed to your account will appear here."
            />
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Record</th>
                    <th>From</th>
                    <th>Scope</th>
                    <th>Target</th>
                    <th>Status</th>
                    <th>Sent (UTC)</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {inbox.map((item) => (
                    <tr key={item.report_id}>
                      <td style={{ fontWeight: 700 }}>{item.record_id}</td>
                      <td>
                        <div>{item.sender_name}</div>
                        <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>{item.sender_email}</div>
                      </td>
                      <td><code>{item.payload_type}</code></td>
                      <td>{item.target_class}</td>
                      <td>
                        <span className={`status-pill ${item.status === "acknowledged" ? "ok" : "pending"}`}>
                          {item.status}
                        </span>
                      </td>
                      <td style={{ fontSize: 12 }}>{new Date(item.sent_at_utc).toLocaleString()}</td>
                      <td>
                        <div className="btn-row">
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            onClick={() => handleDecryptInboxItem(item.report_id)}
                            disabled={decryptingId === item.report_id}
                          >
                            <Unlock size={13} />
                            {decryptingId === item.report_id ? "Verifying..." : "Verify & Decrypt"}
                          </button>
                          {item.status !== "acknowledged" && (
                            <button
                              type="button"
                              className="btn btn-outline btn-sm"
                              onClick={() => handleAcknowledgeItem(item.report_id)}
                              disabled={acknowledgingId === item.report_id}
                            >
                              <CheckCircle2 size={13} />
                              {acknowledgingId === item.report_id ? "Saving..." : "Acknowledge Receipt"}
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {decryptedItem && (
            <div
              style={{
                marginTop: 16,
                padding: 16,
                borderRadius: "var(--radius-md)",
                border: "1px solid var(--teal-primary)",
                background: "#F8FAFC",
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap", marginBottom: 10 }}>
                <div style={{ fontWeight: 700, color: "var(--navy-primary)", display: "flex", alignItems: "center", gap: 6 }}>
                  <ShieldCheck size={16} color="var(--teal-primary)" />
                  Verified &amp; Decrypted Report — {decryptedItem.metadata.record_id}
                </div>
                <span className="status-pill ok">
                  AEAD + Semantic AAD + Recipient Auth Verified
                </span>
              </div>
              <pre
                style={{
                  margin: 0,
                  maxHeight: 260,
                  overflow: "auto",
                  fontSize: 12,
                  background: "#0F172A",
                  color: "#E2E8F0",
                  padding: 12,
                  borderRadius: "var(--radius-sm)",
                }}
              >
                {JSON.stringify(decryptedItem.report, null, 2)}
              </pre>
            </div>
          )}
        </div>
      )}

      {activeTab === "sent" && (
        <div>
          {sentList.length === 0 ? (
            <EmptyState
              icon={History}
              title="No Sent Reports Yet"
              description="Reports you encrypt and send to colleague doctors will appear here with delivery and acknowledgment status."
            />
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Record</th>
                    <th>Recipient</th>
                    <th>Scope</th>
                    <th>Target</th>
                    <th>Delivery Status</th>
                    <th>Sent (UTC)</th>
                    <th>Acknowledged (UTC)</th>
                  </tr>
                </thead>
                <tbody>
                  {sentList.map((item) => (
                    <tr key={item.report_id}>
                      <td style={{ fontWeight: 700 }}>{item.record_id}</td>
                      <td>
                        <div>{item.recipient_name}</div>
                        <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>{item.recipient_email}</div>
                      </td>
                      <td><code>{item.payload_type}</code></td>
                      <td>{item.target_class}</td>
                      <td>
                        <span className={`status-pill ${item.status === "acknowledged" ? "ok" : "pending"}`}>
                          {item.status}
                        </span>
                      </td>
                      <td style={{ fontSize: 12 }}>{new Date(item.sent_at_utc).toLocaleString()}</td>
                      <td style={{ fontSize: 12 }}>
                        {item.acknowledged_at_utc
                          ? new Date(item.acknowledged_at_utc).toLocaleString()
                          : "Pending"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {activeTab === "audit" && (
        <div>
          {auditEvents.length === 0 ? (
            <EmptyState
              icon={ClipboardList}
              title="No Audit Events"
              description="Security and sharing events appear here without storing decrypted medical content."
            />
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Event</th>
                    <th>Report ID</th>
                    <th>Detail</th>
                    <th>Timestamp (UTC)</th>
                  </tr>
                </thead>
                <tbody>
                  {auditEvents.map((ev) => (
                    <tr key={ev.id}>
                      <td><code>{ev.event_type}</code></td>
                      <td style={{ fontSize: 12 }}><code>{ev.report_id || "—"}</code></td>
                      <td style={{ fontSize: 12.5 }}>{ev.detail || "—"}</td>
                      <td style={{ fontSize: 12 }}>{new Date(ev.created_at_utc).toLocaleString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </SectionCard>
  );
}
