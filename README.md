# SE Estimator (FP + UCP)

This repository contains a software estimation tool that implements Function Point (FP) and Use Case Point (UCP) methodologies. It provides:

- A FastAPI backend exposing estimation and PDF endpoints (`backend/main.py`).
- A React + Vite frontend with a chat-style assistant and a form-based UI for entering counts (`frontend/`).

Notes: the project previously mentioned a Streamlit UI and a root-level CLI entrypoint in older docs; the active app is the React frontend plus the FastAPI backend — there is no `app.py`, Streamlit entrypoint, or project-root `main.py` in this workspace.

Requirements

- Python 3.9+
- Node.js 18+ (for the frontend)

Python dependencies are listed in `requirements.txt` and `backend/requirements.txt` (ReportLab is used for PDF generation, and `huggingface_hub` is optional for LLM assistance).

Quick start — backend (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
python backend\main.py
```

This starts a FastAPI server (default http://0.0.0.0:8000) exposing endpoints:

- `POST /api/estimate` — Accepts project + FP/UCP inputs and returns calculation results.
- `POST /api/report` — Generates a PDF estimation report and returns it as a file.
- `POST /api/chat` and `POST /api/quick_analyze` — Optional wrappers that call a Hugging Face text-generation model when provided with a token.

Quick start — frontend (PowerShell)

```powershell
cd frontend
npm install
npm run dev
```

Open the Vite dev server (usually http://localhost:5173) and use the UI to chat with the assistant or fill the form and generate an estimation PDF.

Hugging Face (optional)

If you want the chat/quick-analyze features to call a hosted LLM, create a Hugging Face access token and provide it in the UI (top-right input). The backend uses `huggingface_hub.InferenceClient` and requires a valid model id when calling the HF inference API.

PDF output

PDF generation is implemented using ReportLab in `main.py` and is reused by the backend `report` endpoint. A sample PDF is included as `sample_crm_estimation_report.pdf`.

Next steps you might want:

1. Improve the chat agent to perform structured FP/UCP extraction and maintain conversational state.
2. Add validation/UX for missing FP/UCP fields in the frontend form.
3. Add automated tests for calculation functions (`calculate_fp`, `calculate_ucp`, `combine_estimates`).

If you want, I can now implement (1) and convert the chat endpoint into a guided interviewer that stores answers and produces a complete estimate from the conversation.
