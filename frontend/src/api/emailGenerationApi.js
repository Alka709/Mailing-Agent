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

export async function fetchResearchedCompanies(limit = 100) {
  const response = await fetch(`${API_BASE_URL}/api/email-generation/companies?limit=${limit}`);
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response));
  }
  return response.json();
}

export async function generateColdEmail(payload) {
  const response = await fetch(`${API_BASE_URL}/api/email-generation/generate`, {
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

export async function fetchEmailDrafts(limit = 100) {
  const response = await fetch(`${API_BASE_URL}/api/email-generation/drafts?limit=${limit}`);
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response));
  }
  return response.json();
}

export async function saveEmailDraft(payload) {
  const response = await fetch(`${API_BASE_URL}/api/email-generation/drafts`, {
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

export async function updateEmailDraft(draftId, payload) {
  const response = await fetch(`${API_BASE_URL}/api/email-generation/drafts/${draftId}`, {
    method: "PATCH",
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

export async function deleteEmailDraft(draftId) {
  const response = await fetch(`${API_BASE_URL}/api/email-generation/drafts/${draftId}`, {
    method: "DELETE",
  });
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response));
  }
}

export async function generateEmailSequence(payload) {
  const response = await fetch(`${API_BASE_URL}/api/email-generation/sequences/generate`, {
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

export async function fetchEmailSequences(researchId = null, limit = 50) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (researchId) {
    params.set("research_id", researchId);
  }
  const response = await fetch(`${API_BASE_URL}/api/email-generation/sequences?${params.toString()}`);
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response));
  }
  return response.json();
}

export async function updateSequenceEmail(sequenceId, emailId, payload) {
  const response = await fetch(
    `${API_BASE_URL}/api/email-generation/sequences/${sequenceId}/emails/${emailId}`,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    }
  );
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response));
  }
  return response.json();
}

export async function regenerateSequenceEmail(sequenceId, emailId, payload) {
  const response = await fetch(
    `${API_BASE_URL}/api/email-generation/sequences/${sequenceId}/emails/${emailId}/regenerate`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    }
  );
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response));
  }
  return response.json();
}
