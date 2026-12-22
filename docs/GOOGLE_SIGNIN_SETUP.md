# Google sign-in: how it works and how to switch it on

Google sign-in is built and tested with mocked Google responses, but **it only works once the Google OAuth client
allows the address the site is opened from**. It is free (no billing, no card).

## How it works (the part to explain in an interview)

1. The browser loads Google Identity Services and shows the "Continue with Google" button. This only happens when
   the server says it is configured (`GET /api/v1/auth/config` returns `google_enabled: true`).
2. The user picks a Google account. Google gives the browser a signed **ID token** (a JWT).
3. The browser sends the token to `POST /api/v1/auth/google`.
4. The server checks it with Google (`tokeninfo`): audience equals our client ID, issuer is Google, not expired, email
   verified. It then finds the user by Google id, or by email, or creates a new **citizen** account.
5. The server returns Paventra's own session token; from here it is the same as email and password login.

Only the **client ID** is needed. No client secret is used in this flow, and no redirect URL is called. An existing
account with the same email must confirm with its password before Google is linked (account-takeover protection).
Staff accounts are never created through Google.

## Current state

- A Google client ID is configured in `backend\.env` (git-ignored). Google answers
  *"The given origin is not allowed for the given client ID"* for `http://localhost:5173`, so **the origin is not
  registered on that client yet**, and sign-in cannot complete.
- On the laptop-hosted site (no Docker) Google is **off** until the tunnel address is registered, so visitors never
  see a button that cannot work. `scripts\host\Start-Tunnel.ps1` switches it off for every new address, and
  `scripts\host\Set-GoogleSignIn.ps1 -State on` switches it on once the address is listed (step D).
- The older Docker stacks also have Google **off** by default.

## Steps in Google Cloud Console (free, about 5 minutes)

Open https://console.cloud.google.com > your project > **Google Auth Platform** (older name: APIs & Services > OAuth
consent screen). No billing is needed anywhere.

**A. Branding** (all other fields stay empty, see "Why no domain" below)
| Field | Value |
|---|---|
| App name | Paventra |
| User support email | owner@example.com |
| Developer contact email | owner@example.com |
| App home page, privacy policy, terms links | leave empty |
| Authorized domains | leave empty |

**B. Audience**: User type **External**, publishing status **Testing** (do not publish). Under **Test users** add
`owner@example.com` (up to 100 addresses can be added; only they can sign in while in Testing).

**C. Clients**: open the existing Web client (the one whose ID is in `backend\.env`; do not create another).
Under **Authorized JavaScript origins** add, one per line, exactly:
- `http://localhost:5173`
- `http://localhost:8001`
- the public address that `Start-Tunnel.ps1` printed (it is also saved in `%USERPROFILE%\.paventra\tunnel.url`);
  it looks like `https://some-random-words.trycloudflare.com` and changes every time the tunnel starts

**Authorized redirect URIs: leave empty.** Paventra uses Google's pop-up/ID-token flow, which never redirects to
the site and never uses a client secret. Save; it can take a few minutes to apply.

**D. Turn it on** once A to C are saved (no Docker):
`powershell -ExecutionPolicy Bypass -File scripts\host\Set-GoogleSignIn.ps1 -State on -Python <path-to>\python.exe`
It changes only `GOOGLE_OAUTH_ENABLED` in `%USERPROFILE%\.paventra\hosted\hosted.env` and restarts the server; the
tunnel address stays the same. Confirm with `curl <address>/api/v1/auth/config` (`google_enabled` must be `true`)
and then sign in with a test user from step B.

With the older Docker stack the equivalent is
`powershell -ExecutionPolicy Bypass -File scripts\demo\Enable-GoogleSignIn.ps1 -Mode public`.

## Why no domain is needed (and what Testing mode means)

- **Authorized JavaScript origins** are exact addresses; Google does not ask you to prove you own the domain for
  them, so a quick-tunnel address can be listed. It must be re-added whenever the tunnel address changes.
- **Authorized domains** (in Branding) are only needed if you add a home page / privacy / terms link, and those
  require *verified ownership* of the domain. `trycloudflare.com` belongs to Cloudflare, so it must not be added;
  leave those fields empty. Testing mode does not require them.
- While the audience is **Testing**, only listed test users can sign in; everyone else sees Google's "access
  blocked" page. That is why the button is off on the public site until you decide to publish. Publishing (with
  only the basic email/profile scopes) is a decision for you, and Google may then show an "unverified app"
  notice until the app's domain is verified, which needs a domain you own.

## Environment variables

| Variable | Value | Where |
|---|---|---|
| `GOOGLE_OAUTH_ENABLED` | `true` | server environment |
| `GOOGLE_CLIENT_ID` | the client ID from step 6 | server environment |
| `GOOGLE_CLIENT_SECRET` | not needed for this flow, leave empty | |
| `GOOGLE_REDIRECT_URI` | not used, leave as is | |

- Development: put the first two in `backend\.env` and restart the backend.
- Docker: put them in the stack's secrets file (`%USERPROFILE%\.paventra\demo.env` for private,
  `public-demo.env` for public) and recreate the API container
  (`powershell -ExecutionPolicy Bypass -File scripts\demo\Start-Paventra.ps1 -Mode public`). Volumes are kept.

The client ID is public by design (it is sent to every browser). Never put a client **secret** or any other secret in
the repository.

## How to confirm it really works

Open the site from a registered origin, click *Continue with Google*, choose a test user. You should land on
`/my-reports`, signed in. Sign out, and sign in again: the same account is reused. Email and password login and guest
reporting are unaffected either way.

## Privacy contact

`PRIVACY_CONTACT` in the stack's secrets file is shown on the privacy page (already set for the public stack).

## Privacy note for the public demo

Google sign-in stores a real person's email and name in the demo database. The public demo is meant to hold
synthetic data only, so keep Google off there unless you accept that and say so on the privacy page.

## Troubleshooting: the Google pop-up opens completely blank

Symptom: after choosing an account, a white window stays open at `accounts.google.com/gsi/transform`.
Cause: the page was served with `Cross-Origin-Opener-Policy: same-origin`, which cuts every pop-up off from the page
that opened it (`window.opener` becomes `null`), so Google cannot hand the sign-in result back.
Fix (already applied, `backend/app/main.py::opener_policy`): when Google sign-in is on, the header is
`same-origin-allow-popups`, Google's documented value; with Google off it stays `same-origin`.
Check: `curl -sI <site>/login` should show `cross-origin-opener-policy: same-origin-allow-popups`.
Other causes of a failed sign-in: "origin is not allowed" in the browser console (add the address under Authorized
JavaScript origins), "access blocked" (the Google account is not listed as a test user), or the browser blocking
third-party sign-in prompts.
