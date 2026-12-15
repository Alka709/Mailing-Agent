import assert from "node:assert/strict";
import test from "node:test";
import { formatReportAsMarkdown } from "../src/utils/reportMarkdown.js";

test("formatReportAsMarkdown converts two different reports independently without UI chrome", () => {
  const reportA = {
    id: "r1",
    company_name: "Resend",
    normalized_domain: "resend.com",
    website: "https://resend.com",
    research_date: "2026-12-14T18:19:50.000Z",
    company_overview: "[Verified] Email API for developers.",
    business_activities: "- Transactional email infrastructure",
    products_services: "Email API, SMTP relay",
    industries_served: "Software, SaaS",
    geographic_markets: "Global",
    projects_and_developments: "Launched React Email",
    key_clients_partnerships: "No verified clients or partnerships found in the retrieved sources.",
    business_challenges: "[Inference] Deliverability competition",
    potential_opportunities: "[Inference] Outbound dev-tool integration",
    outreach_findings: "[Verified] Active developer ecosystem",
    sources: [
      { id: "s1", source_type: "Firecrawl", source_title: "Resend Home", source_url: "https://resend.com" },
      { id: "s2", source_type: "Tavily", source_title: "Resend Docs", source_url: "https://resend.com/docs" },
    ],
  };

  const reportB = {
    id: "r2",
    company_name: "Linear",
    normalized_domain: "linear.app",
    website: "https://linear.app",
    research_date: "2026-12-14T18:19:55.000Z",
    company_overview: "[Verified] Product development platform.",
    business_activities: "Issue tracking & roadmaps",
    products_services: "Linear App",
    industries_served: "Engineering teams",
    geographic_markets: "Global",
    projects_and_developments: "Linear Asks",
    key_clients_partnerships: "No verified clients or partnerships found in the retrieved sources.",
    business_challenges: "[Inference] Enterprise migration friction",
    potential_opportunities: "[Inference] Workflow automation",
    outreach_findings: "[Verified] Product-led growth",
    sources: [],
  };

  const mdA = formatReportAsMarkdown(reportA);
  const mdB = formatReportAsMarkdown(reportB);

  assert.match(mdA, /^# Resend\n/);
  assert.match(mdA, /## Company Overview\n\n\[Verified\] Email API for developers\./);
  assert.match(mdA, /- Transactional email infrastructure/);
  assert.match(mdA, /## Research Sources \(2\)/);
  assert.match(mdA, /- \[Firecrawl\] \[Resend Home\]\(https:\/\/resend\.com\)/);
  assert.doesNotMatch(mdA, /Linear/);
  assert.doesNotMatch(mdA, /Research Jobs & Progress/);

  assert.match(mdB, /^# Linear\n/);
  assert.match(mdB, /## Research Sources \(0\)\n\nNo sources recorded\./);
  assert.doesNotMatch(mdB, /Resend/);
});
