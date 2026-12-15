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
    // Fallback to HTTP status text
  }
  return `Request failed with status ${response.status}`;
}

export async function runLeadDiscovery(filters) {
  const response = await fetch(`${API_BASE_URL}/api/discovery/search`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(filters),
  });

  if (!response.ok) {
    throw new Error(await parseErrorResponse(response));
  }
  return response.json();
}

export async function fetchDiscoveredCompanies(limit = 100) {
  const response = await fetch(`${API_BASE_URL}/api/discovery/companies?limit=${limit}`);
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response));
  }
  return response.json();
}

export async function discoverCompanyContacts(payload) {
  const response = await fetch(`${API_BASE_URL}/api/discovery/contacts/search`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response));
  }
  return response.json();
}

export async function fetchCompanyContacts(companyIds = []) {
  const params = new URLSearchParams();
  for (const id of companyIds) {
    params.append("company_ids", id);
  }
  const query = params.toString() ? `?${params.toString()}` : "";
  const response = await fetch(`${API_BASE_URL}/api/discovery/contacts${query}`);
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response));
  }
  return response.json();
}

export async function updateContactSelection(contactId, isSelected) {
  const response = await fetch(`${API_BASE_URL}/api/discovery/contacts/${contactId}/selection`, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ is_selected: isSelected }),
  });
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response));
  }
  return response.json();
}
