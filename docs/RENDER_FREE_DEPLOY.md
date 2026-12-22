# Deploy Paventra on Render's free plan (permanent link, no card, no Docker)

You get one fixed address, `https://<name>.onrender.com`, that works from anywhere at any hour, including when your
laptop is off. This is the **demo edition**: it runs on synthetic sample data, with manual damage assessment instead of
the YOLO model (Render's free plan has 512 MB of memory; the full AI stack needs the paid plan, see `render.paid.yaml`).
On the laptop the full version, with the real model and Copilot, keeps working as before.

| On Render free | |
|---|---|
| Always reachable | Yes. It sleeps after 15 min without visitors; the next visit takes about a minute to wake it. |
| Fixed link | Yes. It never changes, so Google sign-in is set up once. |
| Data | Rebuilt from synthetic sample data at every start. Anything a visitor adds is lost when it sleeps or restarts. |
| Works | Reports, tracking, coordinator, repair-team and admin views, live notifications, fuzzy priority scores, hotspots, analytics, Google sign-in. |
| Off | The YOLO detector (assessment is manual) and the AI Copilot. |

## One-time steps (about 10 minutes, all in a browser)

### 1. Have the code on GitHub
Render builds from your GitHub repository (`DhavalXHub/paventra-road-intelligence`). To publish a newer version of the
project, build the clean copy with `powershell -ExecutionPolicy Bypass -File scripts\repo\Export-PublicRepo.ps1` (no private
data, no model files, personal e-mail addresses replaced) and push it on top of the existing history.

### 2. Create the service on Render
1. Sign up at render.com with your GitHub account (no card is needed for the free plan).
2. **New + > Blueprint**, pick the repository, and accept `render.yaml`. Render builds it itself with Python (no Docker,
   nothing to install on your laptop).
3. Render asks for the values marked "sync: false". Enter:
   * `SEED_COORDINATOR_PASSWORD`, `SEED_TEAM_PASSWORD`, `SEED_CITIZEN_PASSWORD`, `SEED_ADMIN_PASSWORD`: choose any
     (12+ characters). These are the demo logins you can give recruiters (coordinator@paventra.local,
     team.alpha@paventra.local, citizen.demo@paventra.local).
   * `PRIVACY_CONTACT`: an e-mail address you are happy to publish on the /privacy page.
   * `GOOGLE_CLIENT_ID`: leave empty for now.
4. Click **Apply**. The first build takes about 5 to 10 minutes (it installs the Python packages and builds the React app;
   `scripts/render-build.sh` downloads Node itself if the build image has none). When it says "Live", your address is shown at the top
   of the service page (`https://paventra-xxxx.onrender.com`). **That is the link for your CV.**

### 3. Turn on Google sign-in (once)
1. Google Cloud Console > APIs & Services > Credentials > your OAuth client > **Authorized JavaScript origins** > add
   exactly `https://paventra-xxxx.onrender.com` (no trailing slash) > Save.
2. In Render > the service > Environment: set `GOOGLE_CLIENT_ID` to the client ID and `GOOGLE_OAUTH_ENABLED` to `true`.
   Render redeploys by itself.

### 4. Check it
Open the link. The first visit may take about a minute. Then: the home page loads, you can track `PAV-DEMO0001`, you can
sign in as the coordinator and see five sample reports and the hotspot map, and `/privacy` shows your contact address.

## Good to know
* **Keep it awake for a meeting:** open the link a minute earlier. (A free uptime pinger such as UptimeRobot hitting
  `/api/health` every 10 minutes also works; Render allows 750 free hours a month, which is enough for one always-awake service.)
* **Updating:** push to `main` and Render redeploys. Re-run `Export-PublicRepo.ps1` first if the change is in this repository.
* **Persistent data or the full AI version:** use `render.paid.yaml` (2 GB or more, PostgreSQL, Supabase storage) or the laptop setup in
  `docs/FREE_DEPLOYMENT.md`.
* Never put real citizens' reports or photos on this free host: the disk is not persistent and the page tells visitors so.
