# AdaptiveLife User Guide

AdaptiveLife is a React Progressive Web App (PWA) with a FastAPI backend. It manages tasks, adaptive schedules, automatic task timers, progress reports, notifications, and an English voice assistant named TARS.

This guide explains how to install, run, configure, use, test, and deploy the project.

## 1. What You Need

### Required

- Windows 10 or 11
- Python 3.12 or newer
- Node.js 20 or newer
- npm 10 or newer
- A modern browser:
  - Microsoft Edge or Google Chrome is recommended
  - Firefox is also supported
  - Safari support for installed PWAs requires iOS/iPadOS 16.4 or newer

Check the installed versions:

```powershell
python --version
node --version
npm --version
```

### Optional

- Docker Desktop for the container deployment
- Ollama for fully local AI chat
- A Gemini API key for fast cloud LLM responses
- A Groq API key for cloud speech-to-text
- A Brevo or Resend account for forgot-password OTP email on hosted deployments
- A Gmail App Password for local or Docker SMTP
- A Firebase project for Firebase Authentication

## 2. Project Layout

```text
Mini_Project/
|-- backend/
|   |-- app/
|   |   |-- api/v1/       FastAPI routes
|   |   |-- chatbot/      TARS, RAG, Gemini, Ollama, STT, and TTS
|   |   |-- core/         Settings, database, authentication, and timezone
|   |   |-- models/       Pydantic request and response models
|   |   |-- scheduler/    Adaptive scheduling engine
|   |   |-- services/     Tasks, reports, schedules, and push notifications
|   |   `-- workers/      Background reminder and timer worker
|   |-- data/             SQLite database and generated VAPID keys
|   |-- tests/            Backend pytest tests
|   |-- requirements.txt  Full local dependencies
|   `-- requirements-cloud.txt
|-- frontend/
|   |-- public/           PWA icons and push service worker
|   `-- src/              React and TypeScript source
|-- Dockerfile
|-- docker-compose.yml
|-- render.yaml
|-- .env.example
|-- DEPLOYMENT.md
`-- README.md
```

## 3. Quick Start for Windows

Open PowerShell in the project folder:

```powershell
cd C:\Users\Aaradhaya\Desktop\mini\Mini_Project
Copy-Item .env.example .env
```

For a basic local installation, the default values in `.env` are sufficient to start. Change `LOCAL_JWT_SECRET` before sharing or deploying the app.

### Option A: Run Backend and Frontend Separately

This is the recommended mode for development.

#### Step 1: Create the backend environment

```powershell
cd C:\Users\Aaradhaya\Desktop\mini\Mini_Project\backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

If PowerShell blocks virtual environment activation, run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

#### Step 2: Start the backend

From `backend`:

```powershell
$env:PYTHONPATH="."
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The API will be available at:

- App: http://127.0.0.1:8000
- API base: http://127.0.0.1:8000/api/v1
- Health check: http://127.0.0.1:8000/api/v1/health
- Interactive API docs: http://127.0.0.1:8000/docs

#### Step 3: Install and start the frontend

Open another PowerShell window:

```powershell
cd C:\Users\Aaradhaya\Desktop\mini\Mini_Project\frontend
npm install
npm run dev
```

Open http://localhost:5173.

The Vite development server proxies `/api` requests to the backend at `127.0.0.1:8000`.

### Option B: Build and Serve Everything with the Backend

This mode matches the production container behavior.

```powershell
cd C:\Users\Aaradhaya\Desktop\mini\Mini_Project\frontend
npm install
npm run build

cd C:\Users\Aaradhaya\Desktop\mini\Mini_Project\backend
.\.venv\Scripts\Activate.ps1
$env:PYTHONPATH="."
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. FastAPI serves the built PWA when `frontend/dist` exists.

### Option C: Run with Docker Compose

Start Docker Desktop, copy the environment template, edit `.env`, and run:

```powershell
cd C:\Users\Aaradhaya\Desktop\mini\Mini_Project
Copy-Item .env.example .env
docker compose up -d --build
```

Open http://localhost:8000.

Useful Docker commands:

```powershell
docker compose ps
docker compose logs -f adaptivelife
docker compose restart adaptivelife
docker compose down
```

The SQLite database is stored in the `adaptivelife_data` Docker volume. It is preserved by `docker compose down`, but is lost only if the named volume is explicitly removed.

## 4. Environment Configuration

The backend loads `.env` from the project root and, if present, `backend/.env`. Set secrets only in ignored `.env` files or deployment environment settings.

### Core settings

| Variable | Default or example | Purpose |
|---|---|---|
| `APP_ENV` | `development` | Set to `production` for deployment |
| `DATABASE_MODE` | `sqlite` | Current supported local database mode |
| `SQLITE_PATH` | `backend/data/app.db` | SQLite database location |
| `LOCAL_JWT_SECRET` | Change the template value | Signs local login JWTs; use a long random value in production |
| `CORS_ORIGINS` | Localhost origins | Comma-separated origins allowed to call the API |
| `ENABLE_SCHEDULER_WORKER` | `true` | Runs reminders, timer checks, and progress checks |
| `DISABLE_LOCAL_WHISPER` | `false` | Disable local faster-whisper to reduce memory use |

Generate a local JWT secret:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### Frontend settings

| Variable | Example | Purpose |
|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:8000/api/v1` | API base for local or deployed frontend builds |

If the frontend is served by FastAPI, `/api/v1` is a suitable value. These variables are embedded at build time, not read from `.env` dynamically after a browser build.

### Firebase Authentication

Create a Firebase web app and set:

```text
VITE_FIREBASE_API_KEY=
VITE_FIREBASE_AUTH_DOMAIN=
VITE_FIREBASE_PROJECT_ID=
VITE_FIREBASE_STORAGE_BUCKET=
VITE_FIREBASE_MESSAGING_SENDER_ID=
VITE_FIREBASE_APP_ID=
FIREBASE_PROJECT_ID=
```

When Firebase web values are configured, the sign-in screen uses Firebase email/password and Google sign-in. The backend verifies Firebase ID tokens using the `FIREBASE_PROJECT_ID`.

### AI and voice settings

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY` | Enables `gemini-2.5-flash` cloud responses |
| `GEMINI_MODEL` | Changes the Gemini model name |
| `GROQ_API_KEY` | Enables Groq Whisper speech-to-text |
| `GROQ_STT_MODEL` | Defaults to `whisper-large-v3-turbo` |
| `OLLAMA_BASE_URL` | Local Ollama URL, usually `http://127.0.0.1:11434` |
| `OLLAMA_MODEL` | Local model name, default `phi4-mini:latest` |
| `WHISPER_MODEL` | Local faster-whisper model, default `small.en` |
| `WHISPER_CACHE_DIR` | Optional model cache location |
| `TTS_VOICE` | Neural voice, for example `en-US-GuyNeural` or `en-IN-NeerjaNeural` |

For local AI:

1. Install Ollama.
2. Download the model:

```powershell
ollama pull phi4-mini:latest
```

3. Confirm Ollama is running at http://127.0.0.1:11434.

If no cloud or local chat provider is available, TARS returns a deterministic rule-based response.

For local Whisper, install `faster-whisper` from `requirements.txt`. The model is downloaded or loaded when needed. For low-memory hosted containers, set `DISABLE_LOCAL_WHISPER=true` and configure `GROQ_API_KEY`.

### Forgot-password email

Choose one method:

- **Brevo API:** set `BREVO_API_KEY`, `BREVO_FROM_EMAIL`, and `BREVO_FROM_NAME`.
- **Resend API:** set `RESEND_API_KEY` and `RESEND_FROM_EMAIL`.
- **Gmail SMTP:** set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, and `SMTP_FROM_EMAIL`.

For Gmail, create a Google App Password. Do not use your normal Gmail password.

Render blocks common SMTP ports on its Free plan, so use Brevo or Resend there. SMTP can work locally, in Docker, or on paid hosting.

### Web Push notifications

The app requires notification permission and a service worker.

Set persistent VAPID keys in production:

```text
VAPID_PUBLIC_KEY=
VAPID_PRIVATE_KEY=
VAPID_SUBJECT=mailto:you@example.com
```

If keys are empty, the backend generates an EC P-256 key pair beside `SQLITE_PATH`. Use fixed keys in hosted deployments so subscriptions remain valid across redeployments.

To keep notifications working:

- Serve the app over HTTPS for production or use localhost for local testing.
- Do not block notification permission.
- Keep notification permission enabled for the installed PWA.
- Reopening the app can resynchronize the browser subscription.

## 5. First-Time Use

1. Open AdaptiveLife.
2. Choose **Sign Up** or **Sign In**.
3. Enter an email, password, and full name for local registration.
4. If registration OTP is enabled by the server flow, enter the six-digit code sent to the email.
5. Allow notifications when the Notification Gate appears.
6. Configure the profile and availability windows.
7. Add tasks and fixed commitments.
8. Review and approve generated schedule proposals.

The Notification Gate is mandatory in browsers that support notifications. Unsupported environments may proceed without the gate.

## 6. Using the Application

### Home: Daily Schedule

The Home page shows fixed commitments and task sessions for the selected day.

- Select a date to inspect the schedule.
- Open a session or task for details.
- Review pending proposals.
- Approve an adaptive proposal to apply it.
- Reject a proposal to leave the current schedule unchanged.

Schedule changes are proposal-gated: the app does not silently overwrite existing schedule blocks.

### Tasks

Use **Add / Modify Task** to create or edit a task.

Enter:

- Task name and description
- Category
- Priority
- Start date
- Deadline
- Daily effort in `HH:MM` format
- Any task-specific details supported by the form

Validated effort examples:

- `00:15`
- `01:30`
- `08:00`

Actions include:

- Start or resume a timer
- Pause a timer
- Mark a task complete
- Mark it delayed or skipped
- Edit or delete it
- Open the task detail view

The timer tracks `HH:MM:SS`, synchronizes periodically, and may complete the task automatically when its required effort is reached.

### Progress

The Progress area contains:

- Live task progress
- Daily summary
- Category breakdown
- Weekly report

The weekly report includes task completion KPIs, a completion chart, task distribution, a multi-week trend, key insights, and productive time slots. Use the previous, next, and **This Week** controls to change the displayed week.

### TARS Chat Assistant

TARS accepts English text and, when microphone permissions and speech-to-text are available, voice input.

Example commands:

```text
Add task: Study Python
priority: high
deadline: 30-12-2026
effort: 01:30
```

TARS can:

- Answer questions from the user's live task and schedule context
- Create tasks
- Modify tasks
- Delete tasks
- Access multiple upcoming schedule days
- Read answers aloud using neural TTS
- Clear its own chat history

Voice features require browser microphone access and an available STT provider. Groq or local faster-whisper provides transcription; text chat works without it.

### Profile

Configure:

- Full name and role
- Interests, hobbies, and goals
- Time zone and language
- Wake and sleep time
- Preferred working window
- Session length and break length
- Learning/adaptation mode
- Notification lead time and quiet hours
- Theme and accessibility settings

You can export user data from the profile data controls where available.

### Account and Password

- **Forgot password:** request a six-digit OTP or, with Firebase, use Firebase's reset-link flow.
- **Resend cooldown:** OTP resend is limited for two minutes.
- **Permanent deletion:** account deletion requires password verification.
- **Firebase logout:** local Firebase sessions persist until explicit sign-out or supported screen-lock behavior.

## 7. Install the PWA

### Desktop Chrome or Edge

1. Open the app over HTTPS or localhost.
2. Open the browser menu.
3. Choose **Install AdaptiveLife** or **Cast, save and share > Install page as app**.
4. Launch it from the Start menu or desktop shortcut.

### Android

1. Open the app in Chrome.
2. Open the browser menu.
3. Choose **Install app** or **Add to Home screen**.
4. Allow notifications after installation.

### iPhone or iPad

1. Open the app in Safari.
2. Tap **Share**.
3. Tap **Add to Home Screen**.
4. Open the installed PWA.
5. Allow notifications in the app and system notification settings.

Closed-app push notifications depend on browser and operating-system support. Keep notification permission enabled and do not rely on Web Push in browsers or modes that disable background notifications.

## 8. Testing

### Backend tests

From the project root:

```powershell
cd C:\Users\Aaradhaya\Desktop\mini\Mini_Project\backend
$env:PYTHONPATH="."
$env:OPENBLAS_NUM_THREADS="1"
python -m pytest -q
```

To run the existing test files explicitly:

```powershell
python -m pytest -q tests
```

### Frontend checks

```powershell
cd C:\Users\Aaradhaya\Desktop\mini\Mini_Project\frontend
npx tsc --noEmit
npx vitest run --pool=forks --poolOptions.forks.singleFork
npm run build
```

### Smoke test

After startup:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/health"
```

The response should report `status: ok` and the configured database mode.

## 9. Deployment

### Render

The repository includes `render.yaml` for a Docker web service.

1. Push the project to GitHub.
2. In Render, select **New > Blueprint**.
3. Select the repository.
4. Configure secret environment variables.
5. Deploy the service.
6. If using a custom frontend host, set `CORS_ORIGINS` to the deployed frontend origin.

Recommended production variables:

- `APP_ENV=production`
- `DATABASE_MODE=sqlite`
- `SQLITE_PATH=/app/data/app.db`
- `LOCAL_JWT_SECRET=<strong random secret>`
- `DISABLE_LOCAL_WHISPER=true`
- `ENABLE_SCHEDULER_WORKER=true`
- `CORS_ORIGINS=https://<your-service>.onrender.com`
- `VAPID_PUBLIC_KEY`
- `VAPID_PRIVATE_KEY`
- `VAPID_SUBJECT`
- `GEMINI_API_KEY` or `GROQ_API_KEY`, if desired
- `BREVO_API_KEY` or `RESEND_API_KEY`, if OTP email is required

Render's free disk is ephemeral. Attach a persistent disk for `/app/data` or use fixed VAPID keys and accept that SQLite data may reset on redeploy or restart. A Docker host or paid persistent disk is recommended for durable data.

### Single Docker container

The Docker image builds the frontend and serves it from FastAPI.

```powershell
docker compose up -d --build
```

The container exposes port `8000` and performs an API health check at `/api/v1/health`.

### Vercel plus Render

A separate frontend deployment is optional.

1. Deploy the frontend from the `frontend` directory on Vercel.
2. Set `VITE_API_BASE_URL=https://<render-service>.onrender.com/api/v1`.
3. Build and deploy the frontend.
4. Set the Render `CORS_ORIGINS` variable to the Vercel origin.

Firebase variables must be supplied at frontend build time.

## 10. Data and Privacy

- SQLite data is stored in `backend/data/app.db` for local development.
- Docker data is stored in the `adaptivelife_data` volume.
- VAPID keys can be stored in `backend/data/vapid_keys.json`.
- Chat history and user data are associated with the signed-in user.
- Never commit `.env`, SQLite database files, private VAPID keys, or Firebase service-account files.
- Use the profile account controls to export or delete account data where available.

Before backing up or resetting:

```powershell
Copy-Item C:\Users\Aaradhaya\Desktop\mini\Mini_Project\backend\data\app.db C:\Users\Aaradhaya\Desktop\mini\Mini_Project\backend\data\app.db.backup
```

Stop the server before copying a live SQLite database.

To reset local data, stop the server and delete only the specific database and WAL files:

```powershell
Remove-Item C:\Users\Aaradhaya\Desktop\mini\Mini_Project\backend\data\app.db
Remove-Item C:\Users\Aaradhaya\Desktop\mini\Mini_Project\backend\data\app.db-shm -ErrorAction SilentlyContinue
Remove-Item C:\Users\Aaradhaya\Desktop\mini\Mini_Project\backend\data\app.db-wal -ErrorAction SilentlyContinue
```

Restart the backend to recreate the database.

## 11. Troubleshooting

### Backend does not start

- Confirm Python is 3.12 or newer.
- Recreate the virtual environment:

```powershell
cd C:\Users\Aaradhaya\Desktop\mini\Mini_Project\backend
Remove-Item -Recurse -Force .venv
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

- Confirm port `8000` is not already in use.
- Check `.env` syntax and environment variable names.

### Frontend cannot reach the backend

- Confirm the backend is running at http://127.0.0.1:8000.
- Open http://127.0.0.1:8000/api/v1/health.
- Restart `npm run dev` after changing `VITE_API_BASE_URL`.
- For separate frontend hosting, ensure CORS includes the exact frontend origin.

### Port 5173 or 8000 is in use

Start the backend on a different port:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

Update the Vite proxy target in `frontend/vite.config.ts`, or set the frontend API base accordingly.

### npm installation or build fails

- Confirm Node.js 20 or newer.
- Delete `frontend/node_modules` only if a clean dependency reinstall is needed.
- Run:

```powershell
cd C:\Users\Aaradhaya\Desktop\mini\Mini_Project\frontend
npm install
npm run build
```

### Registration or login fails

- For local auth, confirm `LOCAL_JWT_SECRET` is set and the backend can write to `backend/data`.
- For Firebase, confirm all `VITE_FIREBASE_*` values and `FIREBASE_PROJECT_ID` match the same project.
- Check browser console and FastAPI logs for the exact API error.

### OTP email is not received

- Check spam and junk folders.
- Confirm sender credentials.
- For Gmail SMTP, verify that an App Password is used.
- Render Free cannot reliably use SMTP; configure Brevo or Resend.
- Wait for the resend cooldown to finish.

### Notifications are blocked or missing

- Allow notifications in the browser.
- Allow notifications in Windows notification settings.
- Open the app over HTTPS or localhost.
- Reinstall or re-open the PWA after changing permissions.
- Confirm `VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY` match.
- Inspect browser Application > Service Workers and Application > Storage.

### Microphone or voice input does not work

- Allow microphone permission in the browser.
- Use Chrome or Edge for the broadest speech-recorder support.
- Use HTTPS or localhost.
- Configure `GROQ_API_KEY` or install the local `faster-whisper` dependency.
- `DISABLE_LOCAL_WHISPER=true` disables local transcription.

### Ollama or Gemini chat is unavailable

- Ollama: confirm `ollama serve` or the Ollama desktop app is running.
- Pull the configured model with `ollama pull phi4-mini:latest`.
- Gemini: confirm `GEMINI_API_KEY` is valid and the account has API access.
- The app can still use fallback chat behavior.

### Docker container exits or has no data

- Inspect logs:

```powershell
docker compose logs adaptivelife
```

- Confirm `.env` exists.
- Confirm Docker Desktop is running.
- Check the volume:

```powershell
docker volume ls
docker compose down
docker compose up -d --build
```

Do not remove the `adaptivelife_data` volume unless local database data should be deleted.
