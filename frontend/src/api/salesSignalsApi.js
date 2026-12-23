const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

async function parseErrorResponse(response) {
  try {
    const payload = await response.json();
    if (typeof payload?.detail === "string") {
      return payload.detail;
    }
    if (Array.isArray(payload?.detail)) {
      return payload.detail.map((err) => err.msg || JSON.stringify(err)).join("; ");
    }
  } catch {
    // Fallback to status text
  }
  return `Request failed with status ${response.status}`;
}

export async function fetchSignalAutocomplete(field, query, limit = 15) {
  const response = await fetch(`${API_BASE_URL}/api/sales-signals/autocomplete`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ field, query, limit }),
  });
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response));
  }
  return response.json();
}

export async function runSalesSignalSearch(payload) {
  const response = await fetch(`${API_BASE_URL}/api/sales-signals/search`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response));
  }
  return response.json();
}

export async function fetchSavedSignalSearches(limit = 25) {
  const response = await fetch(`${API_BASE_URL}/api/sales-signals/searches?limit=${limit}`);
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response));
  }
  return response.json();
}

export async function fetchSavedSignalSearchDetail(searchId) {
  const response = await fetch(`${API_BASE_URL}/api/sales-signals/searches/${searchId}`);
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response));
  }
  return response.json();
}

export function getSalesSignalCsvExportUrl(searchId) {
  return `${API_BASE_URL}/api/sales-signals/searches/${searchId}/export`;
}

export async function quoteSignalContactReveal(payload) {
  const response = await fetch(`${API_BASE_URL}/api/sales-signals/contacts/reveal-quote`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response));
  }
  return response.json();
}

export async function confirmSignalContactReveal(payload) {
  const response = await fetch(`${API_BASE_URL}/api/sales-signals/contacts/reveal`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response));
  }
  return response.json();
}
