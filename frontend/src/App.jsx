import { useEffect, useState } from "react";
import { fetchDiscoveredCompanies, runLeadDiscovery } from "./api/discoveryApi";
import CompaniesTable from "./components/CompaniesTable";
import DiscoveryForm from "./components/DiscoveryForm";
import SearchSummary from "./components/SearchSummary";

export default function App() {
  const [companies, setCompanies] = useState([]);
  const [searchSummary, setSearchSummary] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [hasSearched, setHasSearched] = useState(false);

  useEffect(() => {
    let cancelled = false;
    async function loadExistingCompanies() {
      try {
        const existing = await fetchDiscoveredCompanies(50);
        if (!cancelled && Array.isArray(existing) && existing.length > 0) {
          setCompanies(existing);
        }
      } catch {
        // Ignore initial load failure so user can still submit searches or see API errors on action
      }
    }
    loadExistingCompanies();
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleSearch(filters) {
    setIsLoading(true);
    setErrorMessage("");
    setHasSearched(true);
    try {
      const result = await runLeadDiscovery(filters);
      setSearchSummary(result.search);
      setCompanies(result.companies || []);
    } catch (error) {
      setErrorMessage(error.message || "An unexpected error occurred while searching.");
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <span className="eyebrow">Jarvis Outbound Pipeline</span>
          <h1>Lead Discovery Agent</h1>
        </div>
      </header>

      <main className="main-content">
        <DiscoveryForm onSubmit={handleSearch} isLoading={isLoading} />

        {errorMessage && (
          <div className="alert alert-error" role="alert">
            <strong>Discovery failed:</strong> {errorMessage}
          </div>
        )}

        <SearchSummary summary={searchSummary} />

        <CompaniesTable
          companies={companies}
          hasSearched={hasSearched}
          isLoading={isLoading}
        />
      </main>
    </div>
  );
}
