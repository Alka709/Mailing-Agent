import { useEffect, useRef, useState } from "react";
import { REPORT_SECTIONS, formatReportAsMarkdown } from "../../utils/reportMarkdown";

async function writeTextToClipboard(text) {
  if (navigator?.clipboard?.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }

  // Fallback for contexts without async Clipboard API support
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  textarea.select();
  const copied = document.execCommand("copy");
  document.body.removeChild(textarea);
  if (!copied) {
    throw new Error("Clipboard copy command was rejected.");
  }
}

export default function ResearchReportView({ report, isLoading, onClose }) {
  const [copyFeedback, setCopyFeedback] = useState(null);
  const timerRef = useRef(null);

  useEffect(() => {
    setCopyFeedback(null);
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, [report?.id]);

  useEffect(() => {
    return () => {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
      }
    };
  }, []);

  async function handleCopyMarkdown() {
    if (!report) {
      return;
    }
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }

    try {
      const markdown = formatReportAsMarkdown(report);
      await writeTextToClipboard(markdown);
      setCopyFeedback({ type: "success", message: "Markdown copied!" });
      timerRef.current = setTimeout(() => {
        setCopyFeedback(null);
        timerRef.current = null;
      }, 2500);
    } catch {
      setCopyFeedback({
        type: "error",
        message: "Failed to copy Markdown. Check browser clipboard permissions.",
      });
    }
  }

  if (isLoading) {
    return (
      <section className="card">
        <div className="empty-state">Loading company research report...</div>
      </section>
    );
  }

  if (!report) {
    return null;
  }

  return (
    <section className="card report-card" aria-label="Company research report">
      <div className="report-header">
        <div>
          <div className="report-eyebrow">
            Research Report · {report.normalized_domain}
            {report.company_id ? " · Linked to Lead Discovery" : ""}
          </div>
          <h2>{report.company_name || report.normalized_domain}</h2>
          <p className="summary-meta">
            Website:{" "}
            <a href={report.website} target="_blank" rel="noopener noreferrer" className="domain-link">
              {report.website}
            </a>{" "}
            · Researched on {new Date(report.research_date).toLocaleString()}
          </p>
        </div>

        <div className="report-header-actions-wrap">
          <div className="report-header-actions">
            <button type="button" className="btn btn-primary" onClick={handleCopyMarkdown}>
              Copy Markdown
            </button>
            <button type="button" className="btn btn-secondary" onClick={onClose}>
              Close Report
            </button>
          </div>
          {copyFeedback && (
            <div
              className={`copy-feedback ${
                copyFeedback.type === "error" ? "copy-feedback-error" : "copy-feedback-success"
              }`}
              role="status"
            >
              {copyFeedback.message}
            </div>
          )}
        </div>
      </div>

      <div className="report-sections">
        {REPORT_SECTIONS.map((section) => (
          <div className="report-section" key={section.key}>
            <h3>{section.label}</h3>
            <p>{report[section.key] || "Not available from retrieved sources."}</p>
          </div>
        ))}
      </div>

      <div className="report-sources">
        <h3>Research Sources ({report.sources?.length || 0})</h3>
        {report.sources && report.sources.length > 0 ? (
          <ul className="source-list">
            {report.sources.map((src) => (
              <li key={src.id} className="source-item">
                <span
                  className={`badge ${
                    src.source_type === "Firecrawl" ? "badge-running" : "badge-muted"
                  }`}
                >
                  {src.source_type}
                </span>
                <a
                  href={src.source_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="domain-link"
                >
                  {src.source_title || src.source_url}
                </a>
              </li>
            ))}
          </ul>
        ) : (
          <p className="subtext">No sources recorded.</p>
        )}
      </div>
    </section>
  );
}
