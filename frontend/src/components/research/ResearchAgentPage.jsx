import { useEffect, useState } from "react";
import {
  fetchResearchJobs,
  fetchResearchReportDetail,
  startResearchJobs,
} from "../../api/researchApi";
import ResearchForm from "./ResearchForm";
import ResearchJobsList from "./ResearchJobsList";
import ResearchReportView from "./ResearchReportView";

export default function ResearchAgentPage() {
  const [jobs, setJobs] = useState([]);
  const [selectedReport, setSelectedReport] = useState(null);
  const [isLoadingReport, setIsLoadingReport] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [batchNotice, setBatchNotice] = useState("");

  async function loadInitialData() {
    try {
      const jobsData = await fetchResearchJobs();
      setJobs(jobsData);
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
      </div>
    </>
  );
}
