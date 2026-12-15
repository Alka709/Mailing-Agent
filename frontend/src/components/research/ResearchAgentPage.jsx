import { useEffect, useState } from "react";
import {
  fetchResearchJobs,
  fetchResearchReportDetail,
  fetchResearchReports,
  startResearchJobs,
} from "../../api/researchApi";
import ResearchForm from "./ResearchForm";
import ResearchJobsList from "./ResearchJobsList";
import ResearchReportView from "./ResearchReportView";

export default function ResearchAgentPage() {
  const [jobs, setJobs] = useState([]);
  const [reports, setReports] = useState([]);
  const [selectedReport, setSelectedReport] = useState(null);
  const [isLoadingReport, setIsLoadingReport] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [batchNotice, setBatchNotice] = useState("");

  async function loadInitialData() {
    try {
      const [jobsData, reportsData] = await Promise.all([
        fetchResearchJobs(),
        fetchResearchReports(),
      ]);
      setJobs(jobsData);
      setReports(reportsData);
    } catch {
      // Allow user to submit new research even if initial history fetch fails
    }
  }

  useEffect(() => {
    loadInitialData();
  }, []);

  const hasActiveJobs = jobs.some((job) => job.status === "Pending" || job.status === "Running");

  useEffect(() => {
    if (!hasActiveJobs) {
      return undefined;
    }

    const timer = setInterval(async () => {
      try {
        const updatedJobs = await fetchResearchJobs();
        setJobs(updatedJobs);
        const stillRunning = updatedJobs.some(
          (job) => job.status === "Pending" || job.status === "Running"
        );
        if (!stillRunning) {
          const updatedReports = await fetchResearchReports();
          setReports(updatedReports);
        }
      } catch {
        // Keep polling gracefully on transient network hiccup
      }
    }, 2500);

    return () => clearInterval(timer);
  }, [hasActiveJobs]);

  async function handleStartResearch(websites) {
    setIsSubmitting(true);
    setErrorMessage("");
    setBatchNotice("");
    try {
      const result = await startResearchJobs(websites);
      const createdJobs = result.jobs || [];
      setJobs((prev) => {
        const createdIds = new Set(createdJobs.map((j) => j.id));
        return [...createdJobs, ...prev.filter((j) => !createdIds.has(j.id))];
      });
      if (result.skipped_duplicates?.length) {
        setBatchNotice(
          `Queued ${createdJobs.length} job(s). Duplicate domains skipped: ${result.skipped_duplicates.join(", ")}`
        );
      } else {
        setBatchNotice(`Queued ${createdJobs.length} independent research job(s).`);
      }
    } catch (error) {
      setErrorMessage(error.message || "Failed to start research jobs.");
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleSelectReport(researchId) {
    setIsLoadingReport(true);
    setErrorMessage("");
    try {
      const detail = await fetchResearchReportDetail(researchId);
      setSelectedReport(detail);
    } catch (error) {
      setErrorMessage(error.message || "Failed to load research report.");
    } finally {
      setIsLoadingReport(false);
    }
  }

  return (
    <>
      <header className="app-header">
        <div>
          <span className="eyebrow">Jarvis Outbound Pipeline</span>
          <h1>Research Agent</h1>
        </div>
      </header>

      <div className="main-content">
        <ResearchForm onSubmit={handleStartResearch} isSubmitting={isSubmitting} />

        {errorMessage && (
          <div className="alert alert-error" role="alert">
            <strong>Research error:</strong> {errorMessage}
          </div>
        )}

        {batchNotice && (
          <div className="alert alert-info" role="status">
            {batchNotice}
          </div>
        )}

        <ResearchJobsList
          jobs={jobs}
          onSelectReport={handleSelectReport}
          selectedReportId={selectedReport?.id}
        />

        {(isLoadingReport || selectedReport) && (
          <ResearchReportView
            report={selectedReport}
            isLoading={isLoadingReport}
            onClose={() => setSelectedReport(null)}
          />
        )}

        <section className="card table-card">
          <div className="table-header">
            <div>
              <h2>Researched Companies ({reports.length})</h2>
              <p>Completed company intelligence reports stored in PostgreSQL.</p>
            </div>
          </div>

          {reports.length === 0 ? (
            <div className="empty-state">
              No completed research reports yet. Submit company websites above to start.
            </div>
          ) : (
            <div className="table-wrapper">
              <table>
                <thead>
                  <tr>
                    <th>Company</th>
                    <th>Website</th>
                    <th>Overview</th>
                    <th>Researched At</th>
                    <th>Report</th>
                  </tr>
                </thead>
                <tbody>
                  {reports.map((item) => (
                    <tr key={item.id}>
                      <td>
                        <div className="company-name">
                          {item.company_name || item.normalized_domain}
                        </div>
                        <div className="subtext">
                          {item.normalized_domain}
                          {item.company_id ? " · Linked to Lead Discovery" : ""}
                        </div>
                      </td>
                      <td>
                        <a
                          href={item.website}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="domain-link"
                        >
                          {item.website}
                        </a>
                      </td>
                      <td className="overview-cell">
                        {item.company_overview
                          ? `${item.company_overview.slice(0, 140)}${
                              item.company_overview.length > 140 ? "..." : ""
                            }`
                          : "—"}
                      </td>
                      <td className="subtext">
                        {new Date(item.research_date).toLocaleString()}
                      </td>
                      <td>
                        <button
                          type="button"
                          className={`btn btn-sm ${
                            selectedReport?.id === item.id ? "btn-primary" : "btn-secondary"
                          }`}
                          onClick={() => handleSelectReport(item.id)}
                        >
                          {selectedReport?.id === item.id ? "Viewing" : "View Report"}
                        </button>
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
