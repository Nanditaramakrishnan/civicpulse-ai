# CivicPulse

<img src="docs/screenshots/official-view.png" alt="The official dashboard for a survey on limiting short-term rentals: participation over time, the Generate AI report button with 2 of 3 analyses left, and the AI report from Gemini, marked Current, with its summary and the decision signal Proceed with changes" width="820">

Residents comment on a government proposal. An LLM labels every comment and drafts an **advisory** decision report for
officials, and the project **measures how far that report can be trusted** against hand-written labels.

**Live demo:** [civicpulse-ai-black.vercel.app](https://civicpulse-ai-black.vercel.app). Try both sides, with no sign-up
(see [How to try it](#how-to-try-it)). The free API server sleeps when idle, so the first request can take up to a minute.

---

## How to try it

**1. Answer a survey as a citizen.** On the [live site](https://civicpulse-ai-black.vercel.app), choose **Enter as a
citizen**. You get a temporary account (no email or password) and answer the open survey. You can edit your answer
while the survey is open. (You can also go straight in with **Enter as an official**.)

<img src="docs/screenshots/demo-citizen.png" alt="The citizen portal: the open survey with an answer being typed, a 500-character counter and the rules for demo answers" width="720">

**2. Switch to the official view to see your response arrive.** Choose **See it as an official →** (or the switch
button in the coloured band at the top: teal for the citizen portal, indigo for the official dashboard). Your answer is
counted straight away and pinned as "Your response". The AI report is marked Outdated until a new one covers it; after
that, your response carries the AI's sentiment and topic labels.

<img src="docs/screenshots/demo-your-response.png" alt="The official's response list, with the visitor's answer pinned at the top as Your response and labeled Negative, Cost and budget, Housing, Local economy" width="720">

**3. As the official, generate the AI report and record a decision.** Choose **Generate AI report** (all visitors share
3 AI analyses a day; when they're used up, the latest report stays visible). The report shows its summary, a decision
signal with its reason, key themes, concerns, recommendations and limitations. Then record the decision: approve,
approve with changes or reject, with a reason. The AI's signal is only advisory.

<img src="docs/screenshots/demo-report.png" alt="The AI report from Gemini, marked Current and covering 35 responses: the summary, the decision signal Proceed with changes with high confidence and its reason, and five key themes" width="720">

<img src="docs/screenshots/demo-decision.png" alt="The decision panel: the official's decision, Approved with changes, with its reason and a note that it was based on an up-to-date AI report, and the form to record a new one" width="720">

Visitor answers, reports and decisions are removed at the start of each UTC day, so every visitor starts from the same
sample data.

## What it does

- **Officials** create surveys (draft → open → closed) and read every response, without seeing who wrote it.
- **Citizens** submit, edit or withdraw one response per survey. Demo visitors get a temporary citizen account with
  one click.
- **Decisions:** officials record the final decision (approve, approve with changes or reject, with a reason), along
  with which AI report they were looking at and whether it was still up to date.
- **Analysis:** one click sends a survey's responses to an LLM, which must return JSON that matches a strict schema: a
  sentiment and 1–3 topics for every response, plus themes, concerns, recommendations, a summary and an advisory
  `decision_signal`.
- **Analytics:**
  - **Participation numbers** come straight from PostgreSQL.
  - **Sentiment and topic numbers** are counted in code from the per-response labels, never copied from the model's own summary.
  - **A drill-down** goes from any number to the responses behind it.
  - **A freshness flag** says when responses changed after the report.
- **Evaluation:** 60 hand-labeled responses across 4 surveys, one of them held out from prompt design. Each prompt
  version runs 3 times per survey and is scored on accuracy, Cohen's κ, topic F1 and run-to-run consistency.

## Architecture

```
 Browser ──── React + Vite + TypeScript (Vercel)
    │   JSON over HTTPS, JWT bearer token
    ▼
 FastAPI (Render) ──── SQLAlchemy 2 + Alembic ────▶ PostgreSQL (Neon)
    │
    └── LLM layer ──▶ Gemini · Anthropic Claude · Ollama · offline fake
         provider-agnostic interface, JSON-schema-constrained output
```

**How an analysis runs**

1. **Fingerprint the input.** The survey and its responses are put into a prompt, with responses marked as untrusted data
   (instructions inside them are ignored). Then a fingerprint (SHA-256) is taken of the system prompt, user prompt and
   schema.
2. **Reuse when nothing changed.** If an identical analysis already exists, it's returned without calling the AI again.
   Otherwise a daily limit protects the free-tier quota.
3. **Call the model and validate.** The model's output is validated with Pydantic, and a second check makes sure every
   response is labeled exactly once. Invalid output gets one retry. Busy-server errors (429/503) back off and retry, and
   timeouts are recorded as transient.
4. **Store every attempt,** successful or not, with its provider, model, prompt version and fingerprint, so results stay
   reproducible and comparable.

**Other design points**

- **Roles:** public signup can only create citizens. Government accounts come from an admin script. The public demo
  official can only analyse and decide on its own surveys; every other change is refused in the one dependency every
  logged-in endpoint uses.
- **Public demo safeguards:** visitor answers are capped at 500 characters with no links or offensive words; visits are
  limited per network and per day; one analysis per survey runs at a time within the daily AI limit; and the first
  request of each UTC day resets the demo to its sample data.
- **Typed frontend:** frontend types are generated from the API's OpenAPI schema, and a test fails if they're out of date.

Every design choice, with what was rejected and why, is in [docs/DECISIONS.md](docs/DECISIONS.md).

## Evaluation results

Scored against hand labels written before any analysis ran ([labeling guide](docs/LABELING_GUIDE.md)). Model:
`gemini-3.8-flash` (free tier). Each survey analysed 3 times per prompt version.

**Development surveys:** 3 surveys, 45 responses, seen while revising the prompt.

| Prompt | Runs | Valid JSON | Sentiment accuracy | Cohen's κ | Topic F1 | Exact topics | Same sentiment every run | Same topics every run |
|---|---|---|---|---|---|---|---|---|
| v1 | 9 / 9 | 100% | 81% | 0.74 | 0.65 | 35% | 98% | 71% |
| v2 | 8 / 9 ¹ | 100% | 83% | 0.76 | 0.70 | 47% | 98% | 76% |

¹ One v2 run of one survey failed twice because the provider was busy, so these v2 numbers cover 120 response labels
instead of 135. Busy-server failures aren't counted against the model.

**Held-out survey:** 1 survey, 15 responses, never used to revise the prompt.

| Prompt | Runs | Valid JSON | Sentiment accuracy | Cohen's κ | Topic F1 | Exact topics | Same sentiment every run | Same topics every run |
|---|---|---|---|---|---|---|---|---|
| v1 | 3 / 3 | 100% | 80% | 0.73 | 0.55 | 33% | 100% | 80% |
| v2 | 3 / 3 | 100% | 80% | 0.73 | 0.55 | 33% | 100% | 80% |

**What v1 gets wrong**

- **Mixed vs negative:** responses labeled _mixed_ were most often read as _negative_ (11 of 27 response-runs).
- **Topic over-tagging:** the model added topics a response only implied. For example, _quality of life_ was used 31
  times against 9 human labels, and _transport_ 34 times against 12.

**What prompt v2 changed.** v2 adds general rules for these two cases, with no tuning on specific test responses.

- **On the development surveys, it helped:** exact topic sets rose from 35% to 47%, and mixed responses read as
  negative fell from 11 of 27 to 6 of 25. Some of those moved to _neutral_ instead (6 vs 3), so part of the error
  moved rather than disappeared.
- **On the held-out survey, it changed nothing.** The sentiment labels were identical to v1's, and the topic scores
  didn't move. Over-tagging remains: _accessibility and equity_ was used 10 times against 0 human labels.

The gains appear only where the prompt was revised, which looks like fitting to those surveys rather than a general
improvement. **Officials' analyses therefore stay on v1.**

**Caveats:** 60 responses and one labeler, so differences of a few points are within noise. Median time per analysis:
about 1–2 minutes. Full reports are in [backend/evaluation/results/](backend/evaluation/results/), and the scoring code is in
[backend/evaluation/](backend/evaluation/).

See the results interactively on the [Evaluation page](https://civicpulse-ai-black.vercel.app/evaluation).

## Known limitations

- **Small, single-labeler test set.** On the held-out survey the AI matched human sentiment labels 80% of the time, and
  its topic F1 was 0.55. That survey has only 15 responses, all 60 test responses were labeled by one person, and
  differences of a few points are within noise.
- **Common errors.** Responses with _mixed_ feelings are often read as _negative_ or _neutral_, and the model adds topics a response
  only implies. The cited responses under each theme and concern let an official check before relying on it.
- **Prompt v2 didn't help on unseen data.** It improved the development surveys but not the held-out one, so
  production stays on v1.
- **Free hosting.** The API sleeps after 15 idle minutes, so the first visit can take up to a minute.
- **3 AI analyses a day** are shared by every visitor; after that, the latest report stays visible until midnight UTC.

## Run it locally

**Requirements:** Python 3.13, PostgreSQL 14+, Node.js 24.

### 1. Database

```bash
createuser -P civicpulse                       # choose a password
createdb -O civicpulse civicpulse
createdb -O civicpulse civicpulse_test         # used by the test suite
```

### 2. Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                           # set DB_PASSWORD and JWT_SECRET_KEY
alembic upgrade head
python -m scripts.create_government_user --name "Your Name" --email you@example.com
uvicorn main:app --reload                      # API docs at http://localhost:8000/docs
```

**AI provider:**

- **Default:** `LLM_PROVIDER=fake` works offline. Its keyword-based placeholder reports are fine for development, and
  production refuses to start with it.
- **Real analysis:** set `LLM_PROVIDER=gemini`, `LLM_MODEL` and `GEMINI_API_KEY` (a free key from Google AI Studio).
  `anthropic` and `ollama` are also supported.

**Sample data (optional):** this creates the read-only demo account and three sample surveys, and makes one AI call per
survey:

```bash
python -m scripts.seed_demo --email demo@example.com
```

### 3. Frontend

```bash
cd frontend
npm install
cp .env.example .env.local                     # VITE_API_URL=http://localhost:8000
npm run dev                                    # http://localhost:5173
```

### 4. Tests

```bash
cd backend && pytest                           # resets and uses civicpulse_test
cd frontend && npm test && npm run build
```

### 5. Evaluation

```bash
cd backend
python -m evaluation.run_eval seed                          # load the labeled test set
python -m evaluation.run_eval run --prompt v1 --runs 3      # add --split heldout|dev, --top-up to resume
python -m evaluation.run_eval report                        # write backend/evaluation/results/
python -m scripts.export_evaluation                         # refresh the website's copy
```

## Deployment

| Part | Host | Notes |
|---|---|---|
| Frontend | Vercel (Hobby) | Root directory `frontend/`; `vercel.json` sends every route to the app. |
| API | Render (free web service) | Configured by [render.yaml](render.yaml). Migrations run on start. Sleeps after 15 idle minutes; the first request takes up to a minute. |
| Database | Neon (free) | `DB_SSLMODE=require`. Pauses when idle and wakes in under a second. |

Production runs with `APP_ENV=production`, which refuses the fake AI provider, and `ANALYSIS_DAILY_LIMIT=3`.

## Project layout

```
backend/
  main.py, config.py, deps.py      app, settings, auth and role dependencies
  routers/ services/ schemas/      HTTP layer, business logic, API models
  models/ migrations/              SQLAlchemy models, Alembic migrations
  llm/                             prompts, providers, validation, retries
  evaluation/                      test set, metrics, runner, results
  scripts/                         admin user, demo seed, schema and results export
  tests/                           pytest suite
frontend/src/
  api/                             typed client (generated from OpenAPI)
  pages/ components/               Home, citizen answer page, Overview, survey detail, Evaluation
docs/                              DECISIONS.md, LABELING_GUIDE.md, screenshots/
```

## About

Built by **Nandita Ramakrishnan**, MS in Computer Science at Arizona State University.
[LinkedIn](https://www.linkedin.com/in/nandita-r) · open to data analyst roles.

Built with Claude Code as an AI coding assistant; every design decision and its reason is in
[docs/DECISIONS.md](docs/DECISIONS.md).

Released under the [MIT License](LICENSE).
