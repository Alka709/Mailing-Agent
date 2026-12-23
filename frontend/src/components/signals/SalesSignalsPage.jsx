import { Fragment, useEffect, useState } from "react";
import {
  confirmSignalContactReveal,
  fetchSavedSignalSearchDetail,
  fetchSavedSignalSearches,
  fetchSignalAutocomplete,
  getSalesSignalCsvExportUrl,
  quoteSignalContactReveal,
  runSalesSignalSearch,
} from "../../api/salesSignalsApi";

const SIGNAL_TYPE_OPTIONS = [
  { id: "hiring", label: "Hiring (Tech/ERP/Automation)" },
  { id: "funding", label: "Funding & Acquisitions" },
  { id: "news", label: "News & Expansion" },
  { id: "social_posts", label: "Social Posts" },
  { id: "technology", label: "Technology Stack" },
  { id: "people", label: "Leadership Changes" },
  { id: "headcount_growth", label: "Headcount Growth" },
];

const SIZE_RANGE_OPTIONS = [
  "11-50",
  "51-200",
  "201-500",
  "501-1000",
  "1001-5000",
  "5001-10000",
  "10001+",
];

const DEFAULT_SIZE_RANGES = ["51-200", "201-500"];

function formatSignalLabel(id) {
  const found = SIGNAL_TYPE_OPTIONS.find((item) => item.id === id);
  return found ? found.label : id;
}

export default function SalesSignalsPage() {
  const [country, setCountry] = useState("Australia");
  const [stateFilter, setStateFilter] = useState("");
  const [cityFilter, setCityFilter] = useState("");
  const [countrySuggestions, setCountrySuggestions] = useState([]);
  const [stateSuggestions, setStateSuggestions] = useState([]);
  const [citySuggestions, setCitySuggestions] = useState([]);

  const [industryQuery, setIndustryQuery] = useState("");
  const [industrySuggestions, setIndustrySuggestions] = useState([]);
  const [selectedIndustries, setSelectedIndustries] = useState([
    "Transportation, Logistics, Supply Chain and Storage",
  ]);
  const [isLoadingIndustryAc, setIsLoadingIndustryAc] = useState(false);

  const [selectedSizes, setSelectedSizes] = useState(DEFAULT_SIZE_RANGES);
  const [selectedSignals, setSelectedSignals] = useState(
    SIGNAL_TYPE_OPTIONS.map((item) => item.id)
  );
  const [recencyDays, setRecencyDays] = useState(60);
  const [companyLimit, setCompanyLimit] = useState(10);

  const [isSearching, setIsSearching] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [currentRun, setCurrentRun] = useState(null);
  const [savedSearches, setSavedSearches] = useState([]);
  const [expandedProspectId, setExpandedProspectId] = useState(null);

  const [pendingRevealQuote, setPendingRevealQuote] = useState(null);
  const [revealPersonIds, setRevealPersonIds] = useState([]);
  const [isQuotingReveal, setIsQuotingReveal] = useState(false);
  const [isConfirmingReveal, setIsConfirmingReveal] = useState(false);
  const [revealNotice, setRevealNotice] = useState("");

  useEffect(() => {
    let cancelled = false;
    async function loadSaved() {
      try {
        const list = await fetchSavedSignalSearches(20);
        if (!cancelled && Array.isArray(list)) {
          setSavedSearches(list);
        }
      } catch {
        // Ignore initial load errors
      }
    }
    loadSaved();
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleAutocomplete(field, queryText, setter) {
    try {
      const res = await fetchSignalAutocomplete(field, queryText || "", 12);
      setter(res.suggestions || []);
    } catch {
      // Keep manual typing functional if autocomplete fails
    }
  }

  async function handleIndustrySearch() {
    setIsLoadingIndustryAc(true);
    setErrorMessage("");
    try {
      const res = await fetchSignalAutocomplete("basic_info.industries", industryQuery.trim(), 15);
      setIndustrySuggestions(res.suggestions || []);
    } catch (err) {
      setErrorMessage(err.message || "Failed to fetch Crustdata industry suggestions.");
    } finally {
      setIsLoadingIndustryAc(false);
    }
  }

  function addIndustry(name) {
    const cleaned = (name || "").trim();
    if (!cleaned) return;
    setSelectedIndustries((prev) => (prev.includes(cleaned) ? prev : [...prev, cleaned]));
  }

  function removeIndustry(name) {
    setSelectedIndustries((prev) => prev.filter((item) => item !== name));
  }

  function toggleSizeRange(rangeValue) {
    setSelectedSizes((prev) =>
      prev.includes(rangeValue) ? prev.filter((x) => x !== rangeValue) : [...prev, rangeValue]
    );
  }

  function toggleSignalType(sigId) {
    setSelectedSignals((prev) =>
      prev.includes(sigId) ? prev.filter((x) => x !== sigId) : [...prev, sigId]
    );
  }

  async function handleRunSearch(event) {
    event.preventDefault();
    setErrorMessage("");
    setRevealNotice("");
    setPendingRevealQuote(null);

    if (!country.trim()) {
      setErrorMessage("Country is required.");
      return;
    }
    if (selectedIndustries.length === 0) {
      setErrorMessage("Please select at least one industry.");
      return;
    }
    if (selectedSignals.length === 0) {
      setErrorMessage("Please select at least one signal type.");
      return;
    }

    setIsSearching(true);
    try {
      const result = await runSalesSignalSearch({
        country: country.trim(),
        state: stateFilter.trim() || null,
        city: cityFilter.trim() || null,
        industries: selectedIndustries,
        employee_count_ranges: selectedSizes.length > 0 ? selectedSizes : DEFAULT_SIZE_RANGES,
        signal_types: selectedSignals,
        recency_days: Number(recencyDays),
        limit: Number(companyLimit) || 10,
      });
      setCurrentRun(result);
      const firstId = result?.prospects?.[0]?.id || null;
      setExpandedProspectId(firstId);
      const updatedList = await fetchSavedSignalSearches(20);
      setSavedSearches(updatedList);
    } catch (error) {
      setErrorMessage(error.message || "Failed to run Sales Signals search.");
    } finally {
      setIsSearching(false);
    }
  }

  async function handleLoadSavedSearch(searchId) {
    if (!searchId) return;
    setErrorMessage("");
    setPendingRevealQuote(null);
    setRevealNotice("");
    setIsSearching(true);
    try {
      const detail = await fetchSavedSignalSearchDetail(searchId);
      setCurrentRun(detail);
      setExpandedProspectId(detail?.prospects?.[0]?.id || null);
    } catch (error) {
      setErrorMessage(error.message || "Failed to load saved search.");
    } finally {
      setIsSearching(false);
    }
  }

  async function handleRequestRevealQuote(prospectId, personIds) {
    if (!personIds || personIds.length === 0) return;
    setIsQuotingReveal(true);
    setErrorMessage("");
    setRevealNotice("");
    try {
      const quote = await quoteSignalContactReveal({
        prospect_id: prospectId,
        person_ids: personIds,
        verified: true,
      });
      setPendingRevealQuote(quote);
      setRevealPersonIds(personIds);
    } catch (error) {
      setErrorMessage(error.message || "Failed to estimate contact reveal credit cost.");
    } finally {
      setIsQuotingReveal(false);
    }
  }

  async function handleConfirmReveal() {
    if (!pendingRevealQuote) return;
    setIsConfirmingReveal(true);
    setErrorMessage("");
    try {
      const result = await confirmSignalContactReveal({
        prospect_id: pendingRevealQuote.prospect_id,
        person_ids: revealPersonIds,
        verified: pendingRevealQuote.verified,
        confirm: true,
      });
      setCurrentRun((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          prospects: prev.prospects.map((row) =>
            row.id === result.prospect.id ? result.prospect : row
          ),
        };
      });
      setRevealNotice(
        result.message ||
          `Contact reveal completed (${result.credits_used} credits charged, ${result.cache_hits} cache hit(s)).`
      );
      setPendingRevealQuote(null);
      setRevealPersonIds([]);
    } catch (error) {
      setErrorMessage(error.message || "Failed to reveal contact email.");
    } finally {
      setIsConfirmingReveal(false);
    }
  }

  const prospects = currentRun?.prospects || [];
  const activeSearch = currentRun?.search || null;

  return (
    <>
      <header className="app-header">
        <div>
          <span className="eyebrow">Jarvis Outbound Intelligence</span>
          <h1>Sales Signals</h1>
        </div>
      </header>

      <div className="main-content">
        <form className="card filter-form" onSubmit={handleRunSearch} noValidate>
          <div className="card-header">
            <h2>Signal Discovery Filters</h2>
            <p>
              Filter companies cheaply via Crustdata, enrich shortlisted prospects in stages, score
              buying intent, and reveal decision-maker emails only after credit confirmation.
            </p>
          </div>

          <div className="form-grid">
            <div className="form-field">
              <label htmlFor="signalCountry">
                Country <span className="required">*</span>
              </label>
              <input
                id="signalCountry"
                type="text"
                list="crustdata-country-list"
                placeholder="e.g. Australia"
                value={country}
                onChange={(e) => {
                  setCountry(e.target.value);
                  if (e.target.value.trim().length >= 2) {
                    handleAutocomplete("locations.country", e.target.value.trim(), setCountrySuggestions);
                  }
                }}
                disabled={isSearching}
              />
              <datalist id="crustdata-country-list">
                {countrySuggestions.map((val) => (
                  <option key={val} value={val} />
                ))}
              </datalist>
            </div>

            <div className="form-field">
              <label htmlFor="signalState">State / Region (optional)</label>
              <input
                id="signalState"
                type="text"
                list="crustdata-state-list"
                placeholder="e.g. Victoria"
                value={stateFilter}
                onChange={(e) => {
                  setStateFilter(e.target.value);
                  if (e.target.value.trim().length >= 2) {
                    handleAutocomplete("locations.state", e.target.value.trim(), setStateSuggestions);
                  }
                }}
                disabled={isSearching}
              />
              <datalist id="crustdata-state-list">
                {stateSuggestions.map((val) => (
                  <option key={val} value={val} />
                ))}
              </datalist>
            </div>

            <div className="form-field">
              <label htmlFor="signalCity">City (optional)</label>
              <input
                id="signalCity"
                type="text"
                list="crustdata-city-list"
                placeholder="e.g. Melbourne"
                value={cityFilter}
                onChange={(e) => {
                  setCityFilter(e.target.value);
                  if (e.target.value.trim().length >= 2) {
                    handleAutocomplete("locations.city", e.target.value.trim(), setCitySuggestions);
                  }
                }}
                disabled={isSearching}
              />
              <datalist id="crustdata-city-list">
                {citySuggestions.map((val) => (
                  <option key={val} value={val} />
                ))}
              </datalist>
            </div>

            <div className="form-field">
              <label htmlFor="signalRecency">Recency Window</label>
              <select
                id="signalRecency"
                value={recencyDays}
                onChange={(e) => setRecencyDays(Number(e.target.value))}
                disabled={isSearching}
              >
                <option value={30}>Last 30 days</option>
                <option value={60}>Last 60 days</option>
                <option value={90}>Last 90 days</option>
              </select>
            </div>

            <div className="form-field">
              <label htmlFor="signalLimit">Number of Companies</label>
              <input
                id="signalLimit"
                type="number"
                min={1}
                max={25}
                value={companyLimit}
                onChange={(e) => setCompanyLimit(e.target.value)}
                disabled={isSearching}
              />
            </div>
          </div>

          <div className="form-field">
            <label htmlFor="industrySearchInput">
              Industries (Crustdata Autocomplete, multi-select) <span className="required">*</span>
            </label>
            <div className="url-row">
              <div className="url-input-wrap">
                <input
                  id="industrySearchInput"
                  type="text"
                  placeholder="Search industries via Crustdata (e.g. Logistics)"
                  value={industryQuery}
                  onChange={(e) => setIndustryQuery(e.target.value)}
                  disabled={isSearching}
                />
              </div>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={handleIndustrySearch}
                disabled={isSearching || isLoadingIndustryAc}
              >
                {isLoadingIndustryAc ? "Looking up..." : "Lookup Industries"}
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  addIndustry(industryQuery);
                  setIndustryQuery("");
                }}
                disabled={isSearching || !industryQuery.trim()}
              >
                Add Exact
              </button>
            </div>

            {industrySuggestions.length > 0 && (
              <div className="chip-list" style={{ marginTop: "0.45rem" }}>
                {industrySuggestions.map((sug) => {
                  const active = selectedIndustries.includes(sug);
                  return (
                    <button
                      key={sug}
                      type="button"
                      className={`chip-checkbox ${active ? "chip-selected" : ""}`}
                      onClick={() => (active ? removeIndustry(sug) : addIndustry(sug))}
                    >
                      {active ? "✓ " : "+ "}
                      {sug}
                    </button>
                  );
                })}
              </div>
            )}

            {selectedIndustries.length > 0 && (
              <div className="chip-list" style={{ marginTop: "0.5rem" }}>
                {selectedIndustries.map((ind) => (
                  <span key={ind} className="badge badge-running" style={{ gap: "0.35rem" }}>
                    {ind}
                    <button
                      type="button"
                      aria-label={`Remove ${ind}`}
                      onClick={() => removeIndustry(ind)}
                      style={{
                        border: "none",
                        background: "transparent",
                        cursor: "pointer",
                        fontWeight: 700,
                        padding: 0,
                        color: "inherit",
                      }}
                    >
                      ×
                    </button>
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="chip-groups">
            <div className="form-field">
              <label>Company Size (default 51-500)</label>
              <div className="chip-list">
                {SIZE_RANGE_OPTIONS.map((sz) => (
                  <label key={sz} className="chip-checkbox">
                    <input
                      type="checkbox"
                      checked={selectedSizes.includes(sz)}
                      onChange={() => toggleSizeRange(sz)}
                      disabled={isSearching}
                    />
                    <span>{sz}</span>
                  </label>
                ))}
              </div>
            </div>

            <div className="form-field">
              <label>Signal Types (default all)</label>
              <div className="chip-list">
                {SIGNAL_TYPE_OPTIONS.map((sig) => (
                  <label key={sig.id} className="chip-checkbox">
                    <input
                      type="checkbox"
                      checked={selectedSignals.includes(sig.id)}
                      onChange={() => toggleSignalType(sig.id)}
                      disabled={isSearching}
                    />
                    <span>{sig.label}</span>
                  </label>
                ))}
              </div>
            </div>
          </div>

          <div className="form-actions">
            <button type="submit" className="btn btn-primary" disabled={isSearching}>
              {isSearching ? "Scanning Sales Signals..." : "Find Sales Signals"}
            </button>
          </div>
        </form>

        {savedSearches.length > 0 && (
          <section className="card" aria-label="Saved searches">
            <div className="table-header" style={{ marginBottom: "0.5rem" }}>
              <div>
                <h2>Saved Searches</h2>
                <p>Reload previous signal runs from database without re-paying API credits.</p>
              </div>
            </div>
            <div className="chip-list">
              {savedSearches.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={`chip-checkbox ${activeSearch?.id === item.id ? "chip-selected" : ""}`}
                  onClick={() => handleLoadSavedSearch(item.id)}
                  disabled={isSearching}
                >
                  {item.filters?.country || "Search"} · {(item.filters?.industries || [])[0] || "All"} (
                  {item.result_count} co.) · {new Date(item.created_at).toLocaleDateString()}
                </button>
              ))}
            </div>
          </section>
        )}

        {errorMessage && (
          <div className="alert alert-error" role="alert">
            <strong>Sales Signals error:</strong> {errorMessage}
          </div>
        )}

        {currentRun?.plan_notices?.length > 0 && (
          <div className="alert alert-warning" role="status">
            <strong>Plan Availability Notice:</strong> {currentRun.plan_notices.join(" ")}
          </div>
        )}

        {revealNotice && (
          <div className="alert alert-info" role="status">
            {revealNotice}
          </div>
        )}

        {activeSearch && (
          <section className="card">
            <div className="summary-top">
              <div>
                <div className="report-eyebrow">Saved Search · {activeSearch.status}</div>
                <h2>
                  {activeSearch.filters?.country} —{" "}
                  {(activeSearch.filters?.industries || []).join(", ")}
                </h2>
              </div>
              <div className="report-header-actions">
                <a
                  href={getSalesSignalCsvExportUrl(activeSearch.id)}
                  download={`sales-signals-${activeSearch.id}.csv`}
                  className="btn btn-secondary"
                  style={{ textDecoration: "none" }}
                >
                  Export CSV
                </a>
              </div>
            </div>

            <div className="summary-stats">
              <div className="stat-item">
                <span className="stat-label">Companies Ranked</span>
                <span className="stat-value">{activeSearch.result_count}</span>
              </div>
              <div className="stat-item">
                <span className="stat-label">Shortlisted</span>
                <span className="stat-value">{activeSearch.shortlist_count}</span>
              </div>
              <div className="stat-item">
                <span className="stat-label">Credits Used</span>
                <span className="stat-value">{activeSearch.credits_used}</span>
              </div>
              <div className="stat-item">
                <span className="stat-label">Cache Hits (0 Cost)</span>
                <span className="stat-value">{activeSearch.cache_hits}</span>
              </div>
            </div>
          </section>
        )}

        <section className="card">
          <div className="table-header">
            <div>
              <h2>Ranked Prospects</h2>
              <p>Click any company row to inspect signal evidence, score breakdown, and contacts.</p>
            </div>
          </div>

          {isSearching ? (
            <div className="empty-state">Running staged Crustdata signal pipeline...</div>
          ) : !currentRun ? (
            <div className="empty-state">
              Run a search above or pick a saved search to inspect ranked sales signals.
            </div>
          ) : prospects.length === 0 ? (
            <div className="empty-state">
              No companies matched the selected geography, industry, and size filters.
            </div>
          ) : (
            <div className="table-wrapper">
              <table>
                <thead>
                  <tr>
                    <th className="num-col">Score</th>
                    <th>Company</th>
                    <th>Signal Tags</th>
                    <th>Latest Signal Date</th>
                    <th>Suggested Service (Hypothesis)</th>
                  </tr>
                </thead>
                <tbody>
                  {prospects.map((row) => {
                    const isExpanded = expandedProspectId === row.id;
                    const unavailableList = Object.entries(row.signal_statuses || {})
                      .filter(([, st]) => st === "not available on plan")
                      .map(([k]) => k);
                    const lockedContactIds = (row.contacts || [])
                      .filter(
                        (c) =>
                          c.crustdata_person_id &&
                          (c.email_status === "locked" || !c.business_email)
                      )
                      .map((c) => c.crustdata_person_id);

                    return (
                      <Fragment key={row.id}>
                        <tr
                          className={isExpanded ? "row-selected" : ""}
                          style={{ cursor: "pointer" }}
                          onClick={() => setExpandedProspectId(isExpanded ? null : row.id)}
                        >
                          <td className="num-col">
                            <strong>{row.total_score}/100</strong>
                            {row.shortlisted && (
                              <div className="subtext" style={{ color: "#166534", fontWeight: 600 }}>
                                Shortlisted
                              </div>
                            )}
                          </td>
                          <td>
                            <div className="company-name">{row.company_name}</div>
                            <div className="subtext">
                              {row.domain || "no data"} · {row.employee_count_range || row.employee_count || "no data"}
                            </div>
                          </td>
                          <td>
                            <div className="chip-list">
                              {row.signal_tags?.length > 0 ? (
                                row.signal_tags.map((tag) => (
                                  <span key={tag} className="badge badge-success">
                                    {tag}
                                  </span>
                                ))
                              ) : (
                                <span className="badge badge-muted">no data</span>
                              )}
                              {unavailableList.length > 0 && (
                                <span className="badge badge-warning">
                                  not available on plan ({unavailableList.join(", ")})
                                </span>
                              )}
                            </div>
                          </td>
                          <td>{row.latest_signal_date || "no data"}</td>
                          <td>{row.suggested_service_hypothesis}</td>
                        </tr>

                        {isExpanded && (
                          <tr key={`${row.id}-detail`}>
                            <td colSpan={5} style={{ backgroundColor: "#f8fafc", padding: "1rem" }}>
                              <div className="main-content" style={{ gap: "1rem" }}>
                                <div className="selected-company-preview">
                                  <div>
                                    <strong>Why Now:</strong> {row.why_now}
                                  </div>
                                  <div>
                                    <strong>Suggested Service (Hypothesis):</strong>{" "}
                                    {row.suggested_service_hypothesis}
                                  </div>
                                  <div className="subtext">
                                    <strong>Location:</strong>{" "}
                                    {[row.city, row.state, row.country].filter(Boolean).join(", ") || "no data"}{" "}
                                    · <strong>Industry:</strong> {row.industry || "no data"} ·{" "}
                                    <strong>Website:</strong>{" "}
                                    {row.website ? (
                                      <a
                                        href={row.website}
                                        target="_blank"
                                        rel="noreferrer"
                                        className="domain-link"
                                      >
                                        {row.website}
                                      </a>
                                    ) : (
                                      "no data"
                                    )}
                                  </div>
                                </div>

                                <div className="summary-stats" style={{ paddingTop: 0, borderTop: "none" }}>
                                  <div className="stat-item">
                                    <span className="stat-label">Jaarvis Fit</span>
                                    <span className="stat-value">
                                      {row.score_breakdown?.jaarvis_fit}/
                                      {row.score_breakdown?.jaarvis_fit_max}
                                    </span>
                                  </div>
                                  <div className="stat-item">
                                    <span className="stat-label">Signal Strength</span>
                                    <span className="stat-value">
                                      {row.score_breakdown?.signal_strength}/
                                      {row.score_breakdown?.signal_strength_max}
                                    </span>
                                  </div>
                                  <div className="stat-item">
                                    <span className="stat-label">Freshness</span>
                                    <span className="stat-value">
                                      {row.score_breakdown?.freshness}/
                                      {row.score_breakdown?.freshness_max}
                                    </span>
                                  </div>
                                  <div className="stat-item">
                                    <span className="stat-label">Independent Signals</span>
                                    <span className="stat-value">
                                      {row.score_breakdown?.independent_signals}/
                                      {row.score_breakdown?.independent_signals_max}
                                    </span>
                                  </div>
                                </div>

                                <div>
                                  <strong>Signal Statuses & Technologies</strong>
                                  <div className="chip-list" style={{ marginTop: "0.35rem" }}>
                                    {Object.entries(row.signal_statuses || {}).map(([sigKey, statusVal]) => (
                                      <span
                                        key={sigKey}
                                        className={`badge ${
                                          statusVal === "found"
                                            ? "badge-success"
                                            : statusVal === "not available on plan"
                                              ? "badge-warning"
                                              : "badge-muted"
                                        }`}
                                      >
                                        {formatSignalLabel(sigKey)}: {statusVal}
                                      </span>
                                    ))}
                                  </div>
                                  <div className="subtext" style={{ marginTop: "0.45rem" }}>
                                    <strong>Detected Tech Stack:</strong>{" "}
                                    {row.signal_statuses?.technology === "not available on plan"
                                      ? "not available on plan"
                                      : row.technologies?.length > 0
                                        ? row.technologies.join(", ")
                                        : "no data"}
                                  </div>
                                </div>

                                <div>
                                  <strong>Signal Evidence</strong>
                                  {row.signals?.length > 0 ? (
                                    <ul className="source-list" style={{ marginTop: "0.45rem" }}>
                                      {row.signals.map((ev, idx) => (
                                        <li key={`${row.id}-ev-${idx}`} className="source-item">
                                          <span className="badge badge-muted">{ev.signal_type}</span>
                                          <span className="badge badge-running">{ev.strength}</span>
                                          <span>
                                            <strong>{ev.title}:</strong> {ev.summary}
                                          </span>
                                          <span className="subtext">
                                            Date: {ev.date || "no data"} · Source: {ev.source || "no data"}
                                          </span>
                                          {ev.source_url && (
                                            <a
                                              href={ev.source_url}
                                              target="_blank"
                                              rel="noreferrer"
                                              className="domain-link subtext"
                                            >
                                              Link
                                            </a>
                                          )}
                                        </li>
                                      ))}
                                    </ul>
                                  ) : (
                                    <div className="subtext" style={{ marginTop: "0.35rem" }}>
                                      no data
                                    </div>
                                  )}
                                </div>

                                <div>
                                  <div className="table-header" style={{ marginBottom: "0.45rem" }}>
                                    <strong>Decision-Maker Contacts (Shortlisted Only)</strong>
                                    {row.shortlisted && lockedContactIds.length > 0 && (
                                      <button
                                        type="button"
                                        className="btn btn-sm btn-secondary"
                                        disabled={isQuotingReveal || isConfirmingReveal}
                                        onClick={() => handleRequestRevealQuote(row.id, lockedContactIds)}
                                      >
                                        {isQuotingReveal
                                          ? "Checking Credit Cost..."
                                          : `Reveal All Emails (${lockedContactIds.length})`}
                                      </button>
                                    )}
                                  </div>

                                  {pendingRevealQuote && pendingRevealQuote.prospect_id === row.id && (
                                    <div className="alert alert-warning" style={{ marginBottom: "0.75rem" }}>
                                      <strong>Confirm Contact Email Reveal:</strong>{" "}
                                      Revealing {pendingRevealQuote.uncached_contacts} new contact(s) (+{" "}
                                      {pendingRevealQuote.cached_contacts} cached at 0 credits) will cost{" "}
                                      <strong>{pendingRevealQuote.estimated_credits} credits</strong> (
                                      {pendingRevealQuote.credits_per_uncached_contact} credits/contact).
                                      <div className="form-actions" style={{ marginTop: "0.5rem" }}>
                                        <button
                                          type="button"
                                          className="btn btn-sm btn-secondary"
                                          onClick={() => setPendingRevealQuote(null)}
                                          disabled={isConfirmingReveal}
                                        >
                                          Cancel
                                        </button>
                                        <button
                                          type="button"
                                          className="btn btn-sm btn-primary"
                                          onClick={handleConfirmReveal}
                                          disabled={isConfirmingReveal}
                                        >
                                          {isConfirmingReveal
                                            ? "Revealing..."
                                            : `Confirm & Spend ${pendingRevealQuote.estimated_credits} Credits`}
                                        </button>
                                      </div>
                                    </div>
                                  )}

                                  {!row.shortlisted ? (
                                    <div className="subtext">
                                      Contacts are fetched only for shortlisted companies to save credits.
                                    </div>
                                  ) : row.contacts?.length === 0 ? (
                                    <div className="subtext">no data</div>
                                  ) : (
                                    <table>
                                      <thead>
                                        <tr>
                                          <th>Name</th>
                                          <th>Title</th>
                                          <th>Start Date</th>
                                          <th>Business Email</th>
                                          <th>Action</th>
                                        </tr>
                                      </thead>
                                      <tbody>
                                        {row.contacts.map((contact, cIdx) => (
                                          <tr key={`${row.id}-c-${contact.crustdata_person_id || cIdx}`}>
                                            <td>
                                              {contact.profile_url ? (
                                                <a
                                                  href={contact.profile_url}
                                                  target="_blank"
                                                  rel="noreferrer"
                                                  className="domain-link"
                                                >
                                                  {contact.name}
                                                </a>
                                              ) : (
                                                contact.name
                                              )}
                                            </td>
                                            <td>{contact.title || "no data"}</td>
                                            <td>{contact.start_date || "no data"}</td>
                                            <td>
                                              {contact.business_email ? (
                                                <span>
                                                  <code>{contact.business_email}</code>{" "}
                                                  <span className="badge badge-success">
                                                    {contact.email_verification_status || contact.email_status}
                                                  </span>
                                                </span>
                                              ) : (
                                                <span className="badge badge-muted">
                                                  {contact.email_status}
                                                </span>
                                              )}
                                            </td>
                                            <td>
                                              {contact.crustdata_person_id &&
                                              !contact.business_email &&
                                              contact.email_status !== "not available on plan" ? (
                                                <button
                                                  type="button"
                                                  className="btn btn-sm btn-secondary"
                                                  disabled={isQuotingReveal || isConfirmingReveal}
                                                  onClick={() =>
                                                    handleRequestRevealQuote(row.id, [
                                                      contact.crustdata_person_id,
                                                    ])
                                                  }
                                                >
                                                  Reveal Email
                                                </button>
                                              ) : (
                                                <span className="subtext">
                                                  {contact.cached ? "Cached (0 cost)" : "—"}
                                                </span>
                                              )}
                                            </td>
                                          </tr>
                                        ))}
                                      </tbody>
                                    </table>
                                  )}
                                </div>
                              </div>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
