import json

from google.genai import types

from ai_client.gemini_client import generate_ai_chat_response
from models.patient import PatientData
from models.state_manager import SESSION_STATE


async def start_ai_session(client, patient: PatientData, recipient):
    """Generates the initial set of structured questions from Gemini and starts the Q&A session."""

    patient_data = patient
    meds = patient_data.CurrentMedications.medications if patient_data.CurrentMedications else []
    vitals = patient_data.BaselineVitals

    # 1. System instruction for generating the JSON question set
    system_instruction = (
        "You are a highly analytical and clinically aware health check-in agent. "
        "Your task is to generate a set of personalized check-in questions for a patient based on their detailed medical record. "
        "The questions must prioritize the patient's most critical conditions and current treatment plan. "
        "The output must be a single, strictly valid JSON object."
    )

    # 2. Prepare user data payload for JSON input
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

    # 3. Call Gemini to generate the structured question list
    questions = []
    text = None
    try:
        ai_response = generate_ai_chat_response(
            system_instruction=system_instruction,
            history=[],
            new_message=json.dumps(payload),
            patient_id=patient_data.ID,
        )

        text = ai_response.get("text")
        cleaned_text = text

        # --- IMPROVED JSON CLEANING LOGIC ---
        if text:
            # Check for and strip leading/trailing Markdown code blocks
            stripped_text = text.strip()
            if stripped_text.startswith('```'):
                # Split at the first newline after ```json
                cleaned_text = stripped_text.split('\n', 1)[-1]
                # Strip the trailing ```
                if cleaned_text.endswith('```'):
                    cleaned_text = cleaned_text[:-3].strip()

            cleaned_text = cleaned_text.strip()  # Final trim
        # -----------------------------------

        if not cleaned_text:
            print("[AI_CHAT] ERROR: Gemini returned empty or only code wrappers.")
            questions = []
        else:
            print(f"[AI_CHAT] Cleaned Text: {cleaned_text[:100]}...")

            # Attempt to parse the cleaned JSON
            data = json.loads(cleaned_text)
            questions = data.get("check_in_questions", [])

    except json.JSONDecodeError as e:
        print(f"[AI_CHAT] JSON PARSE FAILED: {e}. Raw text was: {text}")
        questions = []

    except Exception as e:
        print(f"[AI_CHAT] General Error generating questions: {e}")
        questions = []

    if not isinstance(questions, list):
        questions = []

    # 4. Initialize session state for Q&A loop
    SESSION_STATE[str(recipient)] = {
        "status": "IN_QNA",
        "patient_context": patient_data,  # Use patient_data (full object)
        "question_set": questions,
        "index": 0,
        "answers": [],
    }

    # 5. Send the first question or an error message
    if questions:
        initial_user_prompt = "Please start the daily safety check-in."

        # Update the history with the exchange that generated the question set
        SESSION_STATE[str(recipient)]['history'] = [
            # FIXED: Use 'text=' keyword argument
            types.Content(role="user", parts=[types.Part.from_text(text=initial_user_prompt)]),
            # FIXED: Use 'text=' keyword argument
            types.Content(role="model", parts=[types.Part.from_text(text=questions[0].get("question", ""))])
        ]

        await client.send_message(recipient, questions[0].get("question", ""))
    else:
        await client.send_message(recipient,
                                  "Unable to generate personalized questions for your check-in. Please try again later.")
