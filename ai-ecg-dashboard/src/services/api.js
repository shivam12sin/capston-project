/**
 * API Service for ECG Intelligence Backend.
 * Uses HttpOnly cookie sessions (`credentials: "include"`) and X-CSRF-Token headers.
 * Never stores session tokens in localStorage/sessionStorage or embeds secret keys.
 */

const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";
const STATE_CHANGING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

let cachedCsrfToken = null;

function readCsrfCookie() {
  try {
    const match = document.cookie
      .split("; ")
      .find((row) => row.startsWith("ecg_csrf="));
    return match ? decodeURIComponent(match.split("=")[1]) : null;
  } catch {
    return null;
  }
}

async function ensureCsrfToken() {
  const fromCookie = readCsrfCookie();
  if (fromCookie) {
    cachedCsrfToken = fromCookie;
    return fromCookie;
  }
  if (cachedCsrfToken) {
    return cachedCsrfToken;
  }
  const res = await fetch(`${API_BASE_URL}/auth/csrf`, {
    method: "GET",
    credentials: "include",
  });
  if (res.ok) {
    const data = await res.json();
    cachedCsrfToken = data.csrf_token || null;
  }
  return cachedCsrfToken;
}

export function clearCachedCsrf() {
  cachedCsrfToken = null;
}

async function request(endpoint, options = {}) {
  const url = `${API_BASE_URL}${endpoint}`;
  const method = (options.method || "GET").toUpperCase();

  let csrfHeader = {};
  if (STATE_CHANGING_METHODS.has(method)) {
    const csrfToken = await ensureCsrfToken();
    if (csrfToken) {
      csrfHeader = { "X-CSRF-Token": csrfToken };
    }
  }

  const headers = {
    "Content-Type": "application/json",
    ...csrfHeader,
    ...options.headers,
  };

  try {
    const response = await fetch(url, {
      ...options,
      method,
      headers,
      credentials: "include",
    });

    if (!response.ok) {
      let errorDetail = `HTTP ${response.status}: ${response.statusText}`;
      try {
        const errorJson = await response.json();
        if (errorJson.detail) {
          errorDetail =
            typeof errorJson.detail === "string"
              ? errorJson.detail
              : JSON.stringify(errorJson.detail);
        }
      } catch {
        // Response was not JSON
      }
      const httpError = new Error(errorDetail);
      httpError.status = response.status;
      throw httpError;
    }
    return await response.json();
  } catch (err) {
    if (err.name === "TypeError" && err.message.includes("fetch")) {
      throw new Error(
        `Cannot connect to backend at ${API_BASE_URL}. Ensure the FastAPI server is running.`,
        { cause: err }
      );
    }
    throw err;
  }
}

export const api = {
  getHealth: () => request("/health"),
  getMetadata: () => request("/metadata"),
  getDemoRecords: () => request("/records/demo"),
  predict: (body) => request("/predict", { method: "POST", body: JSON.stringify(body) }),
  explain: (body) => request("/explain", { method: "POST", body: JSON.stringify(body) }),
  encryptReport: (body) => request("/reports/encrypt", { method: "POST", body: JSON.stringify(body) }),
  decryptReport: (body) => request("/reports/decrypt", { method: "POST", body: JSON.stringify(body) }),
  ingestReport: (body) => request("/reports/ingest", { method: "POST", body: JSON.stringify(body) }),
  ingestPlaintextReport: (body) =>
    request("/reports/ingest-plaintext", { method: "POST", body: JSON.stringify(body) }),

  // Authentication & Doctor Profile
  getCsrf: () => request("/auth/csrf"),
  registerDoctor: async (body) => {
    const res = await request("/auth/register", { method: "POST", body: JSON.stringify(body) });
    if (res?.csrf_token) cachedCsrfToken = res.csrf_token;
    return res;
  },
  loginDoctor: async (body) => {
    const res = await request("/auth/login", { method: "POST", body: JSON.stringify(body) });
    if (res?.csrf_token) cachedCsrfToken = res.csrf_token;
    return res;
  },
  logoutDoctor: async () => {
    try {
      return await request("/auth/logout", { method: "POST" });
    } finally {
      clearCachedCsrf();
    }
  },
  getMe: () => request("/auth/me"),
  updateProfile: (body) => request("/auth/me", { method: "PATCH", body: JSON.stringify(body) }),

  // Multi-Doctor Sharing
  getDoctors: () => request("/doctors"),
  sendSharedReport: (body) => request("/sharing/send", { method: "POST", body: JSON.stringify(body) }),
  getInbox: () => request("/sharing/inbox"),
  getSentReports: () => request("/sharing/sent"),
  decryptSharedReport: (reportId) =>
    request(`/sharing/${encodeURIComponent(reportId)}/decrypt`, { method: "POST" }),
  acknowledgeSharedReport: (reportId) =>
    request(`/sharing/${encodeURIComponent(reportId)}/acknowledge`, { method: "POST" }),
  getAuditEvents: () => request("/sharing/audit"),

  // Clinic & Patient Management (Phase 3)
  getClinics: () => request("/clinics"),
  createClinic: (body) => request("/clinics", { method: "POST", body: JSON.stringify(body) }),
  getClinic: (clinicId) => request(`/clinics/${encodeURIComponent(clinicId)}`),
  updateClinic: (clinicId, body) =>
    request(`/clinics/${encodeURIComponent(clinicId)}`, { method: "PATCH", body: JSON.stringify(body) }),
  getClinicMembers: (clinicId) => request(`/clinics/${encodeURIComponent(clinicId)}/members`),
  addClinicMember: (clinicId, body) =>
    request(`/clinics/${encodeURIComponent(clinicId)}/members`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  removeClinicMember: (clinicId, doctorId) =>
    request(`/clinics/${encodeURIComponent(clinicId)}/members/${encodeURIComponent(doctorId)}`, {
      method: "DELETE",
    }),
  getClinicPatients: (clinicId, { q = "", includeArchived = false, page = 1, pageSize = 10 } = {}) => {
    const params = new URLSearchParams({
      include_archived: String(includeArchived),
      page: String(page),
      page_size: String(pageSize),
    });
    if (q.trim()) params.set("q", q.trim());
    return request(`/clinics/${encodeURIComponent(clinicId)}/patients?${params.toString()}`);
  },
  registerPatient: (clinicId, body) =>
    request(`/clinics/${encodeURIComponent(clinicId)}/patients`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getPatient: (patientId) => request(`/patients/${encodeURIComponent(patientId)}`),
  updatePatient: (patientId, body) =>
    request(`/patients/${encodeURIComponent(patientId)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  archivePatient: (patientId) =>
    request(`/patients/${encodeURIComponent(patientId)}/archive`, { method: "POST" }),

  // ECG Study Ingestion & Private Storage (Phase 4A)
  uploadPatientStudy: async (patientId, file, secondaryFile = null, recordLabel = "") => {
    const csrfToken = await ensureCsrfToken();
    const formData = new FormData();
    formData.append("file", file);
    if (secondaryFile) {
      formData.append("secondary_file", secondaryFile);
    }
    if (recordLabel && recordLabel.trim()) {
      formData.append("record_label", recordLabel.trim());
    }
    const response = await fetch(
      `${API_BASE_URL}/patients/${encodeURIComponent(patientId)}/studies/upload`,
      {
        method: "POST",
        body: formData,
        credentials: "include",
        headers: csrfToken ? { "X-CSRF-Token": csrfToken } : {},
      }
    );
    if (!response.ok) {
      let detail = `HTTP ${response.status}: ${response.statusText}`;
      try {
        const errJson = await response.json();
        if (errJson.detail) {
          detail = typeof errJson.detail === "string" ? errJson.detail : JSON.stringify(errJson.detail);
        }
      } catch {
        // Non-JSON response
      }
      throw new Error(detail);
    }
    return await response.json();
  },
  getPatientStudies: (patientId) => request(`/patients/${encodeURIComponent(patientId)}/studies`),
  getStudyDetail: (studyId) => request(`/studies/${encodeURIComponent(studyId)}`),
  getStudyDownloadUrl: (studyId) => `${API_BASE_URL}/studies/${encodeURIComponent(studyId)}/download`,
  getStudyWaveform: (studyId) => request(`/studies/${encodeURIComponent(studyId)}/waveform`),
  runStudyAnalysis: (studyId, payload = {}) =>
    request(`/studies/${encodeURIComponent(studyId)}/analyses`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getStudyAnalyses: (studyId) => request(`/studies/${encodeURIComponent(studyId)}/analyses`),
  getPatientAnalyses: (patientId) => request(`/patients/${encodeURIComponent(patientId)}/analyses`),
  getAnalysisDetail: (analysisId) => request(`/analyses/${encodeURIComponent(analysisId)}`),
  getAnalysisExplanation: (analysisId) => request(`/analyses/${encodeURIComponent(analysisId)}/explanation`),
  createMedicalReport: (analysisId, payload = {}) =>
    request(`/analyses/${encodeURIComponent(analysisId)}/reports`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getPatientReports: (patientId) => request(`/patients/${encodeURIComponent(patientId)}/reports`),
  getStudyReports: (studyId) => request(`/studies/${encodeURIComponent(studyId)}/reports`),
  getMedicalReport: (reportId) => request(`/reports/${encodeURIComponent(reportId)}`),
  updateMedicalReport: (reportId, payload) =>
    request(`/reports/${encodeURIComponent(reportId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  finalizeMedicalReport: (reportId, expectedVersion) =>
    request(`/reports/${encodeURIComponent(reportId)}/finalize`, {
      method: "POST",
      body: JSON.stringify({ expected_version: expectedVersion }),
    }),
  downloadMedicalReportPdf: async (reportId) => {
    const response = await fetch(
      `${API_BASE_URL}/reports/${encodeURIComponent(reportId)}/pdf`,
      {
        method: "GET",
        credentials: "include",
      }
    );
    if (!response.ok) {
      let detail = `HTTP ${response.status}: ${response.statusText}`;
      try {
        const errJson = await response.json();
        if (errJson.detail) {
          detail =
            typeof errJson.detail === "string"
              ? errJson.detail
              : JSON.stringify(errJson.detail);
        }
      } catch {
        // Non-JSON error response
      }
      const err = new Error(detail);
      err.status = response.status;
      throw err;
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `ecg_report_${reportId}.pdf`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  },
  createReportShare: (reportId, payload) =>
    request(`/reports/${encodeURIComponent(reportId)}/shares`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getReportShares: (reportId) => request(`/reports/${encodeURIComponent(reportId)}/shares`),
  getShareInbox: () => request("/shares/inbox"),
  getSentShares: () => request("/shares/sent"),
  openShare: (shareId) =>
    request(`/shares/${encodeURIComponent(shareId)}/open`, {
      method: "POST",
    }),
  acknowledgeShare: (shareId) =>
    request(`/shares/${encodeURIComponent(shareId)}/acknowledge`, {
      method: "POST",
    }),
  revokeShare: (shareId, expectedVersion) =>
    request(`/shares/${encodeURIComponent(shareId)}/revoke`, {
      method: "POST",
      body: JSON.stringify({ expected_version: expectedVersion }),
    }),
  downloadSharePdf: async (shareId) => {
    const response = await fetch(
      `${API_BASE_URL}/shares/${encodeURIComponent(shareId)}/pdf`,
      {
        method: "GET",
        credentials: "include",
      }
    );
    if (!response.ok) {
      let detail = `HTTP ${response.status}: ${response.statusText}`;
      try {
        const errJson = await response.json();
        if (errJson.detail) {
          detail =
            typeof errJson.detail === "string"
              ? errJson.detail
              : JSON.stringify(errJson.detail);
        }
      } catch {
        // Non-JSON error response
      }
      const err = new Error(detail);
      err.status = response.status;
      throw err;
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `shared_ecg_report_${shareId}.pdf`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  },
};
