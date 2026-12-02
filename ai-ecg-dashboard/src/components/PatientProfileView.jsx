import { useState, useEffect, useCallback, useRef } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Archive,
  Save,
  CheckCircle2,
  FolderHeart,
  Upload,
  Download,
  FileText,
  Activity,
  BrainCircuit,
  History,
  Eye,
  Info,
  FileCheck2,
} from "lucide-react";
import { api } from "../services/api";
import RealECGChart from "./RealECGChart";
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

export default function PatientProfileView() {
  const { patientId } = useParams();
  const navigate = useNavigate();

  const [patient, setPatient] = useState(null);
  const [clinicRole, setClinicRole] = useState(null);
  const [studies, setStudies] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [statusMsg, setStatusMsg] = useState(null);

  const [fullName, setFullName] = useState("");
  const [dob, setDob] = useState("");
  const [sex, setSex] = useState("");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [archiving, setArchiving] = useState(false);

  // Study upload state
  const primaryInputRef = useRef(null);
  const secondaryInputRef = useRef(null);
  const [primaryFile, setPrimaryFile] = useState(null);
  const [secondaryFile, setSecondaryFile] = useState(null);
  const [recordLabel, setRecordLabel] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState(null);
  const [lastUploadedStudy, setLastUploadedStudy] = useState(null);

  // Phase 4B: Persistent AI analysis & history state
  const [patientAnalyses, setPatientAnalyses] = useState([]);
  const [selectedStudy, setSelectedStudy] = useState(null);
  const [activeAnalysis, setActiveAnalysis] = useState(null);
  const [activeExplanation, setActiveExplanation] = useState(null);
  const [activeWaveform, setActiveWaveform] = useState(null);
  const [analyzingStudyId, setAnalyzingStudyId] = useState(null);
  const [loadingAnalysisId, setLoadingAnalysisId] = useState(null);
  const [analysisError, setAnalysisError] = useState(null);

  // Phase 5D: Persisted medical reports state
  const [patientReports, setPatientReports] = useState([]);
  const [creatingReportAnalysisId, setCreatingReportAnalysisId] = useState(null);
  const [downloadingReportId, setDownloadingReportId] = useState(null);
  const [reportActionError, setReportActionError] = useState(null);

  const loadProfile = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [p, studyList, analysisList, reportList] = await Promise.all([
        api.getPatient(patientId),
        api.getPatientStudies(patientId),
        api.getPatientAnalyses(patientId).catch(() => []),
        api.getPatientReports(patientId).catch(() => []),
      ]);
      setPatient(p);
      setStudies(studyList);
      setPatientAnalyses(analysisList);
      setPatientReports(reportList);
      setFullName(p.full_name || "");
      setDob(p.date_of_birth || "");
      setSex(p.sex || "");
      setNotes(p.notes || "");

      try {
        const clinic = await api.getClinic(p.clinic_id);
        setClinicRole(clinic.my_role);
      } catch {
        setClinicRole(null);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [patientId]);

  useEffect(() => {
    const t = setTimeout(() => {
      loadProfile();
    }, 0);
    return () => clearTimeout(t);
  }, [loadProfile]);

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setStatusMsg(null);
    try {
      const updated = await api.updatePatient(patientId, {
        full_name: fullName.trim(),
        date_of_birth: dob.trim(),
        sex: sex.trim(),
        notes: notes.trim(),
      });
      setPatient(updated);
      setStatusMsg("Patient profile updated.");
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleArchive = async () => {
    setArchiving(true);
    setError(null);
    setStatusMsg(null);
    try {
      const archived = await api.archivePatient(patientId);
      setPatient(archived);
      setStatusMsg("Patient record archived.");
    } catch (err) {
      setError(err.message);
    } finally {
      setArchiving(false);
    }
  };

  const handleUploadStudy = async (e) => {
    e.preventDefault();
    if (!primaryFile) return;
    setUploading(true);
    setUploadError(null);
    setLastUploadedStudy(null);

    try {
      const created = await api.uploadPatientStudy(
        patientId,
        primaryFile,
        secondaryFile,
        recordLabel
      );
      setLastUploadedStudy(created);
      setPrimaryFile(null);
      setSecondaryFile(null);
      setRecordLabel("");
      if (primaryInputRef.current) primaryInputRef.current.value = "";
      if (secondaryInputRef.current) secondaryInputRef.current.value = "";
      const refreshed = await api.getPatientStudies(patientId);
      setStudies(refreshed);
    } catch (err) {
      setUploadError(err.message);
    } finally {
      setUploading(false);
    }
  };

  const handleOpenSavedAnalysis = async (analysisSummary, studyObj = null) => {
    setLoadingAnalysisId(analysisSummary.id);
    setAnalysisError(null);
    setSelectedStudy(
      studyObj || studies.find((item) => item.id === analysisSummary.study_id) || null
    );
    try {
      const detail = await api.getAnalysisDetail(analysisSummary.id);
      setActiveAnalysis(detail);
      if (detail.status === "COMPLETED") {
        const [exp, wf] = await Promise.all([
          api.getAnalysisExplanation(detail.id),
          api.getStudyWaveform(detail.study_id),
        ]);
        setActiveExplanation(exp);
        setActiveWaveform(wf.waveform);
      } else {
        setActiveExplanation(null);
        setActiveWaveform(null);
      }
    } catch (err) {
      setAnalysisError(err.message);
    } finally {
      setLoadingAnalysisId(null);
    }
  };

  const handleAnalyzeStudy = async (study) => {
    if (!study?.ai_analyzable || study?.validation_status !== "valid") return;
    setAnalyzingStudyId(study.id);
    setSelectedStudy(study);
    setAnalysisError(null);
    try {
      const idempotencyKey = `ui-${study.id}-${(study.checksum_sha256 || "study").slice(0, 12)}`;
      const result = await api.runStudyAnalysis(study.id, {
        idempotency_key: idempotencyKey,
        force_new: false,
      });
      setActiveAnalysis(result);

      const refreshedHistory = await api.getPatientAnalyses(patientId).catch(() => []);
      setPatientAnalyses(refreshedHistory);

      if (result.status === "COMPLETED") {
        const [exp, wf] = await Promise.all([
          api.getAnalysisExplanation(result.id),
          api.getStudyWaveform(study.id),
        ]);
        setActiveExplanation(exp);
        setActiveWaveform(wf.waveform);
      } else {
        setActiveExplanation(null);
        setActiveWaveform(null);
      }
    } catch (err) {
      setAnalysisError(err.message);
    } finally {
      setAnalyzingStudyId(null);
    }
  };

  const handleCreateOrOpenReport = async (analysisId) => {
    const existing = patientReports.find((r) => r.prediction_id === analysisId);
    if (existing) {
      navigate(`/reports/${encodeURIComponent(existing.id)}`);
      return;
    }
    setCreatingReportAnalysisId(analysisId);
    setReportActionError(null);
    try {
      const created = await api.createMedicalReport(analysisId, {
        report_scope: "full_explainable",
      });
      setPatientReports((prev) => [created, ...prev.filter((r) => r.id !== created.id)]);
      navigate(`/reports/${encodeURIComponent(created.id)}`);
    } catch (err) {
      setReportActionError(err.message);
    } finally {
      setCreatingReportAnalysisId(null);
    }
  };

  const handleDownloadReportPdf = async (reportId) => {
    setDownloadingReportId(reportId);
    setReportActionError(null);
    try {
      await api.downloadMedicalReportPdf(reportId);
    } catch (err) {
      setReportActionError(err.message);
    } finally {
      setDownloadingReportId(null);
    }
  };

  if (loading) {
    return <LoadingState message="Loading patient profile..." />;
  }

  if (error && !patient) {
    return (
      <div>
        <div style={{ marginBottom: 14 }}>
          <button type="button" className="btn btn-outline btn-sm" onClick={() => navigate("/patients")}>
            <ArrowLeft size={13} />
            Back to Patients
          </button>
        </div>
        <ErrorState title="Unable to Load Patient" description={error} />
      </div>
    );
  }

  const canArchive = (clinicRole === "OWNER" || clinicRole === "ADMIN") && !patient?.is_archived;

  return (
    <div>
      <div style={{ marginBottom: 14 }}>
        <button
          type="button"
          className="btn btn-outline btn-sm"
          onClick={() => navigate(`/patients?clinicId=${encodeURIComponent(patient.clinic_id)}`)}
        >
          <ArrowLeft size={13} />
          Back to Clinic Patients
        </button>
      </div>

      <PageHeader
        eyebrow={`Patient Code: ${patient.patient_code}`}
        title={patient.full_name}
        description={`Clinic ID: ${patient.clinic_id} · Status: ${patient.is_archived ? "Archived" : "Active"}`}
      />

      {error && (
        <div style={{ marginBottom: 16 }}>
          <ErrorState title="Update Failed" description={error} />
        </div>
      )}

      {statusMsg && (
        <div
          style={{
            marginBottom: 16,
            padding: "10px 14px",
            borderRadius: "var(--radius-md)",
            border: "1px solid var(--status-normal-border)",
            background: "var(--status-normal-bg)",
            color: "var(--status-normal-text)",
            fontSize: 13,
            display: "flex",
            alignItems: "center",
            gap: 8,
          }}
        >
          <CheckCircle2 size={15} />
          {statusMsg}
        </div>
      )}

      <div className="two-col-grid">
        <SectionCard title="Demographics & Notes" subtitle="Edit permitted patient fields">
          <form onSubmit={handleSave} className="auth-stack">
            <div className="auth-field">
              <label htmlFor="prof-name">Full Name</label>
              <input
                id="prof-name"
                type="text"
                className="select-input"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                minLength={2}
                disabled={patient.is_archived}
                required
              />
            </div>
            <div className="auth-field">
              <label htmlFor="prof-dob">Date of Birth</label>
              <input
                id="prof-dob"
                type="date"
                className="select-input"
                value={dob}
                onChange={(e) => setDob(e.target.value)}
                disabled={patient.is_archived}
              />
            </div>
            <div className="auth-field">
              <label htmlFor="prof-sex">Sex</label>
              <select
                id="prof-sex"
                className="select-input"
                value={sex}
                onChange={(e) => setSex(e.target.value)}
                disabled={patient.is_archived}
              >
                <option value="">Unspecified</option>
                <option value="Female">Female</option>
                <option value="Male">Male</option>
                <option value="Other">Other</option>
              </select>
            </div>
            <div className="auth-field">
              <label htmlFor="prof-notes">Administrative Notes</label>
              <textarea
                id="prof-notes"
                rows={3}
                className="select-input"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                disabled={patient.is_archived}
              />
            </div>

            <div className="btn-row">
              {!patient.is_archived && (
                <button type="submit" className="btn btn-primary" disabled={saving}>
                  <Save size={14} />
                  {saving ? "Saving..." : "Save Changes"}
                </button>
              )}
              {canArchive && (
                <button
                  type="button"
                  className="btn btn-outline"
                  onClick={handleArchive}
                  disabled={archiving}
                >
                  <Archive size={14} />
                  {archiving ? "Archiving..." : "Archive Patient"}
                </button>
              )}
            </div>
          </form>
        </SectionCard>

        <SectionCard
          title="Upload ECG Recording or Report"
          subtitle="Supports DICOM (.dcm), WFDB (.zip or .hea + .dat), explicit CSV/JSON, and PDF reference reports"
        >
          {uploadError && (
            <div style={{ marginBottom: 12 }}>
              <ErrorState title="ECG Validation / Upload Failed" description={uploadError} />
            </div>
          )}

          {lastUploadedStudy && (
            <div
              style={{
                marginBottom: 12,
                padding: "10px 12px",
                borderRadius: "var(--radius-md)",
                border: "1px solid var(--status-normal-border)",
                background: "var(--status-normal-bg)",
                color: "var(--status-normal-text)",
                fontSize: 12.5,
              }}
            >
              <div style={{ fontWeight: 700, display: "flex", alignItems: "center", gap: 6 }}>
                <CheckCircle2 size={14} />
                Uploaded: {lastUploadedStudy.original_filename} ({lastUploadedStudy.source_format.toUpperCase()})
              </div>
              <div style={{ marginTop: 4 }}>
                {lastUploadedStudy.ai_analyzable
                  ? `Normalized to 12-lead ${lastUploadedStudy.sampling_rate_hz} Hz (${lastUploadedStudy.num_samples} samples, mV) — AI-Analyzable`
                  : "Stored securely as a PDF reference document (Not AI-Analyzable)"}
              </div>
              {lastUploadedStudy.warnings?.length > 0 && (
                <div style={{ marginTop: 4, color: "var(--text-secondary)" }}>
                  Notes: {lastUploadedStudy.warnings.join(" ")}
                </div>
              )}
            </div>
          )}

          <form onSubmit={handleUploadStudy} className="auth-stack">
            <div className="auth-field">
              <label htmlFor="study-file">Primary ECG File (.dcm, .zip, .hea, .pdf, .csv, .json)</label>
              <input
                ref={primaryInputRef}
                id="study-file"
                type="file"
                accept=".dcm,.zip,.hea,.dat,.pdf,.csv,.json"
                className="select-input"
                disabled={patient.is_archived || uploading}
                onChange={(e) => setPrimaryFile(e.target.files?.[0] || null)}
                required
              />
            </div>

            <div className="auth-field">
              <label htmlFor="study-secondary-file">
                Paired WFDB Data File (.dat / .hea — Optional, only if not using .zip)
              </label>
              <input
                ref={secondaryInputRef}
                id="study-secondary-file"
                type="file"
                accept=".dat,.hea"
                className="select-input"
                disabled={patient.is_archived || uploading}
                onChange={(e) => setSecondaryFile(e.target.files?.[0] || null)}
              />
            </div>

            <div className="auth-field">
              <label htmlFor="study-label">Study Label (Optional)</label>
              <input
                id="study-label"
                type="text"
                className="select-input"
                placeholder="e.g. Resting 12-Lead Baseline"
                value={recordLabel}
                disabled={patient.is_archived || uploading}
                onChange={(e) => setRecordLabel(e.target.value)}
              />
            </div>

            <div>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={patient.is_archived || uploading || !primaryFile}
              >
                <Upload size={14} />
                {uploading ? "Validating & Uploading..." : "Upload & Validate Study"}
              </button>
            </div>
          </form>
        </SectionCard>
      </div>

      <div style={{ marginTop: 18 }}>
        <SectionCard
          title={`Uploaded ECG Studies (${studies.length})`}
          subtitle="Stored privately for authorized clinic members only"
        >
          {studies.length === 0 ? (
            <EmptyState
              icon={FolderHeart}
              title="No ECG Studies Uploaded Yet"
              description="Upload a DICOM, WFDB, CSV, JSON, or PDF ECG file above to associate it with this patient."
            />
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Study Label</th>
                    <th>Filename</th>
                    <th>Format</th>
                    <th>AI Compatibility</th>
                    <th>Signal Spec</th>
                    <th>Previous Analysis</th>
                    <th>Uploaded (UTC)</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {studies.map((s) => {
                    const latestForStudy = patientAnalyses.find((a) => a.study_id === s.id);
                    const canAnalyze = s.ai_analyzable && s.validation_status === "valid";
                    const isBusy = analyzingStudyId === s.id;
                    return (
                      <tr key={s.id}>
                        <td style={{ fontWeight: 600 }}>{s.record_label}</td>
                        <td><code>{s.original_filename}</code></td>
                        <td><code>{s.source_format.toUpperCase()}</code></td>
                        <td>
                          <span className={`status-pill ${s.ai_analyzable ? "ok" : "pending"}`}>
                            {s.ai_analyzable ? (
                              <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                                <Activity size={11} /> AI-Analyzable
                              </span>
                            ) : (
                              <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                                <FileText size={11} /> Document Only
                              </span>
                            )}
                          </span>
                        </td>
                        <td style={{ fontSize: 12 }}>
                          {s.ai_analyzable
                            ? `${s.sampling_rate_hz} Hz · ${s.num_samples} samples`
                            : "PDF Reference"}
                        </td>
                        <td style={{ fontSize: 12 }}>
                          {latestForStudy ? (
                            <span className={`status-pill ${latestForStudy.status === "COMPLETED" ? "ok" : "pending"}`}>
                              {latestForStudy.status === "COMPLETED"
                                ? `${latestForStudy.predicted_class} (${((latestForStudy.predicted_class_probability || 0) * 100).toFixed(1)}%)`
                                : latestForStudy.status}
                            </span>
                          ) : (
                            <span style={{ color: "var(--text-secondary)" }}>Not Run</span>
                          )}
                        </td>
                        <td style={{ fontSize: 12 }}>{new Date(s.created_at_utc).toLocaleString()}</td>
                        <td>
                          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                            {canAnalyze && (
                              <button
                                type="button"
                                className="btn btn-primary btn-sm"
                                disabled={isBusy}
                                onClick={() =>
                                  latestForStudy && latestForStudy.status === "COMPLETED"
                                    ? handleOpenSavedAnalysis(latestForStudy, s)
                                    : handleAnalyzeStudy(s)
                                }
                              >
                                <BrainCircuit size={13} />
                                {isBusy
                                  ? "Analyzing..."
                                  : latestForStudy && latestForStudy.status === "COMPLETED"
                                    ? "View Saved Analysis"
                                    : "Analyze"}
                              </button>
                            )}
                            <a
                              href={api.getStudyDownloadUrl(s.id)}
                              target="_blank"
                              rel="noreferrer"
                              className="btn btn-outline btn-sm"
                            >
                              <Download size={13} />
                              {s.source_format === "pdf" ? "View / Download PDF" : "Download"}
                            </a>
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
      </div>

      {(analyzingStudyId || loadingAnalysisId || analysisError || activeAnalysis) && (
        <div style={{ marginTop: 18 }}>
          <SectionCard
            title="AI Analysis & Grad-CAM Result"
            subtitle={
              selectedStudy
                ? `Study: ${selectedStudy.record_label} (${selectedStudy.original_filename})`
                : "Persisted 12-lead ECG model prediction & temporal attribution"
            }
          >
            {(analyzingStudyId || loadingAnalysisId) && (
              <LoadingState
                message={
                  analyzingStudyId
                    ? "Running calibrated Baseline 1D CNN inference & Grad-CAM..."
                    : "Loading saved analysis without rerunning inference..."
                }
              />
            )}

            {analysisError && (
              <div style={{ marginBottom: 12 }}>
                <ErrorState title="AI Analysis Error" description={analysisError} />
              </div>
            )}

            {!analyzingStudyId && !loadingAnalysisId && activeAnalysis && (
              <div>
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))",
                    gap: 12,
                    marginBottom: 16,
                  }}
                >
                  <div className="metric-card" style={{ padding: 12 }}>
                    <div className="metric-label">Highest Calibrated Class</div>
                    <div className="metric-value" style={{ fontSize: 22 }}>
                      {activeAnalysis.predicted_class || activeAnalysis.status}
                    </div>
                    <div className="metric-sub">
                      {activeAnalysis.predicted_class_probability != null
                        ? `${(activeAnalysis.predicted_class_probability * 100).toFixed(1)}% calibrated score`
                        : activeAnalysis.status}
                    </div>
                  </div>
                  <div className="metric-card" style={{ padding: 12 }}>
                    <div className="metric-label">Requesting Doctor</div>
                    <div className="metric-value" style={{ fontSize: 15 }}>
                      {activeAnalysis.requested_by_doctor_name || activeAnalysis.requested_by_doctor_id || "—"}
                    </div>
                    <div className="metric-sub">
                      {new Date(activeAnalysis.completed_at_utc || activeAnalysis.created_at_utc).toLocaleString()}
                    </div>
                  </div>
                  <div className="metric-card" style={{ padding: 12 }}>
                    <div className="metric-label">Model & Calibration</div>
                    <div className="metric-value" style={{ fontSize: 15 }}>
                      {activeAnalysis.model_name}
                    </div>
                    <div className="metric-sub">
                      {activeAnalysis.model_version} · T={activeAnalysis.temperature ?? "1.113"}
                    </div>
                  </div>
                </div>

                {activeAnalysis.status === "FAILED" && (
                  <ErrorState
                    title="Analysis Failed"
                    description={activeAnalysis.error_message || "Inference did not complete."}
                  />
                )}

                {activeAnalysis.status === "COMPLETED" && (
                  <>
                    <div style={{ marginBottom: 16 }}>
                      <h4 style={{ margin: "0 0 8px", fontSize: 14 }}>
                        Five-Class Calibrated Probabilities
                      </h4>
                      <div style={{ display: "grid", gap: 8 }}>
                        {PROBABILITY_CLASSES.map(({ code, label }) => {
                          const prob = Number(activeAnalysis.probabilities?.[code] ?? 0);
                          const pct = Math.max(0, Math.min(100, prob * 100));
                          const isTop = activeAnalysis.predicted_class === code;
                          return (
                            <div
                              key={code}
                              style={{
                                display: "grid",
                                gridTemplateColumns: "180px 1fr 64px",
                                alignItems: "center",
                                gap: 10,
                                fontSize: 13,
                              }}
                            >
                              <span style={{ fontWeight: isTop ? 700 : 500 }}>
                                <code>{code}</code> · {label}
                              </span>
                              <div
                                style={{
                                  height: 10,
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
                              <span style={{ textAlign: "right", fontWeight: 600 }}>
                                {pct.toFixed(1)}%
                              </span>
                            </div>
                          );
                        })}
                      </div>
                      <p
                        style={{
                          marginTop: 8,
                          fontSize: 12,
                          color: "var(--text-secondary)",
                          display: "flex",
                          alignItems: "center",
                          gap: 6,
                        }}
                      >
                        <Info size={13} />
                        Calibrated multi-label model probabilities (T=1.113) are decision-support estimates, not a definitive clinical diagnosis.
                      </p>
                      <div style={{ marginTop: 10 }}>
                        {(() => {
                          const linkedReport = patientReports.find(
                            (r) => r.prediction_id === activeAnalysis.id
                          );
                          const isCreating = creatingReportAnalysisId === activeAnalysis.id;
                          return (
                            <button
                              type="button"
                              className="btn btn-primary btn-sm"
                              disabled={isCreating}
                              onClick={() => handleCreateOrOpenReport(activeAnalysis.id)}
                            >
                              <FileCheck2 size={14} />
                              {isCreating
                                ? "Opening Report..."
                                : linkedReport
                                  ? `Open Report (${linkedReport.status})`
                                  : "Create Medical Report"}
                            </button>
                          );
                        })()}
                      </div>
                    </div>

                    {activeWaveform && activeExplanation && (
                      <div>
                        <div
                          style={{
                            display: "flex",
                            justifyContent: "space-between",
                            alignItems: "center",
                            flexWrap: "wrap",
                            gap: 8,
                            marginBottom: 8,
                          }}
                        >
                          <h4 style={{ margin: 0, fontSize: 14 }}>
                            Grad-CAM Temporal Attribution ({activeExplanation.target_class})
                          </h4>
                          <span style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                            Peak activation: {activeExplanation.peak_activation_time_s}s · Top leads:{" "}
                            {activeExplanation.top_activating_leads
                              ?.map((item) => `${item.lead} (${item.energy_score})`)
                              .join(", ")}
                          </span>
                        </div>
                        <RealECGChart
                          waveform={activeWaveform}
                          heatmap={activeExplanation.heatmap}
                          targetClass={activeExplanation.target_class}
                          peakTime={activeExplanation.peak_activation_time_s}
                          recordId={selectedStudy?.record_label || activeAnalysis.study_id}
                        />
                      </div>
                    )}
                  </>
                )}
              </div>
            )}
          </SectionCard>
        </div>
      )}

      <div style={{ marginTop: 18 }}>
        <SectionCard
          title={`Patient Analysis History (${patientAnalyses.length})`}
          subtitle="Saved AI predictions & Grad-CAM explanations — reopen without rerunning inference"
        >
          {patientAnalyses.length === 0 ? (
            <EmptyState
              icon={History}
              title="No Saved Analyses Yet"
              description="Select an AI-analyzable ECG study above and click Analyze to persist a prediction and Grad-CAM explanation."
            />
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Analysis ID</th>
                    <th>Study</th>
                    <th>Status</th>
                    <th>Predicted Class</th>
                    <th>Probability</th>
                    <th>Requested By</th>
                    <th>Created (UTC)</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {patientAnalyses.map((ana) => {
                    const studyMatch = studies.find((s) => s.id === ana.study_id);
                    const linkedReport = patientReports.find((r) => r.prediction_id === ana.id);
                    const isCreating = creatingReportAnalysisId === ana.id;
                    return (
                      <tr key={ana.id}>
                        <td><code>{ana.id}</code></td>
                        <td>{studyMatch?.record_label || ana.study_id}</td>
                        <td>
                          <span className={`status-pill ${ana.status === "COMPLETED" ? "ok" : "pending"}`}>
                            {ana.status}
                          </span>
                        </td>
                        <td style={{ fontWeight: 600 }}>{ana.predicted_class || "—"}</td>
                        <td>
                          {ana.predicted_class_probability != null
                            ? `${(ana.predicted_class_probability * 100).toFixed(1)}%`
                            : "—"}
                        </td>
                        <td>{ana.requested_by_doctor_name || ana.requested_by_doctor_id || "—"}</td>
                        <td style={{ fontSize: 12 }}>{new Date(ana.created_at_utc).toLocaleString()}</td>
                        <td>
                          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                            <button
                              type="button"
                              className="btn btn-outline btn-sm"
                              disabled={loadingAnalysisId === ana.id}
                              onClick={() => handleOpenSavedAnalysis(ana, studyMatch)}
                            >
                              <Eye size={13} />
                              {loadingAnalysisId === ana.id ? "Loading..." : "Open Saved Result"}
                            </button>
                            {ana.status === "COMPLETED" && (
                              <button
                                type="button"
                                className="btn btn-primary btn-sm"
                                disabled={isCreating}
                                onClick={() => handleCreateOrOpenReport(ana.id)}
                              >
                                <FileCheck2 size={13} />
                                {isCreating
                                  ? "Creating..."
                                  : linkedReport
                                    ? `Open Report (${linkedReport.status})`
                                    : "Create Medical Report"}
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
      </div>

      <div style={{ marginTop: 18 }}>
        <SectionCard
          title={`Medical Reports (${patientReports.length})`}
          subtitle="Doctor-reviewed ECG reports and finalized clinical PDFs"
        >
          {reportActionError && (
            <div style={{ marginBottom: 12 }}>
              <ErrorState title="Medical Report Error" description={reportActionError} />
            </div>
          )}

          {patientReports.length === 0 ? (
            <EmptyState
              icon={FileCheck2}
              title="No Medical Reports Yet"
              description="Create a medical report from any completed AI analysis above to document your clinical interpretation and generate a PDF."
            />
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Report ID</th>
                    <th>Study</th>
                    <th>Status</th>
                    <th>Author</th>
                    <th>Created (UTC)</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {patientReports.map((rep) => {
                    const studyMatch = studies.find((s) => s.id === rep.study_id);
                    const isFinalized = rep.status === "FINALIZED";
                    return (
                      <tr key={rep.id}>
                        <td><code>{rep.id}</code></td>
                        <td>{studyMatch?.record_label || rep.study_id}</td>
                        <td>
                          <span
                            className={`status-pill ${
                              rep.status === "FINALIZED" || rep.status === "REVIEWED" ? "ok" : "pending"
                            }`}
                          >
                            {rep.status}
                          </span>
                        </td>
                        <td>{rep.author_doctor_name || rep.author_doctor_id}</td>
                        <td style={{ fontSize: 12 }}>{new Date(rep.created_at_utc).toLocaleString()}</td>
                        <td>
                          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                            <button
                              type="button"
                              className="btn btn-outline btn-sm"
                              onClick={() => navigate(`/reports/${encodeURIComponent(rep.id)}`)}
                            >
                              <Eye size={13} />
                              {isFinalized ? "View Report" : "Review / Edit"}
                            </button>
                            {isFinalized && rep.has_pdf && (
                              <button
                                type="button"
                                className="btn btn-primary btn-sm"
                                disabled={downloadingReportId === rep.id}
                                onClick={() => handleDownloadReportPdf(rep.id)}
                              >
                                <Download size={13} />
                                {downloadingReportId === rep.id ? "Downloading..." : "Download PDF"}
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
      </div>
    </div>
  );
}
