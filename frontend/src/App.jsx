import { useState } from "react";
import LeadDiscoveryPage from "./components/LeadDiscoveryPage";
import ResearchAgentPage from "./components/research/ResearchAgentPage";
import EmailGenerationPage from "./components/email/EmailGenerationPage";
import SalesSignalsPage from "./components/signals/SalesSignalsPage";

const NAV_ITEMS = [
  { id: "discovery", label: "Lead Discovery" },
  { id: "signals", label: "Sales Signals" },
  { id: "research", label: "Research Agent" },
  { id: "email", label: "Email Generation" },
];

export default function App() {
  const [activePage, setActivePage] = useState("discovery");

  return (
    <div className="dashboard-layout">
      <aside className="sidebar" aria-label="Primary navigation">
        <div className="sidebar-brand">
          <span className="eyebrow">Jarvis AI</span>
          <div className="brand-title">Outbound Suite</div>
        </div>

        <nav className="sidebar-nav">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`nav-item ${activePage === item.id ? "active" : ""}`}
              onClick={() => setActivePage(item.id)}
            >
              {item.label}
            </button>
          ))}
        </nav>
      </aside>

      <div className="workspace-content">
        <div className="app-shell">
          {activePage === "discovery" ? (
            <LeadDiscoveryPage />
          ) : activePage === "signals" ? (
            <SalesSignalsPage />
          ) : activePage === "research" ? (
            <ResearchAgentPage />
          ) : (
            <EmailGenerationPage />
          )}
        </div>
      </div>
    </div>
  );
}
