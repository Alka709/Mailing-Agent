import { useEffect, useState } from "react";
import {
  discoverCompanyContacts,
  fetchCompanyContacts,
  fetchDiscoveredCompanies,
  runLeadDiscovery,
  updateContactSelection,
} from "../api/discoveryApi";
import CompaniesTable from "./CompaniesTable";
import ContactDiscoverySection from "./ContactDiscoverySection";
import DiscoveryForm from "./DiscoveryForm";
import SearchSummary from "./SearchSummary";

export default function LeadDiscoveryPage() {
  const [companies, setCompanies] = useState([]);
  const [searchSummary, setSearchSummary] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [hasSearched, setHasSearched] = useState(false);

  const [selectedCompanyIds, setSelectedCompanyIds] = useState([]);
  const [contactResults, setContactResults] = useState([]);
  const [latestRunCompanyIds, setLatestRunCompanyIds] = useState([]);
  const [isDiscoveringContacts, setIsDiscoveringContacts] = useState(false);
  const [contactError, setContactError] = useState("");
  const [contactNotice, setContactNotice] = useState("");

  useEffect(() => {
    let cancelled = false;
    async function loadExistingData() {
      try {
        const existing = await fetchDiscoveredCompanies(50);
        if (!cancelled && Array.isArray(existing) && existing.length > 0) {
          setCompanies(existing);
          const ids = existing.map((c) => c.id).filter(Boolean);
          if (ids.length > 0) {
            const groupedContacts = await fetchCompanyContacts(ids);
            if (!cancelled && Array.isArray(groupedContacts) && groupedContacts.length > 0) {
              setContactResults(groupedContacts);
            }
          }
        }
      } catch {
        // Ignore initial load failure so user can still submit searches
      }
    }
    loadExistingData();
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
      const discovered = result.companies || [];
      setSearchSummary(result.search);
      setCompanies(discovered);
      setSelectedCompanyIds([]);
    } catch (error) {
      setErrorMessage(error.message || "An unexpected error occurred while searching.");
    } finally {
      setIsLoading(false);
    }
  }

  function handleToggleCompany(companyId) {
    setSelectedCompanyIds((prev) =>
      prev.includes(companyId)
        ? prev.filter((id) => id !== companyId)
        : [...prev, companyId]
    );
  }

  function handleToggleAll(shouldSelectAll) {
    if (!shouldSelectAll) {
      setSelectedCompanyIds([]);
      return;
    }
    setSelectedCompanyIds(companies.map((c) => c.id).filter(Boolean));
  }

  async function handleFindContacts(payload) {
    setIsDiscoveringContacts(true);
    setContactError("");
    setContactNotice("");
    try {
      const response = await discoverCompanyContacts(payload);
      const nextResults = response.results || [];
      setLatestRunCompanyIds(nextResults.map((r) => r.company_id));
      setContactResults((prev) => {
        const updatedIds = new Set(nextResults.map((r) => r.company_id));
        return [...nextResults, ...prev.filter((item) => !updatedIds.has(item.company_id))];
      });
      setContactNotice(
        `Processed ${nextResults.length} selected ${
          nextResults.length === 1 ? "company" : "companies"
        }: found ${response.total_contacts_found} relevant ${
          response.total_contacts_found === 1 ? "contact" : "contacts"
        }.`
      );
    } catch (error) {
      setContactError(error.message || "An unexpected error occurred during contact discovery.");
    } finally {
      setIsDiscoveringContacts(false);
    }
  }

  async function handleToggleContactSelection(contactId, isSelected) {
    setContactError("");
    try {
      const updated = await updateContactSelection(contactId, isSelected);
      setContactResults((prev) =>
        prev.map((group) => ({
          ...group,
          contacts: (group.contacts || []).map((contact) =>
            contact.id === contactId ? { ...contact, is_selected: updated.is_selected } : contact
          ),
        }))
      );
    } catch (error) {
      setContactError(error.message || "Failed to update contact selection.");
    }
  }

  const selectedCompanies = companies.filter((c) => selectedCompanyIds.includes(c.id));

  return (
    <>
      <header className="app-header">
        <div>
          <span className="eyebrow">Jarvis Outbound Pipeline</span>
          <h1>Lead Discovery Agent</h1>
        </div>
      </header>

      <div className="main-content">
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
          selectedCompanyIds={selectedCompanyIds}
          onToggleCompany={handleToggleCompany}
          onToggleAll={handleToggleAll}
        />

        <ContactDiscoverySection
          selectedCompanies={selectedCompanies}
          contactResults={contactResults}
          latestRunCompanyIds={latestRunCompanyIds}
          isDiscovering={isDiscoveringContacts}
          errorMessage={contactError}
          statusNotice={contactNotice}
          onFindContacts={handleFindContacts}
          onToggleContactSelection={handleToggleContactSelection}
        />
      </div>
    </>
  );
}
