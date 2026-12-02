import { useState, useEffect, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { Building2, Plus, UserPlus, Trash2, Save, Users, CheckCircle2 } from "lucide-react";
import { api } from "../services/api";
import PageHeader from "./ui/PageHeader";
import SectionCard from "./ui/SectionCard";
import { EmptyState, ErrorState, LoadingState } from "./ui/StateFeedback";

export default function ClinicsView({ currentDoctor }) {
  const navigate = useNavigate();
  const [clinics, setClinics] = useState([]);
  const [selectedClinicId, setSelectedClinicId] = useState("");
  const [members, setMembers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [statusMsg, setStatusMsg] = useState(null);

  // Create clinic form
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [creating, setCreating] = useState(false);

  // Edit clinic form
  const [editName, setEditName] = useState("");
  const [editDesc, setEditDesc] = useState("");
  const [savingClinic, setSavingClinic] = useState(false);

  // Add member form
  const [memberEmail, setMemberEmail] = useState("");
  const [memberRole, setMemberRole] = useState("DOCTOR");
  const [addingMember, setAddingMember] = useState(false);

  const loadClinics = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.getClinics();
      setClinics(list);
      setSelectedClinicId((prev) => {
        if (prev && list.some((c) => c.id === prev)) return prev;
        return list.length > 0 ? list[0].id : "";
      });
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  const loadMembers = useCallback(async (clinicId) => {
    if (!clinicId) {
      setMembers([]);
      return;
    }
    try {
      const list = await api.getClinicMembers(clinicId);
      setMembers(list);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    const t = setTimeout(() => {
      loadClinics();
    }, 0);
    return () => clearTimeout(t);
  }, [loadClinics]);

  const selectedClinic = clinics.find((c) => c.id === selectedClinicId) || null;

  useEffect(() => {
    const t = setTimeout(() => {
      if (!selectedClinic) {
        setEditName("");
        setEditDesc("");
        setMembers([]);
        return;
      }
      setEditName(selectedClinic.name);
      setEditDesc(selectedClinic.description || "");
      loadMembers(selectedClinic.id);
    }, 0);
    return () => clearTimeout(t);
  }, [selectedClinic, loadMembers]);

  const handleCreateClinic = async (e) => {
    e.preventDefault();
    setCreating(true);
    setError(null);
    setStatusMsg(null);
    try {
      const created = await api.createClinic({ name: newName.trim(), description: newDesc.trim() || null });
      setNewName("");
      setNewDesc("");
      setStatusMsg(`Clinic "${created.name}" created.`);
      await loadClinics();
      setSelectedClinicId(created.id);
    } catch (err) {
      setError(err.message);
    } finally {
      setCreating(false);
    }
  };

  const handleUpdateClinic = async (e) => {
    e.preventDefault();
    if (!selectedClinic) return;
    setSavingClinic(true);
    setError(null);
    setStatusMsg(null);
    try {
      await api.updateClinic(selectedClinic.id, {
        name: editName.trim(),
        description: editDesc.trim(),
      });
      setStatusMsg("Clinic details updated.");
      await loadClinics();
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingClinic(false);
    }
  };

  const handleAddMember = async (e) => {
    e.preventDefault();
    if (!selectedClinic) return;
    setAddingMember(true);
    setError(null);
    setStatusMsg(null);
    try {
      const added = await api.addClinicMember(selectedClinic.id, {
        email: memberEmail.trim(),
        role: memberRole,
      });
      setMemberEmail("");
      setStatusMsg(`Added ${added.full_name} (${added.role}) to ${selectedClinic.name}.`);
      await loadMembers(selectedClinic.id);
      await loadClinics();
    } catch (err) {
      setError(err.message);
    } finally {
      setAddingMember(false);
    }
  };

  const handleRemoveMember = async (doctorId, fullName) => {
    if (!selectedClinic) return;
    setError(null);
    setStatusMsg(null);
    try {
      await api.removeClinicMember(selectedClinic.id, doctorId);
      setStatusMsg(`Removed ${fullName} from ${selectedClinic.name}.`);
      await loadMembers(selectedClinic.id);
      await loadClinics();
    } catch (err) {
      setError(err.message);
    }
  };

  const canManageClinic =
    selectedClinic && (selectedClinic.my_role === "OWNER" || selectedClinic.my_role === "ADMIN");

  return (
    <div>
      <PageHeader
        eyebrow="Clinic Collaboration"
        title="Clinics & Memberships"
        description="Create clinics, manage team memberships, and scope patient access by clinic role."
      />

      {error && (
        <div style={{ marginBottom: 16 }}>
          <ErrorState title="Clinic Operation Failed" description={error} />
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
        <SectionCard title="Create Clinic" subtitle="You will be assigned the OWNER role">
          <form onSubmit={handleCreateClinic} className="auth-stack">
            <div className="auth-field">
              <label htmlFor="clinic-name">Clinic Name</label>
              <input
                id="clinic-name"
                type="text"
                className="select-input"
                placeholder="Metro Heart Clinic"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                minLength={2}
                required
              />
            </div>
            <div className="auth-field">
              <label htmlFor="clinic-desc">Description (Optional)</label>
              <input
                id="clinic-desc"
                type="text"
                className="select-input"
                placeholder="Outpatient cardiology practice"
                value={newDesc}
                onChange={(e) => setNewDesc(e.target.value)}
              />
            </div>
            <div>
              <button type="submit" className="btn btn-primary" disabled={creating}>
                <Plus size={15} />
                {creating ? "Creating..." : "Create Clinic"}
              </button>
            </div>
          </form>
        </SectionCard>

        <SectionCard title="My Clinics" subtitle="Clinics where you hold an active membership">
          {loading ? (
            <LoadingState message="Loading clinics..." />
          ) : clinics.length === 0 ? (
            <EmptyState
              icon={Building2}
              title="No Clinics Yet"
              description="Create a clinic on the left or ask a clinic OWNER/ADMIN to add your email."
            />
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {clinics.map((c) => (
                <div
                  key={c.id}
                  onClick={() => setSelectedClinicId(c.id)}
                  style={{
                    padding: "10px 12px",
                    borderRadius: "var(--radius-md)",
                    border:
                      c.id === selectedClinicId
                        ? "1.5px solid var(--teal-primary)"
                        : "1px solid var(--border-soft)",
                    background: c.id === selectedClinicId ? "#F0FDFA" : "var(--bg-surface)",
                    cursor: "pointer",
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: 10,
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 700, fontSize: 13.5, color: "var(--navy-primary)" }}>
                      {c.name}
                    </div>
                    <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                      {c.member_count} member{c.member_count === 1 ? "" : "s"}
                      {c.description ? ` · ${c.description}` : ""}
                    </div>
                  </div>
                  <span className="status-pill ok">{c.my_role}</span>
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      </div>

      {selectedClinic && (
        <div style={{ marginTop: 18 }}>
          <SectionCard
            title={`Clinic Details — ${selectedClinic.name}`}
            subtitle={`Your Role: ${selectedClinic.my_role} · ID: ${selectedClinic.id}`}
            headerRight={
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => navigate(`/patients?clinicId=${encodeURIComponent(selectedClinic.id)}`)}
              >
                <Users size={13} />
                View Clinic Patients
              </button>
            }
          >
            {canManageClinic && (
              <form onSubmit={handleUpdateClinic} className="auth-form-grid" style={{ marginBottom: 18 }}>
                <div className="auth-field">
                  <label htmlFor="edit-clinic-name">Clinic Name</label>
                  <input
                    id="edit-clinic-name"
                    type="text"
                    className="select-input"
                    value={editName}
                    onChange={(e) => setEditName(e.target.value)}
                    minLength={2}
                    required
                  />
                </div>
                <div className="auth-field">
                  <label htmlFor="edit-clinic-desc">Description</label>
                  <input
                    id="edit-clinic-desc"
                    type="text"
                    className="select-input"
                    value={editDesc}
                    onChange={(e) => setEditDesc(e.target.value)}
                  />
                </div>
                <div style={{ gridColumn: "1 / -1" }}>
                  <button type="submit" className="btn btn-outline btn-sm" disabled={savingClinic}>
                    <Save size={13} />
                    {savingClinic ? "Saving..." : "Update Clinic Details"}
                  </button>
                </div>
              </form>
            )}

            <h3 style={{ margin: "0 0 10px", fontSize: 14, color: "var(--navy-primary)" }}>
              Clinic Members ({members.length})
            </h3>

            <div style={{ overflowX: "auto", marginBottom: 16 }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Doctor</th>
                    <th>Email</th>
                    <th>Specialty</th>
                    <th>Role</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {members.map((m) => {
                    const canRemove =
                      canManageClinic &&
                      m.role !== "OWNER" &&
                      !(selectedClinic.my_role === "ADMIN" && m.role === "ADMIN");
                    return (
                      <tr key={m.membership_id}>
                        <td style={{ fontWeight: 600 }}>
                          {m.full_name}
                          {m.doctor_id === currentDoctor?.id ? " (You)" : ""}
                        </td>
                        <td>{m.email}</td>
                        <td>{m.specialty || "—"}</td>
                        <td><span className="status-pill ok">{m.role}</span></td>
                        <td>
                          {canRemove ? (
                            <button
                              type="button"
                              className="btn btn-outline btn-sm"
                              onClick={() => handleRemoveMember(m.doctor_id, m.full_name)}
                            >
                              <Trash2 size={13} />
                              Remove
                            </button>
                          ) : (
                            <span style={{ fontSize: 12, color: "var(--text-muted)" }}>—</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {canManageClinic && (
              <form
                onSubmit={handleAddMember}
                style={{
                  display: "flex",
                  gap: 10,
                  alignItems: "flex-end",
                  flexWrap: "wrap",
                  paddingTop: 12,
                  borderTop: "1px solid var(--border-light)",
                }}
              >
                <div style={{ flex: "1 1 240px" }}>
                  <label
                    htmlFor="member-email"
                    style={{ display: "block", fontSize: 12, fontWeight: 600, color: "var(--text-secondary)", marginBottom: 5 }}
                  >
                    Add Registered Doctor by Email
                  </label>
                  <input
                    id="member-email"
                    type="email"
                    className="select-input"
                    style={{ width: "100%" }}
                    placeholder="colleague@clinic.example"
                    value={memberEmail}
                    onChange={(e) => setMemberEmail(e.target.value)}
                    required
                  />
                </div>
                <div style={{ width: 150 }}>
                  <label
                    htmlFor="member-role"
                    style={{ display: "block", fontSize: 12, fontWeight: 600, color: "var(--text-secondary)", marginBottom: 5 }}
                  >
                    Role
                  </label>
                  <select
                    id="member-role"
                    className="select-input"
                    style={{ width: "100%" }}
                    value={memberRole}
                    onChange={(e) => setMemberRole(e.target.value)}
                  >
                    <option value="DOCTOR">DOCTOR</option>
                    {selectedClinic.my_role === "OWNER" && <option value="ADMIN">ADMIN</option>}
                  </select>
                </div>
                <button type="submit" className="btn btn-primary" disabled={addingMember}>
                  <UserPlus size={15} />
                  {addingMember ? "Adding..." : "Add Member"}
                </button>
              </form>
            )}
          </SectionCard>
        </div>
      )}
    </div>
  );
}
