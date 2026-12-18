import { useEffect, useState } from "react";
import {
  deleteEmailDraft,
  fetchEmailDrafts,
  fetchEmailSequences,
  fetchResearchedCompanies,
  generateColdEmail,
  generateEmailSequence,
  regenerateSequenceEmail,
  saveEmailDraft,
  updateEmailDraft,
  updateSequenceEmail,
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

  const [isGeneratingSequence, setIsGeneratingSequence] = useState(false);
  const [sequenceResult, setSequenceResult] = useState(null);
  const [sequenceEdits, setSequenceEdits] = useState({});
  const [savingEmailId, setSavingEmailId] = useState(null);
  const [regeneratingEmailId, setRegeneratingEmailId] = useState(null);
  const [sequenceFeedback, setSequenceFeedback] = useState({});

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

  function initSequenceEdits(seq) {
    const map = {};
    for (const item of seq?.emails || []) {
      map[item.id] = {
        subject: item.subject || "",
        email_body: item.email_body || "",
      };
    }
    return map;
  }

  function handleSelectCompany(researchId) {
    setSelectedResearchId(researchId);
    setResult(null);
    setSequenceResult(null);
    setSequenceEdits({});
    setSequenceFeedback({});
    setActiveDraftId(null);
    setEditableSubject("");
    setEditableBody("");
    setErrorMessage("");
    setCopyFeedback("");
    setDraftFeedback("");
  }

  useEffect(() => {
    if (!selectedResearchId) {
      return undefined;
    }
    let cancelled = false;
    async function loadSavedSequence() {
      try {
        const list = await fetchEmailSequences(selectedResearchId, 10);
        if (!cancelled && Array.isArray(list) && list.length > 0) {
          setSequenceResult(list[0]);
          setSequenceEdits(initSequenceEdits(list[0]));
        }
      } catch {
        // Keep page responsive even if sequence history fetch fails
      }
    }
    loadSavedSequence();
    return () => {
      cancelled = true;
    };
  }, [selectedResearchId]);

  async function runSequenceGeneration() {
    if (!selectedResearchId) {
      setErrorMessage("Please select a researched company first.");
      return;
    }

    setIsGeneratingSequence(true);
    setErrorMessage("");
    setSequenceFeedback({});

    try {
      const response = await generateEmailSequence({
        research_id: selectedResearchId,
        recipient_first_name: recipientFirstName.trim() || null,
        recipient_job_title: recipientJobTitle.trim() || null,
        campaign_focus: campaignFocus.trim() || null,
        regeneration_note: regenerationNote.trim() || null,
      });
      setSequenceResult(response);
      if (!response.skip) {
        setSequenceEdits(initSequenceEdits(response));
      } else {
        setSequenceEdits({});
      }
    } catch (error) {
      setErrorMessage(error.message || "Failed to generate email sequence.");
    } finally {
      setIsGeneratingSequence(false);
    }
  }

  async function handleSaveSequenceEmail(emailItem) {
    if (!sequenceResult?.sequence_id) {
      return;
    }
    const edited = sequenceEdits[emailItem.id] || {
      subject: emailItem.subject,
      email_body: emailItem.email_body,
    };
    if (!edited.subject.trim() || !edited.email_body.trim()) {
      setErrorMessage("Subject and body cannot be empty.");
      return;
    }

    setSavingEmailId(emailItem.id);
    setErrorMessage("");
    try {
      const updated = await updateSequenceEmail(sequenceResult.sequence_id, emailItem.id, {
        subject: edited.subject.trim(),
        email_body: edited.email_body.trim(),
        version: emailItem.version,
      });
      setSequenceResult((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          emails: prev.emails.map((row) => (row.id === updated.id ? updated : row)),
        };
      });
      setSequenceEdits((prev) => ({
        ...prev,
        [updated.id]: { subject: updated.subject, email_body: updated.email_body },
      }));
      setSequenceFeedback((prev) => ({ ...prev, [updated.id]: "Saved!" }));
      setTimeout(() => {
        setSequenceFeedback((prev) => ({ ...prev, [updated.id]: "" }));
      }, 2500);
    } catch (error) {
      setErrorMessage(error.message || "Failed to save sequence email.");
    } finally {
      setSavingEmailId(null);
    }
  }

  async function handleRegenerateSequenceEmail(emailItem) {
    if (!sequenceResult?.sequence_id) {
      return;
    }
    setRegeneratingEmailId(emailItem.id);
    setErrorMessage("");
    try {
      const updatedSeq = await regenerateSequenceEmail(sequenceResult.sequence_id, emailItem.id, {
        version: emailItem.version,
        regeneration_note: regenerationNote.trim() || null,
      });
      setSequenceResult(updatedSeq);
      const regeneratedRow = (updatedSeq.emails || []).find((row) => row.id === emailItem.id);
      if (regeneratedRow) {
        setSequenceEdits((prev) => ({
          ...prev,
          [regeneratedRow.id]: {
            subject: regeneratedRow.subject || "",
            email_body: regeneratedRow.email_body || "",
          },
        }));
      }
      setSequenceFeedback((prev) => ({
        ...prev,
        [emailItem.id]:
          emailItem.step_number === 1
            ? "Step 1 regenerated (later steps flagged as may be outdated)."
            : "Regenerated!",
      }));
    } catch (error) {
      setErrorMessage(error.message || "Failed to regenerate sequence email.");
    } finally {
      setRegeneratingEmailId(null);
    }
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
                  disabled={isGenerating || isGeneratingSequence || !selectedResearchId}
                  onClick={() => runGeneration("")}
                >
                  {isGenerating ? "Generating Email..." : "Generate Initial Email"}
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={isGenerating || isGeneratingSequence || !selectedResearchId}
                  onClick={() => runSequenceGeneration()}
                >
                  {isGeneratingSequence ? "Generating Sequence..." : "Generate Full Sequence"}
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

        {sequenceResult && sequenceResult.skip && (
          <section className="card" aria-label="Sequence skipped">
            <div className="summary-top">
              <div>
                <div className="report-eyebrow">Sequence Decision · {sequenceResult.company_name}</div>
                <h3>Company Skipped for Sequence</h3>
              </div>
              <span className="badge badge-warning">Skipped</span>
            </div>
            <div className="alert alert-warning">
              <strong>Reason:</strong> {sequenceResult.reason}
              {sequenceResult.campaign_focus && (
                <div className="subtext" style={{ marginTop: "0.35rem" }}>
                  <strong>Campaign Focus:</strong> {sequenceResult.campaign_focus}
                </div>
              )}
            </div>
          </section>
        )}

        {sequenceResult && !sequenceResult.skip && (
          <section className="card email-output-card" aria-label="Generated email sequence">
            <div className="report-header">
              <div>
                <div className="report-eyebrow">
                  Multi-Step Sequence ({sequenceResult.emails?.length || 0} emails) · {sequenceResult.status}
                </div>
                <h2>{sequenceResult.company_name} — Email Sequence</h2>
                <div className="subtext">
                  <strong>Campaign Focus:</strong> {sequenceResult.campaign_focus || "None"} ·{" "}
                  <strong>Cadence:</strong>{" "}
                  {(sequenceResult.emails || [])
                    .map((item) =>
                      item.suggested_send_day_min === item.suggested_send_day_max
                        ? `Step ${item.step_number} (Day ${item.suggested_send_day_min})`
                        : `Step ${item.step_number} (Days ${item.suggested_send_day_min}-${item.suggested_send_day_max})`
                    )
                    .join(" → ")}
                </div>
              </div>
              <div className="report-header-actions">
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={isGeneratingSequence}
                  onClick={() => runSequenceGeneration()}
                >
                  {isGeneratingSequence ? "Regenerating Sequence..." : "Regenerate Full Sequence"}
                </button>
              </div>
            </div>

            {sequenceResult.angle_plan?.length > 0 && (
              <div className="selected-company-preview">
                <strong>Sequence Angle Plan</strong>
                <div className="subtext">
                  {sequenceResult.angle_plan.map((plan) => (
                    <div key={plan.step_number}>
                      <strong>
                        Step {plan.step_number} ({plan.email_type}):
                      </strong>{" "}
                      {plan.angle}
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="main-content">
              {(sequenceResult.emails || []).map((emailItem) => {
                const editState = sequenceEdits[emailItem.id] || {
                  subject: emailItem.subject,
                  email_body: emailItem.email_body,
                };
                const dayLabel =
                  emailItem.suggested_send_day_min === emailItem.suggested_send_day_max
                    ? `Day ${emailItem.suggested_send_day_min}`
                    : `Days ${emailItem.suggested_send_day_min}-${emailItem.suggested_send_day_max}`;
                const isBusy = savingEmailId === emailItem.id || regeneratingEmailId === emailItem.id;

                return (
                  <div className="card" key={emailItem.id || emailItem.step_number}>
                    <div className="report-header">
                      <div>
                        <div className="report-eyebrow">
                          Step {emailItem.step_number} · {emailItem.email_type} · {dayLabel} · v{emailItem.version}
                        </div>
                        <div className="subtext">
                          {emailItem.personalization_angle || emailItem.selected_service || "—"}
                        </div>
                        <div className="subtext" style={{ marginTop: "0.25rem" }}>
                          {emailItem.may_be_outdated && (
                            <span className="badge badge-warning" style={{ marginRight: "0.4rem" }}>
                              may be outdated
                            </span>
                          )}
                          {emailItem.quality_check && (
                            <span>
                              Words: <strong>{emailItem.quality_check.word_count}</strong> ·{" "}
                              {emailItem.quality_check.passed ? "Checks passed" : "Needs review"}
                            </span>
                          )}
                        </div>
                      </div>

                      <div className="report-header-actions-wrap">
                        <div className="report-header-actions">
                          <button
                            type="button"
                            className="btn btn-sm btn-primary"
                            disabled={isBusy}
                            onClick={() => handleSaveSequenceEmail(emailItem)}
                          >
                            {savingEmailId === emailItem.id ? "Saving..." : "Save"}
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm btn-secondary"
                            disabled={isBusy}
                            onClick={() => handleRegenerateSequenceEmail(emailItem)}
                          >
                            {regeneratingEmailId === emailItem.id ? "Regenerating..." : "Regenerate Email"}
                          </button>
                        </div>
                        {sequenceFeedback[emailItem.id] && (
                          <div className="copy-feedback copy-feedback-success" role="status">
                            {sequenceFeedback[emailItem.id]}
                          </div>
                        )}
                      </div>
                    </div>

                    {emailItem.quality_check?.issues?.length > 0 && (
                      <div className="alert alert-warning" style={{ marginTop: "0.75rem" }}>
                        <strong>Quality Check Notes:</strong> {emailItem.quality_check.issues.join(" ")}
                      </div>
                    )}

                    <div className="email-editor" style={{ marginTop: "0.75rem" }}>
                      <div className="form-field">
                        <label htmlFor={`seqSubject-${emailItem.step_number}`}>Subject</label>
                        <input
                          id={`seqSubject-${emailItem.step_number}`}
                          type="text"
                          value={editState.subject}
                          onChange={(e) =>
                            setSequenceEdits((prev) => ({
                              ...prev,
                              [emailItem.id]: { ...editState, subject: e.target.value },
                            }))
                          }
                        />
                      </div>
                      <div className="form-field">
                        <label htmlFor={`seqBody-${emailItem.step_number}`}>Body</label>
                        <textarea
                          id={`seqBody-${emailItem.step_number}`}
                          rows={emailItem.step_number === 1 ? 10 : 6}
                          value={editState.email_body}
                          onChange={(e) =>
                            setSequenceEdits((prev) => ({
                              ...prev,
                              [emailItem.id]: { ...editState, email_body: e.target.value },
                            }))
                          }
                        />
                      </div>
                    </div>
                  </div>
                );
              })}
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
