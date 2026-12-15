export const REPORT_SECTIONS = [
  { key: "company_overview", label: "Company Overview" },
  { key: "business_activities", label: "Business Activities" },
  { key: "products_services", label: "Products & Services" },
  { key: "industries_served", label: "Industries Served" },
  { key: "geographic_markets", label: "Geographic Markets & Locations" },
  { key: "projects_and_developments", label: "Major Projects & Developments" },
  { key: "key_clients_partnerships", label: "Key Clients & Partnerships" },
  { key: "business_challenges", label: "Potential Business Challenges & Pain Points" },
  { key: "potential_opportunities", label: "Potential Opportunities for Our Company" },
  { key: "outreach_findings", label: "Relevant Findings for Future Outreach" },
];

/**
 * Convert a single company research report into clean Markdown,
 * preserving its exact content and sources without adding UI chrome.
 */
export function formatReportAsMarkdown(report) {
  if (!report) {
    return "";
  }

  const title = report.company_name || report.normalized_domain || "Company Research Report";
  const researchedAt = report.research_date
    ? new Date(report.research_date).toISOString()
    : "N/A";

  const lines = [
    `# ${title}`,
    "",
    `- **Domain:** ${report.normalized_domain || "N/A"}`,
    `- **Website:** ${report.website || "N/A"}`,
    `- **Research Date:** ${researchedAt}`,
    "",
  ];

  for (const section of REPORT_SECTIONS) {
    const content = report[section.key] || "Not available from retrieved sources.";
    lines.push(`## ${section.label}`);
    lines.push("");
    lines.push(content);
    lines.push("");
  }

  const sources = Array.isArray(report.sources) ? report.sources : [];
  lines.push(`## Research Sources (${sources.length})`);
  lines.push("");
  if (sources.length > 0) {
    for (const src of sources) {
      const label = (src.source_title || src.source_url || "").replace(/\]/g, "\\]");
      const typePrefix = src.source_type ? `[${src.source_type}] ` : "";
      lines.push(`- ${typePrefix}[${label}](${src.source_url})`);
    }
  } else {
    lines.push("No sources recorded.");
  }

  return lines.join("\n").trimEnd() + "\n";
}
