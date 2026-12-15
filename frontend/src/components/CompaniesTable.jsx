function formatLocation(city, country) {
  if (city && country) {
    return `${city}, ${country}`;
  }
  return city || country || "—";
}

function formatEmployees(count) {
  if (count === null || count === undefined) {
    return "—";
  }
  return Number(count).toLocaleString();
}

export default function CompaniesTable({
  companies,
  hasSearched,
  isLoading,
  selectedCompanyIds = [],
  onToggleCompany,
  onToggleAll,
}) {
  const selectableIds = companies.map((company) => company.id).filter(Boolean);
  const selectedSet = new Set(selectedCompanyIds);
  const allSelected =
    selectableIds.length > 0 && selectableIds.every((id) => selectedSet.has(id));

  return (
    <section className="card table-card">
      <div className="table-header">
        <div>
          <h2>Discovered Companies</h2>
          <p>
            {companies.length} {companies.length === 1 ? "company" : "companies"} displayed
            {selectedCompanyIds.length > 0 ? ` · ${selectedCompanyIds.length} selected` : ""}
          </p>
        </div>
      </div>

      {isLoading ? (
        <div className="empty-state">Fetching companies from Apollo and saving to PostgreSQL...</div>
      ) : companies.length === 0 ? (
        <div className="empty-state">
          {hasSearched
            ? "No companies matched these filters. Try broadening the industry, geography, or employee range."
            : "Submit the structured filters above to discover companies."}
        </div>
      ) : (
        <div className="table-wrapper">
          <table>
            <thead>
              <tr>
                <th className="checkbox-col">
                  <input
                    type="checkbox"
                    aria-label="Select all companies"
                    checked={allSelected}
                    onChange={(e) => onToggleAll?.(e.target.checked)}
                  />
                </th>
                <th>Company</th>
                <th>Domain / Website</th>
                <th>Industry</th>
                <th>Headquarters</th>
                <th className="num-col">Employees</th>
                <th>Apollo ID</th>
              </tr>
            </thead>
            <tbody>
              {companies.map((company) => {
                const isSelected = selectedSet.has(company.id);
                return (
                  <tr key={company.id || company.apollo_id} className={isSelected ? "row-selected" : ""}>
                    <td className="checkbox-col">
                      <input
                        type="checkbox"
                        aria-label={`Select ${company.company_name}`}
                        checked={isSelected}
                        onChange={() => onToggleCompany?.(company.id)}
                      />
                    </td>
                    <td>
                      <div className="company-name">{company.company_name}</div>
                    </td>
                    <td>
                      {company.website ? (
                        <a
                          href={company.website}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="domain-link"
                        >
                          {company.domain || company.website}
                        </a>
                      ) : (
                        <span>{company.domain || "—"}</span>
                      )}
                    </td>
                    <td>{company.industry || "—"}</td>
                    <td>{formatLocation(company.city, company.country)}</td>
                    <td className="num-col">{formatEmployees(company.employee_count)}</td>
                    <td>
                      <code className="apollo-id">{company.apollo_id}</code>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
