# Clinic–Patient Check-in Service (Telegram + AI)

A small, focused service that helps clinics stay in touch with patients after discharge. It sends a daily check‑in prompt over Telegram and, when the patient opts in, runs a deeper AI‑guided Q&A focused on safety and recovery.

The system is intentionally simple: it pulls patient data from your backend, reaches out over Telegram, keeps a lightweight conversation state, and lets Gemini generate the next best question based on the patient’s profile.

## Highlights

- Daily check‑in message to patients with a Telegram username
- One deeper, AI‑guided check‑in conversation when the patient consents
- Patient‑aware prompts (meds, vitals, comorbidities, allergies)
- Safety‑first rules baked into the AI system instruction
- Minimal state machine for consent and Q&A

## How it fits together

- `main.py`: boots the Telethon client, fetches your org’s patients, and sends the daily “are you ready?” prompt.
- `telegram_bot/`:
  - `message_handler.py`: consent handling, session state, and the Q&A loop with Gemini.
  - `checkin_sender.py`: utility to send a message by Telegram username.
- `api_client/patient_api.py`: pulls org and patient records from your backend REST API.
- `models/`: typed dataclasses for `User`, `Doctor`, and richer `PatientData` (vitals, meds, risk level, etc.).
- `ai_client/gemini_client.py`: thin wrapper around `google‑genai` to generate the next question.
- `config.py`: connection details and tokens.

## What the flow looks like

1. Start and authorize the Telethon client.
2. Fetch your organization ID and list of patients from the backend.
3. For each patient with a Telegram username, send a friendly daily check‑in invite.
4. If they reply “Yes/Ready/Ok”, resolve their username, fetch their full patient record, and start the AI session.
5. The AI asks the most critical safety question first, then continues naturally based on answers.
6. The session ends when the patient says “stop/end/bye”, or if a critical symptom is reported (escalation message is sent).

## Safety logic (baked into prompts)

The system instruction tells the AI to escalate immediately if severe symptoms are reported (e.g., chest pain, difficulty breathing, high fever, excessive bleeding) and to share doctor and emergency contact details included in the patient record. This keeps the conversation compassionate and safety‑focused without manual branching in code.

## Setup

- Python 3.10+
- Dependencies:
  - `telethon`
  - `requests`
  - `google‑genai`

Install them:

```bash
pip install telethon requests google-genai
```

Configure `config.py` with your values:

- `API_ID`, `API_HASH`, `SESSION_NAME` for Telethon
- `BASE_URL`, `API_VERSION`, `API_TOKEN` for your backend
- `GEMINI_API_KEY` for Google Gemini

Important: do not commit real API tokens. Keep secrets in environment variables or a local config that is ignored by version control.

## Run it

```bash
python main.py
```

The app will authorize, pull patients, send the daily invite, and then listen for replies. When a patient opts in, the deeper check‑in kicks off.

## Directory overview

```
.
├─ ai_client/
│  └─ gemini_client.py
├─ api_client/
│  └─ patient_api.py
├─ models/
│  ├─ doctor.py
│  ├─ user.py
│  ├─ patient.py
│  └─ utils.py
├─ telegram_bot/
│  ├─ message_handler.py
│  └─ checkin_sender.py
├─ config.py
└─ main.py
```

## Troubleshooting

- Not authorized: make sure your `API_ID` and `API_HASH` are correct and you’ve logged in with Telethon.
- Peer flood errors: Telegram rate‑limiting; the sender will skip to avoid bans.
- Missing Telegram username: patients need a public username to link chat to backend records.
- Gemini not initialized: check `GEMINI_API_KEY` and network access.
- Backend 404 on username: confirm the username stored in your backend matches the patient’s Telegram handle.

## Notes

- This is a monitoring and communication tool, not a medical device. It helps surface risks quickly and direct patients to their doctor when needed.
- The design is deliberately small so a clinic can run it without heavy infrastructure. If you need scheduling, dashboards, or audit trails, layer those in your own environment around this core.
