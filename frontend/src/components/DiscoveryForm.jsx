import { useState } from "react";

const INDUSTRY_SUGGESTIONS = [
  "Computer Software",
  "Information Technology & Services",
  "Financial Services",
  "Internet",
  "Marketing & Advertising",
  "Hospital & Health Care",
  "Health, Wellness & Fitness",
  "Management Consulting",
  "Human Resources",
  "E-Learning",
  "Computer & Network Security",
  "Real Estate",
  "Retail",
  "Telecommunications",
  "Biotechnology",
  "Logistics & Supply Chain",
  "Banking",
  "Insurance",
  "Automotive",
  "Construction",
];

const GEOGRAPHY_SUGGESTIONS = [
  "United States",
  "United Kingdom",
  "Canada",
  "Germany",
  "India",
  "Australia",
  "Singapore",
  "France",
  "Netherlands",
  "United Arab Emirates",
];

const EMPLOYEE_PRESETS = [
  { label: "Any size", value: "" },
  { label: "1 – 10", value: "1-10", min: "1", max: "10" },
  { label: "11 – 50", value: "11-50", min: "11", max: "50" },
  { label: "51 – 200", value: "51-200", min: "51", max: "200" },
  { label: "201 – 500", value: "201-500", min: "201", max: "500" },
  { label: "501 – 1,000", value: "501-1000", min: "501", max: "1000" },
  { label: "1,001 – 5,000", value: "1001-5000", min: "1001", max: "5000" },
  { label: "5,001+", value: "5001+", min: "5001", max: "" },
];

export default function DiscoveryForm({ onSubmit, isLoading }) {
  const [industry, setIndustry] = useState("");
  const [geography, setGeography] = useState("");
  const [employeePreset, setEmployeePreset] = useState("");
  const [employeeMin, setEmployeeMin] = useState("");
  const [employeeMax, setEmployeeMax] = useState("");
  const [companyKeywords, setCompanyKeywords] = useState("");
  const [maxResults, setMaxResults] = useState("25");
  const [validationError, setValidationError] = useState("");

  function handlePresetChange(event) {
    const selectedValue = event.target.value;
    setEmployeePreset(selectedValue);
    const preset = EMPLOYEE_PRESETS.find((item) => item.value === selectedValue);
    if (preset && preset.value) {
      setEmployeeMin(preset.min);
      setEmployeeMax(preset.max);
    } else if (selectedValue === "") {
      setEmployeeMin("");
      setEmployeeMax("");
    }
  }

  function handleEmployeeMinChange(event) {
    setEmployeeMin(event.target.value);
    setEmployeePreset("custom");
  }

  function handleEmployeeMaxChange(event) {
    setEmployeeMax(event.target.value);
    setEmployeePreset("custom");
  }

  function handleReset() {
    setIndustry("");
    setGeography("");
    setEmployeePreset("");
    setEmployeeMin("");
    setEmployeeMax("");
    setCompanyKeywords("");
    setMaxResults("25");
    setValidationError("");
  }

  function handleSubmit(event) {
    event.preventDefault();
    setValidationError("");

    const trimmedIndustry = industry.trim();
    const trimmedGeography = geography.trim();

    if (!trimmedIndustry) {
      setValidationError("Industry is required.");
      return;
    }
    if (!trimmedGeography) {
      setValidationError("Geography is required.");
      return;
    }

    const parsedMin = employeeMin.trim() ? Number.parseInt(employeeMin.trim(), 10) : null;
    const parsedMax = employeeMax.trim() ? Number.parseInt(employeeMax.trim(), 10) : null;
    const parsedLimit = maxResults.trim() ? Number.parseInt(maxResults.trim(), 10) : 25;

    if (parsedMin !== null && (Number.isNaN(parsedMin) || parsedMin < 1)) {
      setValidationError("Minimum employees must be at least 1.");
      return;
    }
    if (parsedMax !== null && (Number.isNaN(parsedMax) || parsedMax < 1)) {
      setValidationError("Maximum employees must be at least 1.");
      return;
    }
    if (parsedMin !== null && parsedMax !== null && parsedMin > parsedMax) {
      setValidationError("Minimum employees cannot exceed maximum employees.");
      return;
    }
    if (Number.isNaN(parsedLimit) || parsedLimit < 1 || parsedLimit > 500) {
      setValidationError("Maximum results must be between 1 and 500.");
      return;
    }

    onSubmit({
      industry: trimmedIndustry,
      geography: trimmedGeography,
      employee_min: parsedMin,
      employee_max: parsedMax,
      company_keywords: companyKeywords.trim() || null,
      max_results: parsedLimit,
    });
  }

  return (
    <form className="card filter-form" onSubmit={handleSubmit} noValidate>
      <div className="card-header">
        <h2>Structured Search Filters</h2>
        <p>Specify target firmographics to query Apollo and save matching companies.</p>
      </div>

      {validationError && (
        <div className="alert alert-error" role="alert">
          {validationError}
        </div>
      )}

      <div className="form-grid">
        <div className="form-field">
          <label htmlFor="industry">
            Industry <span className="required">*</span>
          </label>
          <input
            id="industry"
            type="text"
            list="industry-options"
            placeholder="e.g. Computer Software, FinTech"
            value={industry}
            onChange={(e) => setIndustry(e.target.value)}
            disabled={isLoading}
            required
          />
          <datalist id="industry-options">
            {INDUSTRY_SUGGESTIONS.map((item) => (
              <option key={item} value={item} />
            ))}
          </datalist>
        </div>

        <div className="form-field">
          <label htmlFor="geography">
            Geography <span className="required">*</span>
          </label>
          <input
            id="geography"
            type="text"
            list="geography-options"
            placeholder="e.g. United States, California"
            value={geography}
            onChange={(e) => setGeography(e.target.value)}
            disabled={isLoading}
            required
          />
          <datalist id="geography-options">
            {GEOGRAPHY_SUGGESTIONS.map((item) => (
              <option key={item} value={item} />
            ))}
          </datalist>
        </div>

        <div className="form-field">
          <label htmlFor="employeePreset">Employee Count Range</label>
          <select
            id="employeePreset"
            value={employeePreset}
            onChange={handlePresetChange}
            disabled={isLoading}
          >
            {EMPLOYEE_PRESETS.map((preset) => (
              <option key={preset.value || "any"} value={preset.value}>
                {preset.label}
              </option>
            ))}
            {employeePreset === "custom" && <option value="custom">Custom range</option>}
          </select>
        </div>

        <div className="form-field employee-bounds">
          <label htmlFor="employeeMin">Custom Employee Bounds (optional)</label>
          <div className="range-inputs">
            <input
              id="employeeMin"
              type="number"
              min="1"
              placeholder="Min"
              value={employeeMin}
              onChange={handleEmployeeMinChange}
              disabled={isLoading}
            />
            <span className="range-separator">to</span>
            <input
              id="employeeMax"
              type="number"
              min="1"
              placeholder="Max"
              value={employeeMax}
              onChange={handleEmployeeMaxChange}
              disabled={isLoading}
            />
          </div>
        </div>

        <div className="form-field">
          <label htmlFor="companyKeywords">Company Keywords (optional)</label>
          <input
            id="companyKeywords"
            type="text"
            placeholder="e.g. b2b, analytics, automation"
            value={companyKeywords}
            onChange={(e) => setCompanyKeywords(e.target.value)}
            disabled={isLoading}
          />
        </div>

        <div className="form-field">
          <label htmlFor="maxResults">Maximum Results (optional)</label>
          <input
            id="maxResults"
            type="number"
            min="1"
            max="500"
            placeholder="25"
            value={maxResults}
            onChange={(e) => setMaxResults(e.target.value)}
            disabled={isLoading}
          />
        </div>
      </div>

      <div className="form-actions">
        <button type="button" className="btn btn-secondary" onClick={handleReset} disabled={isLoading}>
          Reset
        </button>
        <button type="submit" className="btn btn-primary" disabled={isLoading}>
          {isLoading ? "Searching Apollo..." : "Discover Companies"}
        </button>
      </div>
    </form>
  );
}
