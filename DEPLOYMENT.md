# AdaptiveLife PWA — Deployment Guide

This project is configured as a **single production Docker container**: FastAPI serves both the REST API (`/api/v1/*`) and the compiled React/Vite Progressive Web App (`/`).

---

## Option 1: Deploy Free on Render (Recommended)

### Step 1: Push to GitHub
Run inside `C:\Users\Aaradhaya\Desktop\mini\mini`:
```powershell
git init
git add .
git commit -m "Production deployment setup"
git branch -M main
git remote add origin https://github.com/<YOUR_USERNAME>/<YOUR_REPO>.git
git push -u origin main
```
*(The `.gitignore` automatically keeps `.env`, `.venv/`, `node_modules/`, `backend/data/*.db`, and `backend/data/vapid_keys.json` out of GitHub.)*

### Step 2: Create the Service on Render
1. Sign in at https://render.com and click **New → Blueprint** (or **New → Web Service → Connect repo**).
2. Select your GitHub repository — Render automatically reads `render.yaml` and `Dockerfile`.
3. Set these **Environment Variables** in the Render dashboard:

| Variable | Required? | Description |
|---|---|---|
| `LOCAL_JWT_SECRET` | Auto-generated | Signs session JWTs (`render.yaml` generates this automatically). |
| `GEMINI_API_KEY` | Recommended (free) | Enables fast cloud TARS LLM replies (`https://aistudio.google.com/apikey`). |
| `GROQ_API_KEY` | Recommended (free) | Enables sub-second cloud Whisper voice STT inside 512 MB RAM (`https://console.groq.com/keys`). |
| `RESEND_API_KEY` | For OTP on Render Free | Free HTTPS email API (https://resend.com) — **required on Render Free** because Render blocks SMTP ports 25/465/587. |
| `SMTP_USER` | For OTP (Paid/Docker) | Your Gmail address (`you@gmail.com`) — works locally, in Docker Compose, or on Render paid plans. |
| `SMTP_PASSWORD` | For OTP (Paid/Docker) | 16-char Gmail App Password (from Google Account → Security → App passwords). |
| `VAPID_PUBLIC_KEY` | Recommended | Base64 URL-safe public VAPID key so background Web Push subscriptions stay valid across redeploys. |
| `VAPID_PRIVATE_KEY` | Recommended | Matching private VAPID key (PEM or base64). If omitted, keys auto-generate beside `SQLITE_PATH`. |
| `VAPID_SUBJECT` | Optional | Contact URI for push servers, e.g. `mailto:you@gmail.com`. |
| `FIREBASE_PROJECT_ID` | Optional | Enables Firebase RS256 ID token verification (paired with `VITE_FIREBASE_*` build args). |
| `CORS_ORIGINS` | Yes | Your live deployed URL (e.g. `https://your-app.onrender.com`). |

4. Click **Apply / Create Web Service** — your PWA will be live over **HTTPS** at `https://<your-service>.onrender.com` (HTTPS is required for installable PWA, closed-app Web Push notifications, microphone, and `IdleDetector` screen-lock auto-logout!).

> **Important note on SQLite & VAPID persistence:** This build uses `DATABASE_MODE=sqlite` (the full `SupabaseStore` runtime adapter is not wired yet). On Render's *free* plan, local disk resets on redeploy/restart — attach a **Render Persistent Disk** mounted at `/app/data` (Starter plan) OR self-host with **Docker Compose** (below) so both `app.db` and auto-generated `vapid_keys.json` persist permanently. If deploying on an ephemeral disk, explicitly set `VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY` env vars.

---

## Option 2: Self-Host Anywhere with Docker Compose
```bash
cp .env.example .env
# Edit .env with your secrets (LOCAL_JWT_SECRET, GEMINI_API_KEY, GROQ_API_KEY, SMTP_USER, SMTP_PASSWORD)
docker compose up -d --build
```
Your data persists safely inside the `adaptivelife_data` Docker volume at `/app/data/app.db`.

---

## Option 3: Local Host with Local Ollama + Whisper (Zero Cloud Keys)
```powershell
cd C:\Users\Aaradhaya\Desktop\mini\mini\backend
$env:PYTHONPATH = "."
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
