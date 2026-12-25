# MedVoice V2 — Role-aware hospital voice agent

A local, synthetic-data LangGraph prototype for an AI Engineer interview. It upgrades the first MedVoice demo from classifier-driven routing to a genuine, bounded native function-calling loop. No Docker, LangSmith, Ollama, local model download, GPU, or paid cloud deployment is required. Groq inference uses your free-tier key, subject to account quotas and model availability.

**Demo only. Never enter real patient information or real medical audio.** The cloud LLM sees fictional user requests and authorized fictional tool results; the hosted speech model receives demonstration audio. This project is not a medical device, production hospital system, diagnosis assistant, or compliance-certified application.

## Run on Windows

1. Install Python 3.12, extract this folder and open it in VS Code.
2. Create a Groq free-tier API key (https://console.groq.com/keys), or use your existing key.
3. Configure the private environment file:

```powershell
Copy-Item .env.example .env
notepad .env
```

Set `GROQ_API_KEY=your_real_key` without changing the default model IDs. Do not share your key, put it in GitHub or display .env during recording. A local JWT signing secret is generated automatically under `data/jwt.key`; the entire data directory is ignored by Git.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 in Chrome or Edge. If your old MedVoice server occupies port 8000, stop it using Ctrl+C or run this version on port 8001. If an existing virtual environment is activated, simply use `python -m pip install -r requirements.txt` then the uvicorn command.

On macOS/Linux, use `cp .env.example .env`, `python3 -m venv .venv`, and `.venv/bin/python` in place of the Windows executable. Do not expose this local demo to the internet.

## Demo accounts

All four **fictional, publicly documented demo accounts** have the password `MedVoiceDemo!26`. Click the account buttons in the login screen to fill demo credentials. These credentials are deliberately unsuitable for real deployment. Passwords are stored as individual Argon2 hashes, not plaintext in the database.

| Username | Role | Authorized scope |
|---|---|---|
| dr.sen | Doctor | Asha Rao, Rohan Mehta, Arjun Shah |
| dr.priya | Doctor | Maya Iyer, Demo Restricted, Neha Kumar |
| reception | Receptionist | Synthetic demographics, availability, appointments, registration |
| auditor | Auditor | Audit metadata only |

Every request authenticates a signed 30-minute JWT and checks the active server session. The token is held in frontend memory, not persistent browser storage. Logout revokes the session. The database rechecks user/role and patient assignment independently of the model. Five failed logins trigger a cooldown; graph requests are also locally rate limited.

## Five-minute recording

Use ONLY fake patient data. Start a fresh demo and make sure the trace says **groq**, not **rules-fallback**, for the native LLM path.

| Time | Demonstrate |
|---|---|
| 0:00–0:40 | Explain the doctor voice-agent problem and architecture; sign in as dr.sen. |
| 0:40–1:30 | Use the microphone: “Find Asha Rao and show her latest HbA1c lab result.” Review the transcript, confirm the two patient identifiers in the LangGraph interrupt dialog, resume, and show R-104. |
| 1:30–2:10 | Ask “What was her previous result?” Show checkpointed patient-specific context and R-108. |
| 2:10–3:00 | Ask “Show allergies and medications.” Explain how the LLM receives a tool result, requests another tool, then ends. Show repeated LLM decision and authorized tool nodes. |
| 3:00–3:30 | Ask “Show labs for P-1003.” Show the denied identity mismatch. Log in as Dr. Priya to show a different roster. |
| 3:30–4:10 | Sign in as reception, select Asha, ask “Show doctor availability”, then “Book slot S-002.” Review explicit confirmation. Seed slots are for 28 Dec 2026; use the returned slot ID if S-002 is taken. Show that a clinical query is denied. |
| 4:10–4:40 | Sign in as auditor and review allowed/denied metadata events. No chart access. |
| 4:40–5:00 | Explain the actual graph code, source evidence, tests and limitations. |

The browser uses local English system speech voices when available. Enable “Read replies aloud.” If no such voice is installed, the app still displays text. Voice uses Groq API, not an installed Whisper model. Free quota may be exhausted because each tool loop uses multiple provider calls; wait for reset or disable Groq and use read-only deterministic fallback. Administrative writes require the live tool-calling path.

## Architecture and the genuine agent loop

```mermaid
flowchart TD
  A[Doctor or receptionist - JWT login] --> B[Voice or text]
  B --> C[FastAPI / verified user session]
  C --> G[Guardrails and scope authorization]
  G --> L[LLM native tool decision]
  L -->|Calls registered tool| T[Tool executor - independent RBAC and assignment checks]
  T -->|Patient search or administrative write| H[LangGraph interrupt - explicit human confirmation]
  H -->|Command resume| T
  T --> D[(Synthetic SQLite records)]
  T -->|Tool result message| L
  L -->|No more tool calls| R[Grounded record renderer]
  G -->|Denied| R
  R --> U[Dashboard / citations / voice output]
  R --> AU[(Persistent metadata audit)]
  L -. same server-owned thread .-> K[(SQLite LangGraph checkpoints)]
  X[Auditor login] --> AU
```

The real graph is guardrails → authorize → llm_agent → tool_executor → llm_agent, repeated until the model returns no more tool calls or the five-tool decision budget is reached. Native Groq function schemas are generated from the registry and role-filtered. The model receives structured tool results and can choose to call another tool. Every tool validates the arguments, role and server-confirmed patient scope; no unrestricted SQL is exposed. Final clinical/administrative facts are rendered only from authorized tool outputs, not from the model's free-form final text.

This is a single **agent loop with multiple tools**, not a multi-agent system. The SQLite saver persists graph state. A server-generated thread belongs to a specific active login; selecting another patient or clearing the conversation rotates the thread. Current memory intentionally focuses on chart identity and previous lab-test context, not unlimited conversation recall. Old synthetic checkpoints remain on disk until the demo data directory is removed. Patient search and administrative writes use native LangGraph interrupt/Command resume; approval uses only the current authenticated session's pending thread.

## Code map

- `app/agent.py`: LangGraph graph, real function calling, conditional edges, interrupt/resume, authorized tool registry, grounding.
- `app/cloud.py`: Groq HTTP native tool requests and Whisper STT. The completion response's reasoning fields are not stored or displayed.
- `app/auth.py`: signed JWT issuance, verification, expiry and session validation.
- `app/db.py`: Argon2 seed logins, assignments, read-only scoped queries, persistent metadata audit, transactional appointment writes and idempotency.
- `app/seed.py`: fabricated clinical records; additional historical labs and synthetic slots are in db.py.
- `app/main.py`: API, session authorization, checkpoints, resume, audit and dashboard serving.
- `app/static/`: login, physician/reception workflows, confirmation modal, citations, native tool trace, audit view, STT/TTS controls.
- `tests/`: integration/security/protocol tests.
- `evaluate.py`: small synthetic evaluation set.
- `.github/workflows/ci.yml`: GitHub Actions tests with no real provider secret.

## Verify and evaluate

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe evaluate.py
```

Default evaluation uses a scripted model response and checks exact tool choices, source IDs and expected status. This validates execution plumbing; it is **not LLM model accuracy or production latency**. Four cases: latest HbA1c, follow-up previous HbA1c, multiple tools (allergies and medications), and blocked patient mismatch.

With your key configured and sufficient free quota:

```powershell
.\.venv\Scripts\python.exe evaluate.py --live --output evaluation-live.json
```

This uses an isolated temporary synthetic database and actually calls Groq. The report compares expected versus selected tools, evidence IDs, target status, task completion and observed text latency. Do not claim measured live results until this completes. A fallback result does not pass a live model task. Voice transcription accuracy requires separate audio evaluation; this benchmark does not measure it.

## Functional and security boundaries

- Clinical records read-only; no diagnosis, treatment, prescriptions, or changing clinical data.
- Receptionist accesses synthetic registration and appointment information; medical records are denied even if the model requests a clinical tool.
- Authorized write actions are confirmed and transacted; unique booked-slot constraint and per-call idempotency key block duplicate/conflicting writes.
- Audit metadata is persistent and role scoped; no normal API modifies it. It is not externally immutable or tamper-evident.
- Demo login credentials are public, session time is 30 min, signing secret stays local. No real hospital SSO, MFA, recoverable credential lifecycle, production secret manager or institutional identity verification.
- Rule-based prompt screening is bounded but not comprehensive; backend tool guards remain the authorization boundary.
- Single-process localhost server serializes graph operations; no load benchmark, multicore deployment, automatic provider retry or production SLA. Client-side scripts hold JWT in memory; real deployment would require hardened browser security and TLS.
- Only synthetic data is allowed. Cloud tool results and requests may contain fictional chart values. Production healthcare integration, privacy assessment, compliance and medical validation are out of scope.
- The free-tier cloud quota can change. No paid plan or billing configuration is needed for the intended local demo, as long as your provider account is eligible and you stay within quota.

After signing out, data and audit remain in `data/`. Stop the server and remove that generated folder if you want to reset the synthetic demo and its checkpoint history.

Official model/tool docs: https://console.groq.com/docs/tool-use/local-tool-calling  
LangGraph persistence: https://docs.langchain.com/oss/python/langgraph/persistence  
Groq quota: https://console.groq.com/docs/rate-limits
