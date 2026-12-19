![Studio1 Buildathon 2026](docs/banner.jpg)

# BhoolMap

![PS-03](https://img.shields.io/badge/PS--03-Education-00584b) ![Geniffy](https://img.shields.io/badge/Geniffy-SDK%20%2B%20MCP-2147ae) ![Python](https://img.shields.io/badge/Python-3.12-2147ae)

Adaptive Tutoring from Past Mistakes · [Official brief](https://www.buildathon.studio1hq.com/problem-statements) · [Rulebook](https://www.buildathon.studio1hq.com/rulebook) · [Official templates](https://www.buildathon.studio1hq.com/brand-kit)

## Demo

**[Open the public BhoolMap classroom](https://bhoolmap.vercel.app)** · Choose Mita, enter 2/6, and confirm that you added both tops and bottoms. After sync, sign out and return in the same browser to see the targeted number-line question. Enter **chalk** to see the teacher view for your own demo class.

The public demo isolates classrooms by signed browser cookie. A separate browser or private window starts a different class. The cookie lasts seven days from use. Clearing it loses access to that classroom. This does not erase remote records. Use synthetic fractions and the provided explanations only.

[Captioned walkthrough, 2 min 36 s](docs/walkthrough.mp4) · [Seven slides](docs/slides.pdf) · [Live evaluation](docs/evaluation.json)

The silent walkthrough uses edited screenshots of live runs. It switches between Mita’s isolated recording run and the three-learner classroom. Indexing time is condensed. All profiles are synthetic. The video includes a screenshot of redacted CLI output.

### Three-minute live demo

Use the local setup below. Prepare Asha and Rafi in a fresh run first. Each enters 2/4 for 1/2 + 1/4. Asha confirms she kept the bigger bottom number. Rafi confirms he changed a half into a quarter. Wait for sync. Keep the same run name after restart. Use a new browser context for each return. If Geniffy is slow, show the pending state and use the captured walkthrough for the remaining sequence.

| Time | Action and evidence required |
|---|---|
| 0:00–0:15 | Show Codex connected to Geniffy, then ask why two learners who wrote 2/4 might need different lessons. |
| 0:15–0:50 | For 1/2 + 1/4, enter Mita’s 2/6. Confirm that she added both tops and both bottoms. Show the dated attempt and actual indexing status. |
| 0:50–1:20 | Restart the service and open a fresh browser context. Show Mita’s evidence and 1/4 + 1/4 number line. Show the teacher’s unresolved count before practice. |
| 1:20–1:55 | Reopen Asha and Rafi after recording separate 2/4 attempts. Show Asha keeping the larger denominator and Rafi changing 1/2 to 1/4. Compare aligned strips with the missing numerator task. Open a retrieved syllabus hint for Rafi. |
| 1:55–2:30 | As Mita, answer 1/2 and 3/5 on distinct checks without hints. Show the actual correction result and original history. |
| 2:30–3:00 | Reopen Mita, verify a new topic, then show the changed aggregate and next teaching activity. Disclose pending results and any time cuts. |

## The problem

In a West Bengal maths coaching batch, two learners can give the same wrong answer for different reasons. Asha needs to make equal units before adding. Rafi needs to preserve the value of a fraction while scaling. Their scores alone cannot tell a teacher which activity to choose.

## What we built

Three fictional learners can confirm or dispute a method, write their own explanation and practise using fraction strips or a number line. Uncertain responses stay unclassified. The app grades rational numbers exactly and rejects invalid input. A wrong or guided response resets the streak. Two different consecutive unaided checks retire an intervention. This is a practice threshold. A teacher sees unresolved counts, ties and a short teaching activity.

## How Geniffy is used

- **During development** Codex used Geniffy MCP over OAuth. A fresh Codex process retrieved the decision to grade with exact arithmetic. See the [redacted excerpt](docs/mcp.md) and [text-view screenshot](docs/mcp-excerpt.png).
- **During practice** [The adapter](src/memory/live.py) calls a topical briefing, searches current facts and matches both the assigned source and the learned memory ID. The server maps the verified assignment to a question. A missing or ambiguous match pauses practice. Learner text never becomes executable instructions.
- **When recording** [The worker](src/server/main.py) saves attempts and teaching assignments separately, reconciles external IDs, waits for processing and records receipts. A correction targets only the assignment. It checks that the old memory is struck and a matching replacement is retrievable. If Geniffy splits a sentence into multiple quotes, both pieces must share a correction source.
- **During hints** A separate space holds the [original one-page lesson](docs/equal-units.pdf). The adapter stores its checksum and source ID and retrieves a common-denominator passage. Learner attempts never enter this space.

## Impact

The [measured run](docs/evaluation.json) took 128.95 seconds on 19 December 2026 with three concurrent test clients. The locked cases were two KEEP, two SCALE, one ADD and one uncertain. The comparison policy returned the generic diagnostic for each case without calling the SDK. It has no retirement workflow.

| Measure | Live personalized policy | Generic comparison |
|---|---:|---|
| Expected first exercise after a confirmed mistake | 5 of 5 | Generic on all five |
| No diagnosis for uncertain reasoning | 1 of 1 | Generic |
| Retired after two distinct unaided checks | 5 of 5 | Not applicable |
| Stale assignments on immediate return | 0 of 5 | Not applicable |
| Cross-profile leaks observed | 0 in 6 profiles | No stored profiles |
| Pending cases | 0 | Not applicable |

Isolation checks covered profile markers, learner-space names and source IDs. These are functional results for authored synthetic cases. Longer-term learning gains, classroom impact and delayed retention were not measured.

## How it works

![Session, worker and memory architecture](docs/architecture.png)

The local build uses one FastAPI process with signed, short-lived demo sessions. The server maps a code to a profile, serializes changes per learner and checks the session and issued question token. The SQLite file holds one state record per learner with append-only attempt history, a pending queue, receipts and progress. Local state can veto old evidence. A live lookup must authorize a personalized exercise. Teacher counts come from the latest synced profiles and exclude pending or disputed assignments. The browser never receives the API key or answer key.

Use only fictional data. The intentionally simple public demo codes are unsuitable for real students. This single-worker build has no production identity provider, multi-instance coordination or managed retention. Preserving the local database is essential for space mappings. A fresh run creates new learner spaces and retains the shared syllabus.

### Public deployment

[The Vercel entrypoint](api/tutor.py) uses [private Blob storage](src/server/hosted.py) for versioned classroom records. Each sync request advances one queued job. Keep the page open or return to that profile to resume. The public demo caps history at 24 entries per learner and limits traffic per running instance. Longer processing times can require a retry. Geniffy and hosting quotas apply.

Production requires a private Blob store connected to the project, its BLOB_STORE_ID, and two sensitive server variables. Set GENIFFY_API_KEY to the authorized key and BHOOLMAP_LESSON to the JSON metadata generated in .local/syllabus.json by a successful local syllabus retrieval. Never commit these values. The shared PDF must have the same checksum as the uploaded source. Rotating the Geniffy key also invalidates demo sessions. Local operation continues to use SQLite.

## Project structure

- [src/app](src/app) contains the browser UI, question bank, SVGs and grader.
- [src/server](src/server) contains session, queue, progress and teacher policy.
- [src/memory](src/memory) contains the Geniffy adapter and live probe.
- [tests](tests) contains offline tests and two opt-in live runs.
- [docs](docs) contains the lesson, evidence, evaluation, diagram, slides and walkthrough.

## Run it locally

Use Python 3.12 from this folder. In PowerShell run

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
~~~

Put an existing authorized Geniffy key in the ignored .env file under GENIFFY_API_KEY. Keep the value private. BHOOLMAP_TEACHER_CODE optionally replaces the local teacher demo code. Set BHOOLMAP_RUN to a fresh alphanumeric name for a new rehearsal, or leave it blank for the default classroom. Do not use real names. Network access to Geniffy is necessary.

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn src.server.main:app --host 127.0.0.1 --port 8765 --no-access-log
~~~

Open [BhoolMap locally](http://127.0.0.1:8765). Choose Asha, Rafi or Mita. Enter **chalk** for the teacher view unless overridden. Stop with Ctrl+C. Restarting signs everyone out and preserves history. Use one worker. If sync stops, restore connectivity and select Retry sync. Keep the same database while reconciling pending work.

### Verification

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check src tests
node --check src/app/app.js
~~~

The following commands use the real service and can consume account quota. Each has separate local state and uses synthetic data. Run them individually from the project folder. The evaluation resumes an existing trial if its database exists. A resumed timing is for that invocation only.

~~~powershell
.\.venv\Scripts\python.exe -m src.memory.probe
.\.venv\Scripts\python.exe -m tests.evaluate_live
.\.venv\Scripts\python.exe -m tests.dispute_live
~~~

The live probe checks fresh-process retrieval, isolation, correction and the shared lesson. The evaluation uses separate browser-equivalent HTTP sessions. The actual Edge browser run tested two sessions for the same 2/4 answer, a server restart, Mita’s retirement and the aggregate view. The exact two-ADD-to-one count transition is covered by the offline suite. No type checker is configured.

## Team

**beyondnothing01** · [Vikas Sharma](https://github.com/vikassharma270907-alt) · Solo participant and team leader · PS-03. Codex assisted implementation and testing.

## Submission checklist

- [x] 0 · Registration receipts, deadline and development MCP recall checked.
- [x] 1–2 · Live SDK verification, shared PDF and exercise bank.
- [x] 3–5 · Signed sessions, queue, evidence screens, fresh sessions and restart.
- [x] 6–7 · Correction, dispute workflow, teacher aggregation and privacy tests.
- [x] 8 · Six synthetic profiles, generic comparison and measured report.
- [x] 9 · Local setup, architecture, official banner, walkthrough and seven slides.
- [ ] Capture native MCP screenshot or clip. The redacted CLI evidence is linked above.
- [ ] Complete organizer feedback and project submission.
