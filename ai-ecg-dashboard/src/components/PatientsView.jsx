import { useState, useEffect, useCallback } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Users, UserPlus, Search, ArrowRight, CheckCircle2, Building2 } from "lucide-react";
import { api } from "../services/api";
import PageHeader from "./ui/PageHeader";
import SectionCard from "./ui/SectionCard";
import { EmptyState, ErrorState, LoadingState } from "./ui/StateFeedback";

export default function PatientsView() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialClinicId = searchParams.get("clinicId") || "";

  const [clinics, setClinics] = useState([]);
  const [clinicId, setClinicId] = useState(initialClinicId);
  const [loadingClinics, setLoadingClinics] = useState(true);

  const [patients, setPatients] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const pageSize = 10;
  const [query, setQuery] = useState("");
  const [includeArchived, setIncludeArchived] = useState(false);
  const [loadingPatients, setLoadingPatients] = useState(false);

  const [error, setError] = useState(null);
  const [statusMsg, setStatusMsg] = useState(null);

  // Register patient form
  const [patientCode, setPatientCode] = useState("");
  const [fullName, setFullName] = useState("");
  const [dob, setDob] = useState("");
  const [sex, setSex] = useState("");
  const [notes, setNotes] = useState("");
  const [registering, setRegistering] = useState(false);

  const loadClinics = useCallback(async () => {
    setLoadingClinics(true);
    setError(null);
    try {
      const list = await api.getClinics();
      setClinics(list);
      setClinicId((prev) => {
        if (prev && list.some((c) => c.id === prev)) return prev;
        return list.length > 0 ? list[0].id : "";
      });
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingClinics(false);
    }
  }, []);

  const loadPatients = useCallback(async () => {
    if (!clinicId) {
      setPatients([]);
      setTotal(0);
      return;
    }
    setLoadingPatients(true);
    setError(null);
    try {
      const res = await api.getClinicPatients(clinicId, {
        q: query,
        includeArchived,
        page,
        pageSize,
      });
      setPatients(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingPatients(false);
    }
  }, [clinicId, query, includeArchived, page]);

  useEffect(() => {
    const t = setTimeout(() => {
      loadClinics();
    }, 0);
    return () => clearTimeout(t);
  }, [loadClinics]);

  useEffect(() => {
    const t = setTimeout(() => {
      loadPatients();
    }, 0);
    return () => clearTimeout(t);
  }, [loadPatients]);

  const handleClinicChange = (newId) => {
    setClinicId(newId);
    setPage(1);
    setSearchParams(newId ? { clinicId: newId } : {});
  };

  const handleRegisterPatient = async (e) => {
    e.preventDefault();
    if (!clinicId) return;
    setRegistering(true);
    setError(null);
    setStatusMsg(null);
    try {
      const created = await api.registerPatient(clinicId, {
        patient_code: patientCode.trim(),
        full_name: fullName.trim(),
        date_of_birth: dob.trim() || null,
        sex: sex.trim() || null,
        notes: notes.trim() || null,
      });
      setPatientCode("");
      setFullName("");
      setDob("");
      setSex("");
      setNotes("");
      setPage(1);
      setStatusMsg(`Registered patient ${created.full_name} (${created.patient_code}).`);
      await loadPatients();
    } catch (err) {
      setError(err.message);
    } finally {
      setRegistering(false);
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  if (loadingClinics) {
    return <LoadingState message="Loading authorized clinics..." />;
  }

  if (clinics.length === 0) {
    return (
      <div>
        <PageHeader
          eyebrow="Patient Directory"
          title="Patients"
          description="Register and manage clinic-scoped patient records."
        />
        <SectionCard title="Clinic Required" subtitle="Patients belong to a clinic">
          <EmptyState
            icon={Building2}
            title="Create or Join a Clinic First"
            description="You must be a member of at least one clinic before registering or viewing patients."
            action={
              <button type="button" className="btn btn-primary btn-sm" onClick={() => navigate("/clinics")}>
                Go to Clinics
              </button>
            }
          />
        </SectionCard>
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        eyebrow="Clinic-Scoped Records"
        title="Patients"
        description="Search, register, and manage patient demographics within your authorized clinics."
      />

      {error && (
        <div style={{ marginBottom: 16 }}>
          <ErrorState title="Patient Operation Failed" description={error} />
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

      <SectionCard
        title="Register New Patient"
        subtitle="Patient records are strictly isolated to the selected clinic"
      >
        <form onSubmit={handleRegisterPatient} className="auth-form-grid">
          <div className="auth-field">
            <label htmlFor="patient-clinic">Clinic</label>
            <select
              id="patient-clinic"
              className="select-input"
              value={clinicId}
              onChange={(e) => handleClinicChange(e.target.value)}
            >
              {clinics.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.my_role})
                </option>
              ))}
            </select>
          </div>

          <div className="auth-field">
            <label htmlFor="patient-code">Patient ID / Code</label>
            <input
              id="patient-code"
              type="text"
              className="select-input"
              placeholder="PT-1042"
              value={patientCode}
              onChange={(e) => setPatientCode(e.target.value)}
              required
            />
          </div>

          <div className="auth-field">
            <label htmlFor="patient-name">Full Name</label>
            <input
              id="patient-name"
              type="text"
              className="select-input"
              placeholder="Patient Name"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              minLength={2}
              required
            />
          </div>

          <div className="auth-field">
            <label htmlFor="patient-dob">Date of Birth (Optional)</label>
            <input
              id="patient-dob"
              type="date"
              className="select-input"
              value={dob}
              onChange={(e) => setDob(e.target.value)}
            />
          </div>

          <div className="auth-field">
            <label htmlFor="patient-sex">Sex (Optional)</label>
            <select
              id="patient-sex"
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
            <label htmlFor="patient-notes">Administrative Notes (Optional)</label>
            <input
              id="patient-notes"
              type="text"
              className="select-input"
              placeholder="Referral or chart note"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>

          <div style={{ gridColumn: "1 / -1" }}>
            <button type="submit" className="btn btn-primary" disabled={registering}>
              <UserPlus size={15} />
              {registering ? "Registering..." : "Register Patient"}
            </button>
          </div>
        </form>
      </SectionCard>

      <div style={{ marginTop: 18 }}>
        <SectionCard
          title="Clinic Patient Directory"
          subtitle={`${total} patient${total === 1 ? "" : "s"} found`}
          headerRight={
            <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
              <div style={{ position: "relative" }}>
                <Search
                  size={14}
                  style={{ position: "absolute", left: 10, top: "50%", transform: "translateY(-50%)", color: "var(--text-muted)" }}
                />
                <input
                  type="text"
                  className="select-input"
                  style={{ paddingLeft: 30, minWidth: 210 }}
                  placeholder="Search name or code..."
                  value={query}
                  onChange={(e) => {
                    setQuery(e.target.value);
                    setPage(1);
                  }}
                />
              </div>
              <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12.5, color: "var(--text-secondary)", cursor: "pointer" }}>
                <input
                  type="checkbox"
                  checked={includeArchived}
                  onChange={(e) => {
                    setIncludeArchived(e.target.checked);
                    setPage(1);
                  }}
                />
                Include archived
              </label>
            </div>
          }
        >
          {loadingPatients ? (
            <LoadingState message="Loading patients..." />
          ) : patients.length === 0 ? (
            <EmptyState
              icon={Users}
              title="No Patients Found"
              description="Register a patient above or adjust your search filter."
            />
          ) : (
            <>
              <div style={{ overflowX: "auto" }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Code</th>
                      <th>Full Name</th>
                      <th>DOB</th>
                      <th>Sex</th>
                      <th>Status</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {patients.map((p) => (
                      <tr key={p.id}>
                        <td><code>{p.patient_code}</code></td>
                        <td style={{ fontWeight: 600 }}>{p.full_name}</td>
                        <td>{p.date_of_birth || "—"}</td>
                        <td>{p.sex || "—"}</td>
                        <td>
                          <span className={`status-pill ${p.is_archived ? "pending" : "ok"}`}>
                            {p.is_archived ? "Archived" : "Active"}
                          </span>
                        </td>
                        <td>
                          <button
                            type="button"
                            className="btn btn-outline btn-sm"
                            onClick={() => navigate(`/patients/${encodeURIComponent(p.id)}`)}
                          >
                            View Profile
                            <ArrowRight size={13} />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 14, fontSize: 12.5, color: "var(--text-secondary)" }}>
                <span>
                  Page {page} of {totalPages}
                </span>
                <div className="btn-row">
                  <button
                    type="button"
                    className="btn btn-outline btn-sm"
                    disabled={page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                  >
                    Previous
                  </button>
                  <button
                    type="button"
                    className="btn btn-outline btn-sm"
                    disabled={page >= totalPages}
                    onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  >
                    Next
                  </button>
                </div>
              </div>
            </>
          )}
        </SectionCard>
      </div>
    </div>
  );
}
