export default function SearchSummary({ summary }) {
  if (!summary) {
    return null;
  }

  const formattedDate = summary.created_at
    ? new Date(summary.created_at).toLocaleString()
    : "—";

  const statusClass =
    summary.status === "completed"
      ? "badge-success"
      : summary.status === "empty"
      ? "badge-muted"
      : "badge-error";

  return (
    <section className="card summary-card" aria-label="Search summary">
      <div className="summary-top">
        <div>
          <h3>Latest Search Summary</h3>
          <p className="summary-meta">
            Industry: <strong>{summary.filters?.industry}</strong> · Geography:{" "}
            <strong>{summary.filters?.geography}</strong>
            {summary.filters?.company_keywords ? (
              <>
                {" "}
                · Keywords: <strong>{summary.filters.company_keywords}</strong>
              </>
            ) : null}
          </p>
        </div>
        <span className={`badge ${statusClass}`}>{summary.status}</span>
      </div>

      <div className="summary-stats">
        <div className="stat-item">
          <span className="stat-label">Saved Results</span>
          <span className="stat-value">{summary.result_count}</span>
        </div>
        <div className="stat-item">
          <span className="stat-label">Raw Fetched</span>
          <span className="stat-value">{summary.fetched_raw_count}</span>
        </div>
        <div className="stat-item">
          <span className="stat-label">Filtered Out</span>
          <span className="stat-value">{summary.filtered_out_count ?? 0}</span>
        </div>
        <div className="stat-item">
          <span className="stat-label">Deduplicated</span>
          <span className="stat-value">{summary.deduplicated_count}</span>
        </div>
        <div className="stat-item">
          <span className="stat-label">Pages Fetched</span>
          <span className="stat-value">{summary.pages_fetched}</span>
        </div>
        <div className="stat-item">
          <span className="stat-label">Executed At</span>
          <span className="stat-value stat-time">{formattedDate}</span>
        </div>
      </div>
    </section>
  );
}
