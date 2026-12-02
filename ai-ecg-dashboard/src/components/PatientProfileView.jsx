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
} from "lucide-react";
import { api } from "../services/api";
import PageHeader from "./ui/PageHeader";
import SectionCard from "./ui/SectionCard";
import { EmptyState, ErrorState, LoadingState } from "./ui/StateFeedback";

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

  const loadProfile = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [p, studyList] = await Promise.all([
        api.getPatient(patientId),
        api.getPatientStudies(patientId),
      ]);
      setPatient(p);
      setStudies(studyList);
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
                    <th>Uploaded (UTC)</th>
                    <th>Document</th>
                  </tr>
                </thead>
                <tbody>
                  {studies.map((s) => (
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
                      <td style={{ fontSize: 12 }}>{new Date(s.created_at_utc).toLocaleString()}</td>
                      <td>
                        <a
                          href={api.getStudyDownloadUrl(s.id)}
                          target="_blank"
                          rel="noreferrer"
                          className="btn btn-outline btn-sm"
                        >
                          <Download size={13} />
                          {s.source_format === "pdf" ? "View / Download PDF" : "Download"}
                        </a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </SectionCard>
      </div>
    </div>
  );
}
