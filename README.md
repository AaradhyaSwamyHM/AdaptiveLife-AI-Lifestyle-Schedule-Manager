# AdaptiveLife — AI-Powered Adaptive Lifestyle & Schedule Manager (PWA)

**VTU Mini Project (`BAIPRJ506`) — B.E. in Artificial Intelligence & Machine Learning**  
**Institution:** Bapuji Institute of Engineering and Technology, Davanagere  
**Batch No. 28:** Aaradhya Swamy H M (`4BD24AI001`), Akshata B Itagi (`4BD24AI010`), B R Sharanabasava (`4BD24AI026`)  
**Guide:** Prof. Mamatha S K • **SDG Alignment:** SDG 3 — Good Health and Well-being

---

## Key Features

1. **Closed-App Background Web Push Notifications (`pywebpush` + VAPID + Service Worker)**
   - Delivers real OS-level reminders **even when the website or browser is closed** on desktop & mobile (Chrome, Edge, Firefox, Android, and iOS 16.4+ installed PWAs).
   - Mandatory post-login **Notification Gate** ensures reminders are enabled before entering the app, with device-specific setup guidance (including iPhone/iPad *Share → Add to Home Screen*).
   - 60-second **APScheduler** background worker checks upcoming sessions, starting-now alerts, progress checks, deadlines, overdue tasks, timer auto-completions, and snoozed/quiet-hours queued alerts.
   - Auto-generates and persists EC P-256 VAPID keys beside `SQLITE_PATH` (or uses `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` env vars in cloud deployments).

2. **Deterministic Adaptive Scheduling Engine (`backend/app/scheduler/engine.py`)**
   - Weighted heuristic formula: `0.35 * Urgency + 0.30 * Priority + 0.20 * Fit + 0.10 * Preference + 0.05 * Learning`
   - Protects fixed commitments, respects wake/sleep bounds, availability windows, breaks, and deadlines.
   - Every change creates an **approval-gated schedule proposal** with diffs and reason codes—never silently overwriting your timetable.

3. **Automatic Task Timer & `HH:MM` Effort Tracking**
   - Daily effort uses validated **`HH:MM`** input (`00:15`–`16:00`) across task creation and cards.
   - Starting a task runs a persistent **Automatic Task Timer** (live `HH:MM:SS` ticking, 30s server sync, pause/resume) and automatically marks the task **completed at 100%** when time finishes—even if the browser is closed.

4. **TARS — English AI Voice Assistant (`backend/app/chatbot/`)**
   - **LLM:** Prefers free **Gemini (`gemini-2.5-flash`)** when `GEMINI_API_KEY` is set, or local **Ollama (`phi4-mini:latest`)** offline, with deterministic RAG fallback.
   - **STT:** Prefers free **Groq Cloud Whisper (`whisper-large-v3-turbo`)** when `GROQ_API_KEY` is set, or local **faster-whisper `small.en`**.
   - **TTS:** Free Microsoft Neural English voices via **`edge-tts`** (auto-speaks replies when you use voice input).
   - Multi-day schedule access (up to 14 days), structured task parsing (`name:`, `priority:`, `DD-MM-YYYY`, `HH:MM`), `MODIFY_TASK`, `DELETE_TASK`, and nested drill-down settings (30 avatars, themes, chat colors, voice accents, humor/style).

5. **Real-Time Progress & Weekly Productivity Report**
   - Tab order: **Live Task → Daily Summary → Category → Weekly Report**.
   - Interactive **`< Weekly >`** navigation switches smoothly across previous, current, and future weeks with a **`This Week`** reset chip, KPI cards, Daily Task Completion bar chart, Task Distribution donut, 4-week trend line, Key Insights, and Top Productive Time Slots.

6. **Authentication, Security & Personalization**
   - Supports **Local JWT Auth** and optional **Firebase Authentication** (RS256 verified on backend) with **W3C `IdleDetector`** auto-logout **only when the device screen locks**.
   - Forgot-Password **6-digit OTP** login via **Resend HTTPS API** (Render Free compatible) or Gmail SMTP, with a 2-minute resend cooldown.
   - Password verification required for permanent account deletion (`DELETE /api/v1/account`).
   - 8 full-app light/dark themes, auto-detected region & IANA time zone (geolocation + `Intl` fallback), and a floating bottom navigation dock on desktop & mobile.

---

## Tech Stack

| Layer | Technology |
|---|---|
| **Frontend (PWA)** | React 18, TypeScript, Vite 6, `vite-plugin-pwa` (Workbox + custom `push-sw.js`), Recharts, Lucide Icons |
| **Backend API** | Python 3.12+, FastAPI, Pydantic v2, APScheduler, `pywebpush`, `pyjwt`, `cryptography` |
| **Database** | SQLite (WAL mode, auto-migrated schema) |
| **AI & Voice** | Gemini API / Ollama (`phi4-mini:latest`), Groq Whisper / `faster-whisper` (`small.en`), `edge-tts`, TF-IDF RAG |
| **Deployment** | Vercel (Frontend PWA) + Render / Docker Compose (Backend API & background worker) |

---

## Project Structure

```text
Mini_Project/
├── backend/
│   ├── app/
│   │   ├── api/v1/          # Auth/OTP, profile, tasks, schedule, reports, chat, notifications
│   │   ├── chatbot/         # TARS intent router, RAG engine, Ollama/Gemini client, Whisper/TTS
│   │   ├── core/            # Config, SQLiteStore, JWT/Firebase auth, logging, timezone helpers
│   │   ├── models/          # Pydantic schemas
│   │   ├── scheduler/       # Deterministic weighted scheduling engine
│   │   ├── services/        # Task timer, schedule, report, and Web Push services
│   │   └── workers/         # 60s APScheduler reminder & timer sweep
│   ├── tests/               # Pytest integration suite
│   ├── requirements.txt
│   └── requirements-cloud.txt
├── frontend/
│   ├── public/              # PWA icons & push-sw.js (closed-app push/click handlers)
│   ├── src/
│   │   ├── app/             # App shell, AuthContext, screen-lock auto-logout
│   │   ├── components/      # NotificationGate, NotificationCentreModal, TaskDetailModal, ProposalBanner
│   │   ├── features/        # Auth, HomeSchedule, Progress, WeeklyReport, Tasks, TARS Chatbot, Profile
│   │   ├── firebase/        # Optional Firebase Auth helpers
│   │   ├── pwa/             # Web Push subscription manager & offline mutation queue
│   │   └── services/        # Typed API client
│   └── vite.config.ts
├── Dockerfile               # Single-container production build
├── docker-compose.yml       # Self-hosted deployment with persistent /app/data volume
├── render.yaml              # Render Blueprint configuration
├── DEPLOYMENT.md            # Detailed deployment guide
└── .env.example             # Environment variable template
```

---

## Local Development

### 1. Backend (FastAPI + SQLite)
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
*(Or create a new venv and install `pip install -r requirements.txt`.)*

### 2. Frontend (React + Vite PWA)
```powershell
cd frontend
npm install
npm run dev        # Dev server on http://localhost:5173 (proxies /api -> 127.0.0.1:8000)
# OR build static bundle served directly by FastAPI on http://127.0.0.1:8000:
npm run build
```

### 3. Run Tests
```powershell
# Backend tests
cd backend
$env:PYTHONPATH="."; $env:OPENBLAS_NUM_THREADS="1"
.\.venv\Scripts\python.exe -m pytest -q

# Frontend typecheck, unit tests & production build
cd frontend
npx tsc --noEmit
npx vitest run --pool=forks --poolOptions.forks.singleFork
npm run build
```

---

## Deployment (GitHub + Vercel + Render)

1. **Frontend → Vercel:** Import this repo on [Vercel](https://vercel.com), set **Root Directory** to `frontend`, and set:
   - `VITE_API_BASE_URL=https://<your-render-service>.onrender.com/api/v1`
2. **Backend → Render:** Deploy via **New → Blueprint** using [render.yaml](render.yaml) and [Dockerfile](Dockerfile), and configure:
   - `CORS_ORIGINS=https://<your-vercel-app>.vercel.app`
   - `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` *(keeps Web Push valid across redeploys)*
   - `RESEND_API_KEY` *(for Forgot-Password OTP on Render Free)*
   - `GEMINI_API_KEY` & `GROQ_API_KEY` *(recommended free cloud LLM & STT)*
3. **Docker Compose (Alternative):** Copy `.env.example` to `.env`, fill secrets, and run:
   ```powershell
   docker compose up -d --build
   ```

See [DEPLOYMENT.md](DEPLOYMENT.md) for the full checklist and persistence notes.

---

## Security Note
Never commit `.env`, `backend/data/app.db`, or `backend/data/vapid_keys.json` — all are excluded by `.gitignore`.
