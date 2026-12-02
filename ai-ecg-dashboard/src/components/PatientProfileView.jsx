import { useState, useEffect, useCallback } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Archive, Save, CheckCircle2, FolderHeart } from "lucide-react";
import { api } from "../services/api";
import PageHeader from "./ui/PageHeader";
import SectionCard from "./ui/SectionCard";
import { EmptyState, ErrorState, LoadingState } from "./ui/StateFeedback";

export default function PatientProfileView() {
  const { patientId } = useParams();
  const navigate = useNavigate();

  const [patient, setPatient] = useState(null);
  const [clinicRole, setClinicRole] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [statusMsg, setStatusMsg] = useState(null);

  const [fullName, setFullName] = useState("");
  const [dob, setDob] = useState("");
  const [sex, setSex] = useState("");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [archiving, setArchiving] = useState(false);

  const loadProfile = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const p = await api.getPatient(patientId);
      setPatient(p);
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
              />
            </div>
            <div className="auth-field">
              <label htmlFor="prof-sex">Sex</label>
              <select
                id="prof-sex"
                className="select-input"
                value={sex}
                onChange={(e) => setSex(e.target.value)}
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
              />
            </div>

            <div className="btn-row">
              <button type="submit" className="btn btn-primary" disabled={saving}>
                <Save size={14} />
                {saving ? "Saving..." : "Save Changes"}
              </button>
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

        <SectionCard title="ECG Studies (Phase 4)" subtitle="Study persistence will link here">
          <EmptyState
            icon={FolderHeart}
            title="ECG Study Linking Scheduled for Phase 4"
            description="Uploaded 12-lead ECG studies, AI predictions, and Grad-CAM explanations for this patient will appear here in Phase 4."
            action={
              <button type="button" className="btn btn-outline btn-sm" onClick={() => navigate("/analysis")}>
                Open ECG Analysis
              </button>
            }
          />
        </SectionCard>
      </div>
    </div>
  );
}
