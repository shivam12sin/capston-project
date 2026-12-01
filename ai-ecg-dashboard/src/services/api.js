/**
 * API Service for ECG Capstone Backend.
 * Communicates with FastAPI server at http://127.0.0.1:8000.
 * Never embeds secrets or private keys in browser code.
 */

const API_BASE_URL = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

async function request(endpoint, options = {}) {
  const url = `${API_BASE_URL}${endpoint}`;
  const headers = {
    "Content-Type": "application/json",
    ...options.headers,
  };

  try {
    const response = await fetch(url, { ...options, headers });
    if (!response.ok) {
      let errorDetail = `HTTP ${response.status}: ${response.statusText}`;
      try {
        const errorJson = await response.json();
        if (errorJson.detail) {
          errorDetail = typeof errorJson.detail === "string" 
            ? errorJson.detail 
            : JSON.stringify(errorJson.detail);
        }
      } catch {
        // Response was not JSON
      }
      throw new Error(errorDetail);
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
  ingestPlaintextReport: (body) => request("/reports/ingest-plaintext", { method: "POST", body: JSON.stringify(body) }),
};
