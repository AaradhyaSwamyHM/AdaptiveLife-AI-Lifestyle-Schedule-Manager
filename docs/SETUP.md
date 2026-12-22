# Setup & Deployment Guide

## 1. Environment Variables
Copy `.env.example` to `.env` in the project root (and `frontend/.env` if customizing Vite URLs). Never commit `.env` files.

## 2. Database Modes
### Local Baseline (Default)
- `DATABASE_MODE=sqlite` stores all records in `backend/data/app.db` with local PBKDF2 authentication and HS256 JWTs.
- Ideal for offline demos, local evaluation, and automated testing.

### Supabase PostgreSQL + Auth
1. Create a free Supabase project.
2. Run `supabase/migrations/001_initial_schema.sql` in the Supabase SQL Editor (creates all 12 tables, indexes, and Row Level Security policies).
3. Populate `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET`, and set `DATABASE_MODE=supabase`.

## 3. Optional Local Ollama Setup
Install [Ollama](https://ollama.com/) locally and pull a multilingual model such as `qwen2.5:3b`:
```powershell
ollama pull qwen2.5:3b
```
If Ollama is not running, the chatbot automatically uses its deterministic multilingual intent router so the app remains 100% functional.
