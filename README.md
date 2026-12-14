# Jarvis — Lead Discovery Module

Structured B2B lead discovery module built with **FastAPI**, **SQLAlchemy**, **Alembic**, **Supabase PostgreSQL**, and **React + Vite**, powered by Apollo.io's Company Search API (`POST /api/v1/mixed_companies/search`).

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
│   │   ├── script.py.mako
│   │   └── versions/
│   │       └── 0001_initial_lead_discovery_tables.py
│   ├── app/
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── main.py
│   │   ├── models.py
│   │   ├── schemas.py
│   │   ├── repositories/lead_repository.py
│   │   ├── routers/discovery.py
│   │   └── services/
│   │       ├── apollo_client.py
│   │       ├── data_processor.py
│   │       └── discovery_service.py
│   └── tests/
└── frontend/
    ├── index.html
    ├── package.json
    ├── vite.config.js
    └── src/
        ├── App.jsx
        ├── App.css
        ├── main.jsx
        ├── api/discoveryApi.js
        └── components/
            ├── CompaniesTable.jsx
            ├── DiscoveryForm.jsx
            └── SearchSummary.jsx
```

## Prerequisites

- Python 3.11+
- Node.js 20+ and npm
- Apollo.io API key
- Supabase PostgreSQL connection string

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

3. Configure environment variables in `backend/.env` (copy from `backend/.env.example`):

   ```env
   APOLLO_API_KEY=your_apollo_api_key_here
   OPENAI_API_KEY=your_openai_api_key_here
   DATABASE_URL=postgresql://postgres:your_password@db.your-project-ref.supabase.co:5432/postgres?sslmode=require
   ```

   > `OPENAI_API_KEY` is reserved for future Jarvis agents and is not required for Lead Discovery.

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
