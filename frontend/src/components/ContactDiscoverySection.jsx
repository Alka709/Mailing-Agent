import { useEffect, useState } from "react";

const DEPARTMENT_OPTIONS = [
  "executive",
  "management",
  "operations",
  "sales",
  "marketing",
  "finance",
  "it",
];

const SENIORITY_OPTIONS = ["executive", "senior", "junior"];

function renderVerificationBadge(status) {
  switch (status) {
    case "valid":
      return <span className="badge badge-success">Valid (Verified)</span>;
    case "accept_all":
      return <span className="badge badge-warning">Accept All (Unverified)</span>;
    case "invalid":
      return <span className="badge badge-error">Invalid</span>;
    default:
      return <span className="badge badge-muted">Unknown (Unverified)</span>;
  }
}

function renderEmailSources(emailRecord) {
  const provenance = emailRecord?.provenance;
  if (!provenance) {
    return <span className="subtext">—</span>;
  }

  const sources = Array.isArray(provenance.sources) ? provenance.sources : [];
  const methodLabel = provenance.method === "email-finder" ? "Email Finder" : "Domain Search";

  if (sources.length === 0) {
    return <span className="subtext">{methodLabel}</span>;
  }

  return (
    <div className="source-links-cell">
      <span className="subtext">{methodLabel}:</span>{" "}
      {sources.slice(0, 2).map((src, idx) =>
        src.uri ? (
          <span key={`${src.uri}-${idx}`}>
            {idx > 0 ? ", " : ""}
            <a
              href={src.uri}
              target="_blank"
              rel="noopener noreferrer"
              className="domain-link"
            >
              {src.domain || "Source"}
            </a>
          </span>
        ) : (
          <span key={idx} className="subtext">
            {idx > 0 ? ", " : ""}
            {src.domain || "Web source"}
          </span>
        )
      )}
    </div>
  );
}

export default function ContactDiscoverySection({
  selectedCompanies,
  contactResults,
  latestRunCompanyIds = [],
  isDiscovering,
  errorMessage,
  statusNotice,
  onFindContacts,
  onToggleContactSelection,
}) {
  const [targetJobTitles, setTargetJobTitles] = useState("");
  const [departments, setDepartments] = useState([]);
  const [seniorities, setSeniorities] = useState([]);
  const [maxContacts, setMaxContacts] = useState("5");
  const [validationError, setValidationError] = useState("");
  const [expandedCompanyIds, setExpandedCompanyIds] = useState({});

  useEffect(() => {
    if (!latestRunCompanyIds || latestRunCompanyIds.length === 0) {
      return;
    }
    setExpandedCompanyIds((prev) => {
      const next = { ...prev };
      for (const id of latestRunCompanyIds) {
        next[id] = true;
      }
      return next;
    });
  }, [latestRunCompanyIds]);

  function toggleListValue(setter, value) {
    setter((prev) =>
      prev.includes(value) ? prev.filter((item) => item !== value) : [...prev, value]
    );
  }

  function isCompanyExpanded(companyId, index) {
    if (companyId in expandedCompanyIds) {
      return expandedCompanyIds[companyId];
    }
    return index === 0;
  }

  function toggleExpand(companyId, index) {
    const current = isCompanyExpanded(companyId, index);
    setExpandedCompanyIds((prev) => ({ ...prev, [companyId]: !current }));
  }

  function handleSubmit(event) {
    event.preventDefault();
    setValidationError("");

    if (selectedCompanies.length === 0) {
      setValidationError("Select at least one company from the table above.");
      return;
    }

    const parsedLimit = maxContacts.trim() ? Number.parseInt(maxContacts.trim(), 10) : 5;
    if (Number.isNaN(parsedLimit) || parsedLimit < 1 || parsedLimit > 25) {
      setValidationError("Maximum contacts per company must be between 1 and 25.");
      return;
    }

    onFindContacts({
      company_ids: selectedCompanies.map((c) => c.id),
      target_job_titles: targetJobTitles.trim() || null,
      departments: departments.length > 0 ? departments : null,
      seniority_levels: seniorities.length > 0 ? seniorities : null,
      max_contacts_per_company: parsedLimit,
    });
  }

  const allContacts = contactResults.flatMap((group) => group.contacts || []);
  const selectedForEmailCount = allContacts.filter((c) => c.is_selected).length;

  return (
    <section className="card contact-discovery-card" aria-label="Contact Discovery">
      <div className="card-header">
        <h2>Contact Discovery</h2>
        <p>
          Select companies in the table above to discover and verify decision-makers via Hunter.io.
          Selected: <strong>{selectedCompanies.length}</strong>{" "}
          {selectedCompanies.length === 1 ? "company" : "companies"}.
        </p>
      </div>

      <form className="contact-filters-form" onSubmit={handleSubmit} noValidate>
        {validationError && (
          <div className="alert alert-error" role="alert">
            {validationError}
          </div>
        )}

        <div className="form-grid">
          <div className="form-field">
            <label htmlFor="targetJobTitles">Target Job Titles (optional)</label>
            <input
              id="targetJobTitles"
              type="text"
              placeholder="e.g. CEO, Operations Manager, Procurement Head"
              value={targetJobTitles}
              onChange={(e) => setTargetJobTitles(e.target.value)}
              disabled={isDiscovering}
            />
          </div>

          <div className="form-field">
            <label htmlFor="maxContactsPerCompany">Max Contacts per Company (optional)</label>
            <input
              id="maxContactsPerCompany"
              type="number"
              min="1"
              max="25"
              value={maxContacts}
              onChange={(e) => setMaxContacts(e.target.value)}
              disabled={isDiscovering}
            />
          </div>
        </div>

        <div className="chip-groups">
          <div className="form-field">
            <label>Departments (optional)</label>
            <div className="chip-list">
              {DEPARTMENT_OPTIONS.map((dept) => (
                <label key={dept} className="chip-checkbox">
                  <input
                    type="checkbox"
                    checked={departments.includes(dept)}
                    onChange={() => toggleListValue(setDepartments, dept)}
                    disabled={isDiscovering}
                  />
                  <span>{dept}</span>
                </label>
              ))}
            </div>
          </div>

          <div className="form-field">
            <label>Seniority Levels (optional)</label>
            <div className="chip-list">
              {SENIORITY_OPTIONS.map((level) => (
                <label key={level} className="chip-checkbox">
                  <input
                    type="checkbox"
                    checked={seniorities.includes(level)}
                    onChange={() => toggleListValue(setSeniorities, level)}
                    disabled={isDiscovering}
                  />
                  <span>{level}</span>
                </label>
              ))}
            </div>
          </div>
        </div>

        <div className="form-actions-split">
          <div className="subtext">
            {selectedForEmailCount > 0 ? (
              <span>
                <strong>{selectedForEmailCount}</strong>{" "}
                {selectedForEmailCount === 1 ? "contact" : "contacts"} selected for Email
                Personalization
              </span>
            ) : (
              <span>Select relevant contacts below for the next Email Personalization stage.</span>
            )}
          </div>

          <button
            type="submit"
            className="btn btn-primary"
            disabled={isDiscovering || selectedCompanies.length === 0}
          >
            {isDiscovering ? "Finding Contacts..." : "Find Contacts"}
          </button>
        </div>
      </form>

      {errorMessage && (
        <div className="alert alert-error" role="alert">
          <strong>Contact discovery failed:</strong> {errorMessage}
        </div>
      )}

      {statusNotice && (
        <div className="alert alert-info" role="status">
          {statusNotice}
        </div>
      )}

      {isDiscovering ? (
        <div className="empty-state">
          Querying Hunter.io and verifying relevant decision-maker contacts...
        </div>
      ) : contactResults.length === 0 ? (
        <div className="empty-state">
          Select one or more companies above and click <strong>Find Contacts</strong> to view
          discovered contacts.
        </div>
      ) : (
        <div className="company-contacts-list">
          {contactResults.map((group, index) => {
            const expanded = isCompanyExpanded(group.company_id, index);
            const contactCount = group.contacts?.length || 0;
            const statusBadgeClass =
              group.status === "completed"
                ? "badge-success"
                : group.status === "failed"
                ? "badge-error"
                : "badge-muted";

            return (
              <div className="company-contacts-group" key={group.company_id}>
                <div className="company-contacts-header">
                  <div>
                    <div className="company-name">
                      {group.company_name}{" "}
                      {group.domain ? <span className="subtext">({group.domain})</span> : null}
                    </div>
                    <div className="subtext">
                      {contactCount} {contactCount === 1 ? "contact" : "contacts"} found
                    </div>
                  </div>

                  <div className="company-contacts-actions">
                    <span className={`badge ${statusBadgeClass}`}>{group.status}</span>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => toggleExpand(group.company_id, index)}
                    >
                      {expanded ? "Collapse" : "Expand"}
                    </button>
                  </div>
                </div>

                {expanded && (
                  <div className="company-contacts-body">
                    {group.status === "failed" ? (
                      <div className="alert alert-error">
                        {group.error_message || "Failed to discover contacts for this company."}
                      </div>
                    ) : contactCount === 0 ? (
                      <div className="empty-state compact-empty">
                        No relevant contacts found for this company with the selected filters.
                      </div>
                    ) : (
                      <div className="table-wrapper">
                        <table>
                          <thead>
                            <tr>
                              <th className="checkbox-col">Use</th>
                              <th>Contact Name</th>
                              <th>Job Title</th>
                              <th>Department</th>
                              <th>Seniority</th>
                              <th>Professional Email</th>
                              <th>Verification</th>
                              <th>Email Source</th>
                            </tr>
                          </thead>
                          <tbody>
                            {group.contacts.map((contact) => {
                              const primaryEmail = contact.emails?.[0];
                              return (
                                <tr
                                  key={contact.id}
                                  className={contact.is_selected ? "row-selected" : ""}
                                >
                                  <td className="checkbox-col">
                                    <input
                                      type="checkbox"
                                      aria-label={`Select contact ${contact.full_name || primaryEmail?.email || contact.id}`}
                                      checked={Boolean(contact.is_selected)}
                                      onChange={(e) =>
                                        onToggleContactSelection(contact.id, e.target.checked)
                                      }
                                    />
                                  </td>
                                  <td>
                                    <div className="company-name">{contact.full_name || "—"}</div>
                                  </td>
                                  <td>{contact.job_title || "—"}</td>
                                  <td>{contact.department || "—"}</td>
                                  <td>{contact.seniority || "—"}</td>
                                  <td>
                                    {primaryEmail ? (
                                      <div>
                                        <div>{primaryEmail.email}</div>
                                        {primaryEmail.email_type ? (
                                          <div className="subtext">{primaryEmail.email_type}</div>
                                        ) : null}
                                      </div>
                                    ) : (
                                      "—"
                                    )}
                                  </td>
                                  <td>
                                    {primaryEmail
                                      ? renderVerificationBadge(primaryEmail.verification_status)
                                      : "—"}
                                  </td>
                                  <td>{renderEmailSources(primaryEmail)}</td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
