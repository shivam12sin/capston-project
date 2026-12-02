import { useState } from "react";
import { CheckCircle2, LogOut, Save, ShieldCheck, UserCheck } from "lucide-react";
import { api } from "../services/api";
import PageHeader from "./ui/PageHeader";
import SectionCard from "./ui/SectionCard";
import { ErrorState } from "./ui/StateFeedback";

export default function SettingsView({ currentDoctor, onProfileUpdated, onLogout }) {
  const [fullName, setFullName] = useState(currentDoctor?.full_name || "");
  const [specialty, setSpecialty] = useState(currentDoctor?.specialty || "");
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState(null);
  const [error, setError] = useState(null);

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    setSavedMsg(null);
    setError(null);
    try {
      const updated = await api.updateProfile({
        full_name: fullName.trim(),
        specialty: specialty.trim(),
      });
      onProfileUpdated(updated);
      setSavedMsg("Doctor profile updated.");
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div>
      <PageHeader
        eyebrow="Account & Security"
        title="Doctor Settings"
        description="Manage your doctor profile details and active session."
      />

      <div className="two-col-grid">
        <SectionCard
          title="Doctor Profile"
          subtitle="Permitted profile fields (email and role cannot be self-modified)"
        >
          {error && (
            <div style={{ marginBottom: 12 }}>
              <ErrorState title="Update Failed" description={error} />
            </div>
          )}
          {savedMsg && (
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
              <CheckCircle2 size={15} />
              {savedMsg}
            </div>
          )}

          <form onSubmit={handleSave} className="auth-stack">
            <div className="auth-field">
              <label htmlFor="settings-name">Full Name</label>
              <input
                id="settings-name"
                type="text"
                className="select-input"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                minLength={2}
                required
              />
            </div>

            <div className="auth-field">
              <label htmlFor="settings-specialty">Specialty</label>
              <input
                id="settings-specialty"
                type="text"
                className="select-input"
                value={specialty}
                onChange={(e) => setSpecialty(e.target.value)}
                placeholder="Cardiology"
              />
            </div>

            <div className="auth-field">
              <label>Email Address</label>
              <div style={{ fontSize: 13.5, fontWeight: 600, color: "var(--text-primary)" }}>
                {currentDoctor?.email}{" "}
                <span className="status-pill pending" style={{ marginLeft: 6 }}>
                  {currentDoctor?.email_verified ? "Verified" : "Unverified"}
                </span>
              </div>
            </div>

            <div className="auth-field">
              <label>Account Created</label>
              <div style={{ fontSize: 13, color: "var(--text-secondary)" }}>
                {currentDoctor?.created_at_utc
                  ? new Date(currentDoctor.created_at_utc).toLocaleString()
                  : "—"}
              </div>
            </div>

            <div className="btn-row" style={{ marginTop: 6 }}>
              <button type="submit" className="btn btn-primary" disabled={saving}>
                <Save size={14} />
                {saving ? "Saving..." : "Save Profile"}
              </button>
              <button type="button" className="btn btn-outline" onClick={onLogout}>
                <LogOut size={14} />
                Logout
              </button>
            </div>
          </form>
        </SectionCard>

        <SectionCard title="Session Security" subtitle="Active authentication posture">
          <div style={{ display: "flex", flexDirection: "column", gap: 12, fontSize: 13, color: "var(--text-secondary)" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <UserCheck size={16} color="var(--teal-primary)" />
              <span>
                Signed in as <strong>{currentDoctor?.full_name}</strong> (ID: <code>{currentDoctor?.id}</code>)
              </span>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <ShieldCheck size={16} color="var(--teal-primary)" />
              <span>
                Session stored in an <strong>HttpOnly</strong> server-validated cookie with{" "}
                <strong>X-CSRF-Token</strong> protection on state-changing requests.
              </span>
            </div>
          </div>
        </SectionCard>
      </div>
    </div>
  );
}
