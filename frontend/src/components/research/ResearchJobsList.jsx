function getStatusBadgeClass(status) {
  switch (status) {
    case "Completed":
      return "badge-success";
    case "Running":
      return "badge-running";
    case "Failed":
      return "badge-error";
    default:
      return "badge-muted";
  }
}

export default function ResearchJobsList({ jobs, onSelectReport, selectedReportId }) {
  return (
    <section className="card table-card">
      <div className="table-header">
        <div>
          <h2>Research Jobs & Progress</h2>
          <p>Each company is researched independently so one failure never stops the batch.</p>
        </div>
      </div>

      {!jobs || jobs.length === 0 ? (
        <div className="empty-state">
          No research jobs yet. Submit company websites above to start.
        </div>
      ) : (
        <div className="table-wrapper">
        <table>
          <thead>
            <tr>
              <th>Company / Domain</th>
              <th>Website</th>
              <th>Status</th>
              <th>Updated</th>
              <th>Action / Error</th>
            </tr>
          </thead>
          <tbody>
            {jobs.map((job) => (
              <tr key={job.id}>
                <td>
                  <div className="company-name">
                    {job.company_name || job.normalized_domain}
                  </div>
                  <div className="subtext">
                    {job.normalized_domain}
                    {job.company_id ? " · Linked to Lead Discovery" : ""}
                  </div>
                </td>
                <td>
                  <a
                    href={job.website}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="domain-link"
                  >
                    {job.website}
                  </a>
                </td>
                <td>
                  <span className={`badge ${getStatusBadgeClass(job.status)}`}>{job.status}</span>
                </td>
                <td className="subtext">
                  {new Date(job.completed_at || job.started_at || job.created_at).toLocaleString()}
                </td>
                <td>
                  {job.status === "Completed" && job.research_id ? (
                    <button
                      type="button"
                      className={`btn btn-sm ${
                        selectedReportId === job.research_id ? "btn-primary" : "btn-secondary"
                      }`}
                      onClick={() => onSelectReport(job.research_id)}
                    >
                      {selectedReportId === job.research_id ? "Viewing Report" : "View Report"}
                    </button>
                  ) : job.status === "Failed" ? (
                    <span className="error-text">{job.error_message || "Research failed."}</span>
                  ) : (
                    <span className="subtext">Processing...</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      )}
    </section>
  );
}
