# Verity web demo

React + TypeScript + Tailwind front end for the Verity backend (https://github.com/HenryTech12/Verity).
It calls `POST /v1/ask` for typed questions and `POST /v1/ask/audio` for voice, and shows the
card's text, its official INEC source, and the audio clip when there is one.

It opens straight into the app, with no sign-in. Four screens:

- **Ask**: type or speak a question; every answer suggests what to ask next.
- **Voting guide**: five steps from registration to results, with a checklist.
- **Check a message**: paste a forwarded message (sent with `forwarded: true`).
- **Sources**: the official documents, what Verity won't do, and privacy.

## Run it

```bash
npm install
npm run dev        # http://localhost:5173
npm test           # fake backend, no network calls
npm run lint
```

In dev, requests to `/v1/*` are proxied to the backend, so no CORS setup is needed locally.
By default the proxy targets the hosted backend; to use a local one:

```bash
echo "VITE_DEV_PROXY_TARGET=http://localhost:8000" > .env.local
```

## Build and deploy

```bash
cp .env.example .env     # set VITE_API_BASE_URL to the backend
npm run build            # output in dist/
```

A built app on another origin needs the backend to allow it: the backend's `CORS_ORIGINS`
setting must include this app's URL.

## Deploy to Vercel

```bash
npx vercel --prod        # run from this folder and sign in
```

`vercel.json` forwards `/v1/*` and `/privacy` to the backend, so no CORS setup is needed.
Leave `VITE_API_BASE_URL` unset on Vercel. After the first deploy, test a typed question
and a voice question.

## Layout

| Path | What |
| --- | --- |
| `src/api/` | Backend client and reply types |
| `src/hooks/` | Conversation state and voice recording |
| `src/views/` | The four screens |
| `src/components/` | Navigation, question box, chat thread, answer card |
| `src/lib/` | Routing (`#/ask` etc.), checklist, theme, sharing |
| `src/data/content.ts` | Suggested questions, guide steps, source links |
| `src/test/` | Tests |

## Before the demo

- Backend runs with real cards and `INCLUDE_DRAFTS=false` (the test-mode banner then disappears).
- If not deploying with `vercel.json`, backend `CORS_ORIGINS` includes the web address.
- The team confirms the wording in the "Your privacy" section (Sources screen) against the backend's `/privacy` page.
- Try one voice question on a real phone (each one uses speech-service credits).

## Notes

- Reply types handled: `answer`, `rumour`, `cant_confirm`, `not_our_area`, `language_check`, `info`, `error`.
- The hosted backend sleeps when idle; the app pings `/v1/health` on load and shows a "waking up" message.
- Rules from the backend team: no candidate or party names, and never describe a rumour as
  "false", "fake" or "lie". All answer text comes from the backend, never written here.
- Cards marked as development test cards show a red warning. Don't demo those.
