# Deploying ResearchClaimAI

The backend (FastAPI) goes on **Render**, the frontend (React) on
**Vercel**. Both have free plans and sign in with GitHub. Total time is
about 20 minutes.

## Before you start

- The GitHub repo has the `improvements` branch.
- You have your Gemini API key.
- In the **Firebase console** (project `researchclaimai`):
  Authentication → Sign-in method → turn on **Email/Password**
  (Google is already on). Sign-in only works once this is on.

## 1. Backend on Render

1. Go to https://render.com and sign in with GitHub.
2. **New → Blueprint**, pick `research-claim-analysis-agents`.
   Render reads `render.yaml` and sets up `researchclaimai-api`
   (branch `improvements`, Singapore, free plan).
3. When asked, fill in:
   - `GEMINI_API_KEY`: your key
   - `SEMANTIC_SCHOLAR_API_KEY`: leave empty unless you have one
   - `CORS_ORIGINS`: leave empty for now (step 3 fills it in)
4. Click **Apply**. The first build takes a few minutes.
5. Open `https://<your-service>.onrender.com/api/health`. It should say
   `"status": "healthy"`. Copy this address (without `/api/health`).

## 2. Frontend on Vercel

1. Go to https://vercel.com and sign in with GitHub.
2. **Add New → Project**, import `research-claim-analysis-agents`.
3. Set **Root Directory** to `frontend`. Framework: Vite (auto).
4. Under **Environment Variables** add
   `VITE_API_URL` = the Render address from step 1.5.
5. Under **Git**, set the production branch to `improvements`
   (Settings → Git after the first deploy, then redeploy).
6. Click **Deploy**. Copy the address, e.g. `https://researchclaimai.vercel.app`.

## 3. Connect the two

1. Render → your service → **Environment** → set `CORS_ORIGINS` to the
   Vercel address (no trailing slash). Save; Render restarts it.
2. Firebase console → Authentication → **Settings → Authorized domains**
   → add the Vercel domain (e.g. `researchclaimai.vercel.app`).
3. Open the Vercel address, sign up, and search
   "MMLU accuracy of Mistral 7B".

## What to expect on the free plans

- **First request is slow.** Render's free service sleeps after 15 minutes
  without traffic and takes about a minute to wake. Open
  `/api/health` a minute before a demo.
- **Saved reports, history on the server and share links reset** when the
  service restarts or redeploys (the free disk is not kept). Each browser
  keeps its own recent history and uploads it again after a restart.
  Accounts are not affected: they live in Firebase.
- **One analysis at a time**, and each account can start 20 new analyses
  a day (`RCAI_DAILY_LIMIT`). Saved reports do not count.
- Your Gemini key's own limits still apply.

## Keeping the key safe

- The key is only in Render's environment, never in the code.
- Only signed-in users can run analyses, so strangers cannot spend it.
- Rotate the key in Google AI Studio if it was ever shared in a chat,
  a screenshot or a commit, then update it in Render.
