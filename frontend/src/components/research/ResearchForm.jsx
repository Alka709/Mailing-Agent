import { useState } from "react";

function normalizeWebsiteInput(raw) {
  const trimmed = raw.trim();
  if (!trimmed) {
    return { error: "Website URL cannot be empty." };
  }
  let parsed;
  try {
    parsed = new URL(trimmed);
  } catch {
    return { error: `Invalid URL "${trimmed}". Include http:// or https://.` };
  }

  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    return { error: `URL "${trimmed}" must use http:// or https://.` };
  }

  const host = parsed.hostname.toLowerCase();
  if (
    !host ||
    !host.includes(".") ||
    host === "localhost" ||
    host.endsWith(".local") ||
    host.endsWith(".internal") ||
    /^(127\.|10\.|192\.168\.|169\.254\.|0\.)/.test(host)
  ) {
    return { error: `Invalid or internal host "${host}" is not allowed.` };
  }

  const normalizedDomain = host.startsWith("www.") ? host.slice(4) : host;
  return { url: trimmed, normalizedDomain };
}

export default function ResearchForm({ onSubmit, isSubmitting }) {
  const [websites, setWebsites] = useState([""]);
  const [validationError, setValidationError] = useState("");
  const [duplicateNotice, setDuplicateNotice] = useState("");

  function handleWebsiteChange(index, value) {
    setWebsites((prev) => prev.map((item, idx) => (idx === index ? value : item)));
    if (validationError) setValidationError("");
    if (duplicateNotice) setDuplicateNotice("");
  }

  function handleAddField() {
    setWebsites((prev) => [...prev, ""]);
  }

  function handleRemoveField(index) {
    setWebsites((prev) => (prev.length > 1 ? prev.filter((_, idx) => idx !== index) : prev));
  }

  function handleReset() {
    setWebsites([""]);
    setValidationError("");
    setDuplicateNotice("");
  }

  function handleSubmit(event) {
    event.preventDefault();
    setValidationError("");
    setDuplicateNotice("");

    const nonEmpty = websites.map((w) => w.trim()).filter(Boolean);
    if (nonEmpty.length === 0) {
      setValidationError("Enter at least one company website URL.");
      return;
    }

    const uniqueUrls = [];
    const seenDomains = new Set();
    const duplicates = [];

    for (const entry of nonEmpty) {
      const checked = normalizeWebsiteInput(entry);
      if (checked.error) {
        setValidationError(checked.error);
        return;
      }
      if (seenDomains.has(checked.normalizedDomain)) {
        duplicates.push(checked.normalizedDomain);
        continue;
      }
      seenDomains.add(checked.normalizedDomain);
      uniqueUrls.push(checked.url);
    }

    if (duplicates.length > 0) {
      setDuplicateNotice(`Duplicate domains skipped: ${duplicates.join(", ")}`);
    }

    onSubmit(uniqueUrls);
  }

  return (
    <form className="card filter-form" onSubmit={handleSubmit} noValidate>
      <div className="card-header">
        <h2>Company Website Research</h2>
        <p>
          Submit one or more company website URLs. Jarvis will crawl each site, run external web
          research, and generate independent intelligence reports.
        </p>
      </div>

      {validationError && (
        <div className="alert alert-error" role="alert">
          {validationError}
        </div>
      )}

      {duplicateNotice && (
        <div className="alert alert-info" role="status">
          {duplicateNotice}
        </div>
      )}

      <div className="url-list">
        {websites.map((url, index) => (
          <div className="url-row" key={index}>
            <div className="form-field url-input-wrap">
              <label htmlFor={`website-${index}`}>
                Company Website #{index + 1} <span className="required">*</span>
              </label>
              <input
                id={`website-${index}`}
                type="url"
                placeholder="https://example.com"
                value={url}
                onChange={(e) => handleWebsiteChange(index, e.target.value)}
                disabled={isSubmitting}
              />
            </div>
            {websites.length > 1 && (
              <button
                type="button"
                className="btn btn-secondary btn-remove"
                onClick={() => handleRemoveField(index)}
                disabled={isSubmitting}
              >
                Remove
              </button>
            )}
          </div>
        ))}
      </div>

      <div className="form-actions-split">
        <button
          type="button"
          className="btn btn-secondary"
          onClick={handleAddField}
          disabled={isSubmitting || websites.length >= 25}
        >
          + Add Website
        </button>

        <div className="form-actions">
          <button
            type="button"
            className="btn btn-secondary"
            onClick={handleReset}
            disabled={isSubmitting}
          >
            Clear
          </button>
          <button type="submit" className="btn btn-primary" disabled={isSubmitting}>
            {isSubmitting ? "Starting Research..." : "Start Research"}
          </button>
        </div>
      </div>
    </form>
  );
}
