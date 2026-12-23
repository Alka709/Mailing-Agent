# Jarvis — Outbound Suite

B2B outbound suite built with **FastAPI**, **SQLAlchemy**, **Alembic**, **Supabase PostgreSQL**, and **React + Vite**, covering four modules:

- **Lead Discovery** (Apollo Company Search + Hunter.io Contact Discovery)
- **Sales Signals** (Crustdata company/signal discovery, caching, scoring, CSV export, and confirmed contact email reveal)
- **Research Agent** (Firecrawl + Tavily + switchable OpenAI/Gemini company research reports)
- **Email Generation** (grounded 3–5 step outreach sequences using research reports, `product-marketing.md`, and local cold-email skill files)

## Project Structure

```text
.
├── .gitignore
├── README.md
├── backend/
│   ├── .env.example
│   ├── alembic.ini
│   ├── requirements.txt
│   ├── alembic/
│   │   ├── env.py
│   │   └── versions/
│   │       ├── 0001_initial_lead_discovery_tables.py
│   │       ├── 0002_research_agent_tables.py
│   │       ├── 0003_contact_discovery_tables.py
│   │       ├── 0004_email_drafts_table.py
│   │       ├── 0005_email_draft_campaign_focus.py
│   │       ├── 0006_email_sequences_tables.py
│   │       └── 0007_sales_signals_tables.py
│   ├── agents/email_personalization/
│   ├── app/
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── main.py
│   │   ├── models.py
│   │   ├── schemas.py
│   │   ├── repositories/
│   │   ├── routers/
│   │   ├── services/
│   │   ├── sales_signals/
│   │   ├── research/
│   │   └── email_generation/
│   └── tests/
└── frontend/
    ├── index.html
    ├── package.json
    ├── vite.config.js
    └── src/
        ├── App.jsx
        ├── App.css
        ├── main.jsx
        ├── api/
        └── components/
            ├── LeadDiscoveryPage.jsx
            ├── signals/SalesSignalsPage.jsx
            ├── research/ResearchAgentPage.jsx
            └── email/EmailGenerationPage.jsx
```

## Prerequisites

- Python 3.11+
- Node.js 20+ and npm
- Supabase PostgreSQL connection string (`DATABASE_URL`)
- API keys for the modules you run: Apollo, Hunter, Crustdata, Tavily, Firecrawl, and OpenAI or Gemini

## Backend Setup

1. Create and activate a virtual environment inside `backend/`:

   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install Python dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

3. Configure environment variables in `backend/.env` (see [backend/.env.example](backend/.env.example)):

   ```env
   APOLLO_API_KEY=your_apollo_api_key_here
   HUNTER_API_KEY=your_hunter_api_key_here
   LLM_PROVIDER=openai
   OPENAI_API_KEY=your_openai_api_key_here
   OPENAI_MODEL=gpt-4o-mini
   GEMINI_API_KEY=your_gemini_api_key_here
   GEMINI_MODEL=gemini-2.5-flash
   TAVILY_API_KEY=your_tavily_api_key_here
   FIRECRAWL_API_KEY=your_firecrawl_api_key_here
   CRUSTDATA_API_KEY=
   DATABASE_URL=postgresql://postgres:your_password@db.your-project-ref.supabase.co:5432/postgres?sslmode=require
   ```

4. Run Alembic database migrations against Supabase PostgreSQL:

   ```powershell
   alembic upgrade head
   ```

5. Start the FastAPI server:

   ```powershell
   uvicorn app.main:app --reload --port 8000
   ```

   API docs will be available at `http://127.0.0.1:8000/docs`.

## Frontend Setup

1. Install dependencies in `frontend/`:

   ```powershell
   cd frontend
   npm install
   ```

2. Start the Vite development server:

   ```powershell
   npm run dev
   ```

   Open `http://localhost:5173` in your browser. Vite proxies `/api` requests to `http://127.0.0.1:8000`.

## Running Tests

From `backend/`:

```powershell
pytest -v
```
