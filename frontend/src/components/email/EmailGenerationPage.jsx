import { useEffect, useState } from "react";
import {
  deleteEmailDraft,
  fetchEmailDrafts,
  fetchResearchedCompanies,
  generateColdEmail,
  saveEmailDraft,
  updateEmailDraft,
} from "../../api/emailGenerationApi";

const CAMPAIGN_FOCUS_STORAGE_KEY = "jarvis_email_campaign_focus";

export default function EmailGenerationPage() {
  const [companies, setCompanies] = useState([]);
  const [selectedResearchId, setSelectedResearchId] = useState("");
  const [isLoadingCompanies, setIsLoadingCompanies] = useState(true);

  const [recipientFirstName, setRecipientFirstName] = useState("");
  const [recipientJobTitle, setRecipientJobTitle] = useState("");
  const [campaignFocus, setCampaignFocus] = useState(() => {
    try {
      return sessionStorage.getItem(CAMPAIGN_FOCUS_STORAGE_KEY) || "";
    } catch {
      return "";
    }
  });
  const [regenerationNote, setRegenerationNote] = useState("");

  const [isGenerating, setIsGenerating] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [result, setResult] = useState(null);

  const [editableSubject, setEditableSubject] = useState("");
  const [editableBody, setEditableBody] = useState("");
  const [copyFeedback, setCopyFeedback] = useState("");

  const [drafts, setDrafts] = useState([]);
  const [activeDraftId, setActiveDraftId] = useState(null);
  const [isSavingDraft, setIsSavingDraft] = useState(false);
  const [draftFeedback, setDraftFeedback] = useState("");

  useEffect(() => {
    let cancelled = false;
    async function loadInitialData() {
      setIsLoadingCompanies(true);
      try {
        const [companyList, draftList] = await Promise.all([
          fetchResearchedCompanies(100),
          fetchEmailDrafts(100).catch(() => []),
        ]);
        if (!cancelled && Array.isArray(companyList)) {
          setCompanies(companyList);
          if (companyList.length > 0) {
            setSelectedResearchId(companyList[0].id);
          }
        }
        if (!cancelled && Array.isArray(draftList)) {
          setDrafts(draftList);
        }
      } catch (error) {
        if (!cancelled) {
          setErrorMessage(error.message || "Failed to load researched companies.");
        }
      } finally {
        if (!cancelled) {
          setIsLoadingCompanies(false);
        }
      }
    }
    loadInitialData();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    try {
      if (campaignFocus) {
        sessionStorage.setItem(CAMPAIGN_FOCUS_STORAGE_KEY, campaignFocus);
      } else {
        sessionStorage.removeItem(CAMPAIGN_FOCUS_STORAGE_KEY);
      }
    } catch {
      // Ignore sessionStorage errors
    }
  }, [campaignFocus]);

  const selectedCompany = companies.find((item) => item.id === selectedResearchId) || null;

  function handleSelectCompany(researchId) {
    setSelectedResearchId(researchId);
    setResult(null);
    setActiveDraftId(null);
    setEditableSubject("");
    setEditableBody("");
    setErrorMessage("");
    setCopyFeedback("");
    setDraftFeedback("");
  }

  async function runGeneration(noteOverride = null) {
    if (!selectedResearchId) {
      setErrorMessage("Please select a researched company first.");
      return;
    }

    setIsGenerating(true);
    setErrorMessage("");
    setCopyFeedback("");
    setDraftFeedback("");

    try {
      const response = await generateColdEmail({
        research_id: selectedResearchId,
        recipient_first_name: recipientFirstName.trim() || null,
        recipient_job_title: recipientJobTitle.trim() || null,
        regeneration_note: (noteOverride ?? regenerationNote).trim() || null,
        campaign_focus: campaignFocus.trim() || null,
      });

      setResult(response);
      setActiveDraftId(null);
      if (!response.skip) {
        setEditableSubject(response.subject || "");
        setEditableBody(response.email_body || "");
      } else {
        setEditableSubject("");
        setEditableBody("");
      }
    } catch (error) {
      setErrorMessage(error.message || "Failed to generate cold email.");
    } finally {
      setIsGenerating(false);
    }
  }

  async function handleSaveDraft() {
    if (!result || result.skip) {
      return;
    }
    if (!editableSubject.trim() || !editableBody.trim()) {
      setErrorMessage("Subject and email body cannot be empty when saving a draft.");
      return;
    }

    setIsSavingDraft(true);
    setErrorMessage("");
    setDraftFeedback("");

    try {
      if (activeDraftId) {
        const updated = await updateEmailDraft(activeDraftId, {
          subject: editableSubject.trim(),
          email_body: editableBody.trim(),
          recipient_first_name: recipientFirstName.trim() || null,
          recipient_job_title: recipientJobTitle.trim() || null,
        });
        setDrafts((prev) => [updated, ...prev.filter((d) => d.id !== updated.id)]);
        setDraftFeedback("Draft updated in database!");
      } else {
        const saved = await saveEmailDraft({
          research_id: result.research_id,
          company_name: result.company_name,
          recipient_first_name: recipientFirstName.trim() || null,
          recipient_job_title: recipientJobTitle.trim() || null,
          campaign_focus: result.campaign_focus ?? (campaignFocus.trim() || null),
          subject: editableSubject.trim(),
          email_body: editableBody.trim(),
          personalization_hook: result.personalization_hook,
          selected_service: result.selected_service,
          proof_point: result.proof_point,
          quality_check: result.quality_check,
        });
        setActiveDraftId(saved.id);
        setDrafts((prev) => [saved, ...prev]);
        setDraftFeedback("Draft saved to database!");
      }
      setTimeout(() => setDraftFeedback(""), 3000);
    } catch (error) {
      setErrorMessage(error.message || "Failed to save email draft.");
    } finally {
      setIsSavingDraft(false);
    }
  }

  function handleLoadDraft(draft) {
    setSelectedResearchId(draft.research_id);
    setRecipientFirstName(draft.recipient_first_name || "");
    setRecipientJobTitle(draft.recipient_job_title || "");
    setResult({
      skip: false,
      research_id: draft.research_id,
      company_name: draft.company_name,
      campaign_focus: draft.campaign_focus || null,
      subject: draft.subject,
      email_body: draft.email_body,
      personalization_hook: draft.personalization_hook,
      selected_service: draft.selected_service,
      proof_point: draft.proof_point,
      quality_check: draft.quality_check,
    });
    setEditableSubject(draft.subject);
    setEditableBody(draft.email_body);
    setActiveDraftId(draft.id);
    setErrorMessage("");
    setCopyFeedback("");
    setDraftFeedback("");
  }

  async function handleDeleteDraft(draftId) {
    setErrorMessage("");
    try {
      await deleteEmailDraft(draftId);
      setDrafts((prev) => prev.filter((d) => d.id !== draftId));
      if (activeDraftId === draftId) {
        setActiveDraftId(null);
      }
    } catch (error) {
      setErrorMessage(error.message || "Failed to delete saved draft.");
    }
  }

  async function handleCopyEmail() {
    const content = `Subject: ${editableSubject}\n\n${editableBody}`;
    try {
      await navigator.clipboard.writeText(content);
      setCopyFeedback("Email copied!");
      setTimeout(() => setCopyFeedback(""), 2500);
    } catch {
      setCopyFeedback("Clipboard copy failed.");
    }
  }

  return (
    <>
      <header className="app-header">
        <div>
          <span className="eyebrow">Jarvis Outbound Pipeline</span>
          <h1>Email Generation</h1>
        </div>
      </header>

      <div className="main-content">
        <section className="card filter-form" aria-label="Select researched company">
          <div className="card-header">
            <h2>Select Researched Company</h2>
            <p>
              Choose a company already analyzed by the Research Agent. Jarvis will combine its
              research report, Jaarvis product-marketing context, and the cold-email writing skill.
            </p>
          </div>

          {isLoadingCompanies ? (
            <div className="empty-state">Loading researched companies...</div>
          ) : companies.length === 0 ? (
            <div className="empty-state">
              No researched companies found yet. Run the <strong>Research Agent</strong> first to
              generate company research reports.
            </div>
          ) : (
            <>
              <div className="form-grid">
                <div className="form-field">
                  <label htmlFor="researchedCompany">
                    Researched Company <span className="required">*</span>
                  </label>
                  <select
                    id="researchedCompany"
                    value={selectedResearchId}
                    onChange={(e) => handleSelectCompany(e.target.value)}
                    disabled={isGenerating}
                  >
                    {companies.map((company) => (
                      <option key={company.id} value={company.id}>
                        {company.company_name || company.normalized_domain} ({company.normalized_domain})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="form-field">
                  <label htmlFor="recipientFirstName">Recipient First Name (optional)</label>
                  <input
                    id="recipientFirstName"
                    type="text"
                    placeholder="Leave blank to use {{first_name}} if needed"
                    value={recipientFirstName}
                    onChange={(e) => setRecipientFirstName(e.target.value)}
                    disabled={isGenerating}
                  />
                </div>

                <div className="form-field">
                  <label htmlFor="recipientJobTitle">Recipient Job Title (optional)</label>
                  <input
                    id="recipientJobTitle"
                    type="text"
                    placeholder="e.g. Operations Manager, CEO"
                    value={recipientJobTitle}
                    onChange={(e) => setRecipientJobTitle(e.target.value)}
                    disabled={isGenerating}
                  />
                </div>
              </div>

              <div className="form-field">
                <label htmlFor="campaignFocus">Campaign focus (optional)</label>
                <textarea
                  id="campaignFocus"
                  rows={2}
                  maxLength={500}
                  placeholder="e.g. AI solutions: chatbots, workflow automation, document processing"
                  value={campaignFocus}
                  onChange={(e) => setCampaignFocus(e.target.value)}
                  disabled={isGenerating}
                />
              </div>

              {selectedCompany && (
                <div className="selected-company-preview">
                  <div className="preview-title">
                    <strong>{selectedCompany.company_name || selectedCompany.normalized_domain}</strong>
                    <span className="subtext"> · {selectedCompany.website}</span>
                  </div>
                  <p className="subtext">
                    {selectedCompany.company_overview || "No overview summary available."}
                  </p>
                </div>
              )}

              <div className="form-actions">
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={isGenerating || !selectedResearchId}
                  onClick={() => runGeneration("")}
                >
                  {isGenerating ? "Generating Email..." : "Generate Email"}
                </button>
              </div>
            </>
          )}
        </section>

        {errorMessage && (
          <div className="alert alert-error" role="alert">
            <strong>Action failed:</strong> {errorMessage}
          </div>
        )}

        {result && result.skip && (
          <section className="card" aria-label="Company skipped">
            <div className="summary-top">
              <div>
                <div className="report-eyebrow">Outreach Decision · {result.company_name}</div>
                <h3>Company Skipped</h3>
              </div>
              <span className="badge badge-warning">Skipped</span>
            </div>
            <div className="alert alert-warning">
              <strong>Reason:</strong> {result.reason}
              {result.campaign_focus && (
                <div className="subtext" style={{ marginTop: "0.35rem" }}>
                  <strong>Campaign Focus:</strong> {result.campaign_focus}
                </div>
              )}
            </div>
          </section>
        )}

        {result && !result.skip && (
          <section className="card email-output-card" aria-label="Generated cold email">
            <div className="report-header">
              <div>
                <div className="report-eyebrow">
                  {activeDraftId ? "Saved Draft" : "Generated Outreach Draft"}
                </div>
                <h2>{result.company_name}</h2>
                {result.quality_check && (
                  <div className="subtext">
                    Quality Check:{" "}
                    <span
                      className={`badge ${
                        result.quality_check?.passed ? "badge-success" : "badge-warning"
                      }`}
                    >
                      {result.quality_check?.passed ? "Passed" : "Review Notes"}
                    </span>{" "}
                    · Core Pitch Words: <strong>{result.quality_check?.word_count ?? 0}</strong>
                  </div>
                )}
              </div>

              <div className="report-header-actions-wrap">
                <div className="report-header-actions">
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={isSavingDraft || isGenerating}
                    onClick={handleSaveDraft}
                  >
                    {isSavingDraft
                      ? "Saving..."
                      : activeDraftId
                      ? "Update Draft"
                      : "Save Draft"}
                  </button>
                  <button type="button" className="btn btn-secondary" onClick={handleCopyEmail}>
                    Copy Email
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    disabled={isGenerating}
                    onClick={() => runGeneration()}
                  >
                    {isGenerating ? "Regenerating..." : "Regenerate"}
                  </button>
                </div>
                {(copyFeedback || draftFeedback) && (
                  <div className="copy-feedback copy-feedback-success" role="status">
                    {draftFeedback || copyFeedback}
                  </div>
                )}
              </div>
            </div>

            <div className="email-metadata-grid">
              <div className="report-section">
                <h3>Personalization Hook Used</h3>
                <p>{result.personalization_hook || "—"}</p>
              </div>
              <div className="report-section">
                <h3>Jaarvis Service Selected</h3>
                <p>{result.selected_service || "—"}</p>
              </div>
              <div className="report-section">
                <h3>Proof Point Used</h3>
                <p>{result.proof_point || "None used"}</p>
              </div>
              <div className="report-section">
                <h3>Campaign Focus Used</h3>
                <p>{result.campaign_focus || "None"}</p>
              </div>
            </div>

            {result.quality_check?.issues?.length > 0 && (
              <div className="alert alert-warning">
                <strong>Quality Check Notes:</strong> {result.quality_check.issues.join(" ")}
              </div>
            )}

            <div className="email-editor">
              <div className="form-field">
                <label htmlFor="emailSubject">Subject Line (editable)</label>
                <input
                  id="emailSubject"
                  type="text"
                  value={editableSubject}
                  onChange={(e) => setEditableSubject(e.target.value)}
                />
              </div>

              <div className="form-field">
                <label htmlFor="emailBody">Email Body (editable)</label>
                <textarea
                  id="emailBody"
                  rows={12}
                  value={editableBody}
                  onChange={(e) => setEditableBody(e.target.value)}
                />
              </div>

              <div className="form-field">
                <label htmlFor="regenerationNote">Regeneration Note (optional)</label>
                <input
                  id="regenerationNote"
                  type="text"
                  placeholder="e.g. Try a different angle or shorter opening"
                  value={regenerationNote}
                  onChange={(e) => setRegenerationNote(e.target.value)}
                  disabled={isGenerating}
                />
              </div>
            </div>
          </section>
        )}

        <section className="card table-card" aria-label="Saved email drafts">
          <div className="table-header">
            <div>
              <h2>Saved Email Drafts ({drafts.length})</h2>
              <p>Drafts saved to PostgreSQL for review, editing, and future outreach.</p>
            </div>
          </div>

          {drafts.length === 0 ? (
            <div className="empty-state">
              No saved drafts yet. Generate an email above and click <strong>Save Draft</strong>.
            </div>
          ) : (
            <div className="table-wrapper">
              <table>
                <thead>
                  <tr>
                    <th>Company</th>
                    <th>Subject</th>
                    <th>Recipient</th>
                    <th>Updated</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {drafts.map((draft) => (
                    <tr
                      key={draft.id}
                      className={activeDraftId === draft.id ? "row-selected" : ""}
                    >
                      <td>
                        <div className="company-name">{draft.company_name}</div>
                        <div className="subtext">{draft.selected_service || "—"}</div>
                        {draft.campaign_focus && (
                          <div className="subtext">Focus: {draft.campaign_focus}</div>
                        )}
                      </td>
                      <td>{draft.subject}</td>
                      <td className="subtext">
                        {[draft.recipient_first_name, draft.recipient_job_title]
                          .filter(Boolean)
                          .join(" · ") || "—"}
                      </td>
                      <td className="subtext">
                        {new Date(draft.updated_at).toLocaleString()}
                      </td>
                      <td>
                        <div className="report-header-actions">
                          <button
                            type="button"
                            className={`btn btn-sm ${
                              activeDraftId === draft.id ? "btn-primary" : "btn-secondary"
                            }`}
                            onClick={() => handleLoadDraft(draft)}
                          >
                            {activeDraftId === draft.id ? "Editing" : "Edit"}
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm btn-secondary"
                            onClick={() => handleDeleteDraft(draft.id)}
                          >
                            Delete
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
