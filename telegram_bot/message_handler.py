# telegram_bot/message_handler.py
from ai_client.gemini_client import generate_ai_chat_response
from ai_client.gemini_client import generate_emergency_json
from api_client.patient_api import get_patient_by_username, get_patient_by_id, submit_checkin_session
from models.patient import PatientData
from google.genai import types
import io
import json
SESSION_STATE = {}



# States: None (Default/Idle), 'WAITING_CONSENT', 'IN_QNA'

async def handle_new_message(event, client):
    """Listens for new message  s and processes the user's response."""

    if event.is_private and event.message.message:
        text = event.message.message.strip()

        recipient = event.chat_id
        lookup_key = str(recipient)

        current_state = SESSION_STATE.get(lookup_key)

        print(f"\n[HANDLER] Received message from Chat ID {lookup_key}: '{text}'")

        normalized_text = text

        if current_state == 'WAITING_CONSENT':

            if "yes" in normalized_text or "ready" in normalized_text or "ok" in normalized_text:

                # --- STEP 1: Get the Telegram Entity and Username from the Chat ID ---
                try:
                    user_entity = await client.get_entity(event.sender_id)
                    telegram_username = getattr(user_entity, 'username', None)
                except Exception as e:
                    print(f"[HANDLER] Error resolving entity for ID {event.sender_id}: {e}")
                    await client.send_message(recipient,
                                              "Internal error: Could not verify your identity. Please contact support.")
                    return

                if not telegram_username:
                    # User said YES, but they don't have the required public username for API lookup.
                    await client.send_message(recipient,
                                              "🛑 **ERROR:** A public Telegram username is required to link your identity to your patient file and start the Q&A. Please set one in Telegram settings.")
                    return

                # --- STEP 2: Use the Username to Get Patient Data from Backend ---
                patient = get_patient_by_username(telegram_username)
                patientData = get_patient_by_id(patient.patient_id)
                print(f"[HANDLER] Consent received. Initiating AI session for Patient ID: {patient.patient_id}")
                await start_ai_session(client, patientData, recipient)

        elif current_state and current_state.get('status') == 'IN_QNA':
            print(f"[QNA] Continuing session for CHAT ID: {lookup_key}.")
            await process_ai_answer(client, recipient, text),
        elif current_state and current_state.get('status') == 'EMERGENCY':
            await process_emergency_message(event, client)
        elif has_emergency_signal(event, normalized_text):
            patient = None
            try:
                user_entity = await client.get_entity(event.sender_id)
                telegram_username = getattr(user_entity, 'username', None)
                if telegram_username:
                    patient = get_patient_by_username(telegram_username)
            except Exception:
                pass
            patientData = get_patient_by_id(patient.patient_id) if patient else None
            await start_emergency_session(event, client, patientData, recipient)
        elif "check-in" in normalized_text.lower() or "hello" in normalized_text.lower():
            SESSION_STATE[lookup_key] = {'status': 'WAITING_CONSENT'}
            await client.send_message(recipient,
                                      "Welcome to the daily health check-in. Are you ready to begin? (Reply Yes/No)")
        else:
            # Optional: Send a default message if the user is not in a flow
            if not current_state:
                await client.send_message(recipient,
                                          "I only handle daily health check-ins. Please reply 'Check-in' to start.")


async def start_ai_session(client, patient: PatientData, recipient):
    patient_data = patient
    meds = patient_data.CurrentMedications.medications if patient_data.CurrentMedications else []
    vitals = patient_data.BaselineVitals
    system_instruction = (
        "You are a highly analytical and clinically aware health check-in agent. "
        "Your task is to generate a set of personalized check-in questions for a patient based on their detailed medical record. "
        "The questions must prioritize the patient's most critical conditions and current treatment plan. "
        "The output must be a single, strictly valid JSON object."
    )
    user_data = {
        "patient_name": f"{patient_data.User.FirstName} {patient_data.User.LastName}",
        "condition_summary": patient_data.ConditionSummary,
        "comorbidities": patient_data.Comorbidities or [],
        "current_medications": [
            {"name": m.name, "dosage": m.dosage, "frequency": m.frequency}
            for m in meds
        ],
        "monitoring_frequency": patient_data.MonitoringFrequency,
        "baseline_vitals": {
            "blood_pressure": vitals.blood_pressure,
            "heart_rate": vitals.heart_rate,
        },
        "previous_checkins": [],
        "vital_readings": [],
    }
    instruction = (
        "Analyze the user_data. Since there are no previous checkins or vital readings, "
        "generate a comprehensive set of 5 to 8 questions that cover the following critical categories, in this order: "
        "1. Cardiac/Post-Op Monitoring. 2. Vitals & Chronic Disease Management. 3. Medication Adherence. 4. General Well-being. "
        "Format the output as a single JSON object with a top-level key check_in_questions. "
        "Each item must have category and question keys."
    )
    payload = {"user_data": user_data, "instruction": instruction}
    try:
        ai_response = generate_ai_chat_response(
            system_instruction=system_instruction,
            history=[],
            new_message=json.dumps(payload),
            patient_id=patient_data.ID,
        )
        text = ai_response.get("text")
        data = json.loads(text) if text else {}
        questions = data.get("check_in_questions", [])
    except Exception:
        questions = []
    if not isinstance(questions, list):
        questions = []
    SESSION_STATE[str(recipient)] = {
        "status": "IN_QNA",
        "patient_context": patient,
        "question_set": questions,
        "index": 0,
        "answers": [],
    }
    if questions:
        await client.send_message(recipient, questions[0].get("question", ""))
    else:
        await client.send_message(recipient, "Unable to generate questions. Please try again later.")


def has_emergency_signal(event, text):
    t = (text or "").lower()
    if any(k in t for k in ["help", "emergency", "urgent", "bleeding", "chest", "breath", "pain"]):
        return True
    if getattr(event.message, 'media', None):
        m = event.message.media
        if getattr(m, 'photo', None) is not None:
            return True
        if getattr(getattr(m, 'document', None), 'voice', False):
            return True
    return False


async def start_emergency_session(event, client, patient: PatientData, recipient):
    system_instruction = (
        "You are an emergency triage assistant. Identify the situation from text, image, or voice. "
        "Provide brief assessment, step-wise first-aid advice, and a next action. "
        "Return a single strict JSON object with keys: triage_level, brief_assessment, first_aid_advice, next_action."
    )
    parts = []
    text = event.message.message or ""
    if text:
        parts.append(types.Part.from_text(text=text))
    media = getattr(event.message, 'media', None)
    if media:
        b = io.BytesIO()
        try:
            await client.download_media(event.message, file=b)
            data = b.getvalue()
            if getattr(media, 'photo', None) is not None:
                parts.append(types.Part.from_bytes(data=data, mime_type='image/jpeg'))
            else:
                parts.append(types.Part.from_bytes(data=data, mime_type='audio/ogg'))
        except Exception:
            pass
    pid = patient.ID if patient else ""
    res = generate_emergency_json(system_instruction=system_instruction, parts=parts, patient_id=pid)
    summary = {}
    try:
        summary = json.loads(res.get('text', '{}'))
    except Exception:
        summary = {}
    SESSION_STATE[str(recipient)] = {
        'status': 'EMERGENCY',
        'patient_context': patient,
        'emergency_summary': summary,
    }
    brief = summary.get('brief_assessment') or 'Please describe your situation briefly.'
    advice = summary.get('first_aid_advice') or ''
    reply = brief
    if advice:
        reply = f"{brief}\n{advice}"
    await client.send_message(recipient, reply)
    triage = (summary.get('triage_level') or '').lower()
    if triage in ['severe', 'critical', 'urgent']:
        await client.send_message(recipient, "If this is serious, please send your live location now.")


def _build_system_instruction(patient_data: 'PatientData') -> str:
    """Builds the comprehensive system instruction for Gemini using the PatientData object."""

    # 1. Build medication list text safely
    meds = patient_data.CurrentMedications.medications if patient_data.CurrentMedications else []
    if meds:
        medication_list = "\n".join([
            f"- {m.name} ({m.dosage}, {m.frequency}, {m.instructions})"
            for m in meds
        ])
    else:
        medication_list = "- No medications recorded."

    # 2. Prepare other patient info safely
    comorbidities_text = ", ".join(patient_data.Comorbidities) if patient_data.Comorbidities else "None recorded"
    allergies_text = ", ".join(patient_data.Allergies) if patient_data.Allergies else "None recorded"

    # 3. Extract key vitals
    vitals = patient_data.BaselineVitals
    bp = vitals.blood_pressure
    hr = vitals.heart_rate

    # 4. Synthesize the complete system instruction/context
    return f"""
You are a compassionate, professional post-operative remote health monitoring AI assistant named **VitaSync**.
Your primary goal is to perform a quick, personalized daily safety check-in, focusing on high-risk symptoms and compliance with care instructions.

**Your absolute safety instructions:**
* Maintain an empathetic, clear, and focused medical tone.
* If the patient reports any critical symptom (e.g., **severe chest pain**, **high fever (>38.5°C)**, **difficulty breathing**, **excessive wound bleeding**), you **MUST** immediately stop the check-in and instruct them to contact their emergency contacts and doctor.
* Emergency Contact: {patient_data.EmergencyContactName}, Phone: {patient_data.EmergencyContactPhone}
* Doctor: Dr. {patient_data.Doctor.FirstName} {patient_data.Doctor.LastName}, Phone: {patient_data.Doctor.PhoneNumber}

**Patient Profile:**
- Name: {patient_data.User.FirstName} {patient_data.User.LastName}
- Condition Summary: {patient_data.ConditionSummary}
- Baseline Vitals: BP {bp}, HR {hr}
- Risk Level: **{patient_data.RiskLevel.upper()}**
- Comorbidities: {comorbidities_text}
- Known Allergies: {allergies_text}
- Current Medications:
{medication_list}

**TASK:**
Based on the conversation history and the patient's profile, generate the next logical question to continue the safety check-in. Do not repeat information already gathered, and ensure the conversation flows naturally toward gathering key monitoring data (e.g., current vitals, pain level, medication compliance).
""".strip()

async def process_ai_answer(client, recipient, user_answer):
    recipient_key = str(recipient)
    session_data = SESSION_STATE.get(recipient_key)
    if session_data is None:
        await client.send_message(recipient, "Error: Your check-in session was lost. Please type 'Yes' to start a new one.")
        return
    if "end" in user_answer.lower() or "stop" in user_answer.lower() or "bye" in user_answer.lower():
        del SESSION_STATE[recipient_key]
        await client.send_message(recipient, "Thank you for completing the check-in.")
        return
    questions = session_data.get("question_set", [])
    idx = session_data.get("index", 0)
    if idx < len(questions):
        q = questions[idx]
        session_data["answers"].append({
            "category": q.get("category", ""),
            "question": q.get("question", ""),
            "answer": user_answer,
        })
        session_data["index"] = idx + 1
    next_idx = session_data.get("index", 0)
    if next_idx < len(questions):
        await client.send_message(recipient, questions[next_idx].get("question", ""))
        SESSION_STATE[recipient_key] = session_data
        return
    patient_data = session_data["patient_context"]
    meds = patient_data.CurrentMedications.medications if patient_data.CurrentMedications else []
    vitals = patient_data.BaselineVitals
    profile = {
        "name": f"{patient_data.User.FirstName} {patient_data.User.LastName}",
        "condition_summary": patient_data.ConditionSummary,
        "baseline_vitals": {
            "blood_pressure": vitals.blood_pressure,
            "heart_rate": vitals.heart_rate,
        },
        "comorbidities": patient_data.Comorbidities or [],
        "medications": [m.name for m in meds],
        "risk_level": patient_data.RiskLevel,
        "monitoring_frequency": patient_data.MonitoringFrequency,
    }
    summary_instruction = (
        "You are a clinical AI assistant generating a daily check-in note for a high-risk patient being remotely monitored. "
        "Your primary goal is to synthesize the patient's self-reported answers, compare them against the patient's existing medical record (patient_profile), "
        "and identify any immediate concerns, deviations from baseline, or high-risk findings. The output must be a single, strictly valid JSON object structured as a simplified clinical summary."
    )
    patient_answers = {"answers": session_data["answers"]}
    output_format = {
        "subjective_summary": "",
        "assessment_finding": "",
        "risk_level_change": "",
        "plan_recommendation": "",
    }
    summary_payload = {
        "patient_profile": profile,
        "patient_answers": patient_answers,
        "instruction": "Generate a concise clinical feedback note based on the patient_profile and patient_answers. The output must be a JSON object with the keys: subjective_summary, assessment_finding, risk_level_change, and plan_recommendation.",
        "output_format": output_format,
    }
    try:
        res = generate_ai_chat_response(
            system_instruction=summary_instruction,
            history=[],
            new_message=json.dumps(summary_payload),
            patient_id=patient_data.ID,
        )
        summary_text = res.get("text")
        summary_json = json.loads(summary_text) if summary_text else {}
    except Exception:
        summary_json = {}
    submit_checkin_session(
        patient_id=patient_data.ID,
        questions=questions,
        answers=session_data["answers"],
        summary=summary_json,
    )
    await client.send_message(recipient, "Thank you. Your check-in is complete.")
    del SESSION_STATE[recipient_key]


async def process_emergency_message(event, client):
    key = str(event.chat_id)
    data = SESSION_STATE.get(key) or {}
    if getattr(event.message, 'media', None):
        media = event.message.media
        geo = getattr(media, 'geo', None)
        if geo:
            await client.send_message(event.chat_id, "Location received. Dispatching assistance.")
            del SESSION_STATE[key]
            return
    text = event.message.message or ""
    if any(x in text.lower() for x in ["location", "share location", "address"]):
        await client.send_message(event.chat_id, "Please share your live location via Telegram.")
        return
    await client.send_message(event.chat_id, "Stay safe. If possible, send your location for help.")
