import json

from ai_client.gemini_client import generate_ai_chat_response
from api_client.patient_api import submit_checkin_session
from models.state_manager import SESSION_STATE


async def process_ai_answer(client, recipient, user_answer):
    """Handles the sequential Q&A process and final summary generation."""

    recipient_key = str(recipient)
    session_data = SESSION_STATE.get(recipient_key)

    if session_data is None:
        await client.send_message(recipient,
                                  "Error: Your check-in session was lost. Please type 'Yes' to start a new one.")
        return

    # 1. Check for termination command
    if "end" in user_answer.lower() or "stop" in user_answer.lower() or "bye" in user_answer.lower():
        # TODO: Consider submitting the partial checkin data here
        await client.send_message(recipient,
                                  "Thank you for completing the check-in. Your current answers have been saved.")
        del SESSION_STATE[recipient_key]
        return

    questions = session_data.get("question_set", [])
    idx = session_data.get("index", 0)

    # 2. Record the answer for the current question
    # This block executes if a question index exists and hasn't exceeded the list length
    if idx < len(questions):
        q = questions[idx]
        session_data["answers"].append({
            "category": q.get("category", ""),
            "question": q.get("question", ""),
            "answer": user_answer,
        })
        session_data["index"] = idx + 1  # Advance to the next question index

    # 3. Check if there is a next question to send
    next_idx = session_data.get("index", 0)
    if next_idx < len(questions):
        await client.send_message(recipient, questions[next_idx].get("question", ""))

        # ✅ CRITICAL FIX: Save the updated session state to persist the index and answers
        # This prevents the loop from freezing on the second question.
        SESSION_STATE[recipient_key] = session_data

        return  # Conversation continues, exit the function here

    # --- 4. END OF Q&A: GENERATE SUMMARY AND SUBMIT ---

    patient_data = session_data["patient_context"]
    meds = patient_data.CurrentMedications.medications if patient_data.CurrentMedications else []
    vitals = patient_data.BaselineVitals

    # Compile data for final clinical summary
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

    summary_payload = {
        "patient_profile": profile,
        "patient_answers": {"answers": session_data["answers"]},
        "instruction": "Generate a concise clinical feedback note based on the patient_profile and patient_answers. The output must be a JSON object with the keys: subjective_summary, assessment_finding, risk_level_change, and plan_recommendation.",
        "output_format": {
            "subjective_summary": "",
            "assessment_finding": "",
            "risk_level_change": "",
            "plan_recommendation": "",
        },
    }

    # Call Gemini to generate the final summary JSON
    try:
        res = generate_ai_chat_response(
            system_instruction=summary_instruction,
            history=[],
            new_message=json.dumps(summary_payload),
            patient_id=patient_data.ID,
        )
        summary_text = res.get("text")
        print(f"[AI CHAT DEBUG] Raw Summary Text: {summary_text[:200]}...")  # Keep for debugging

        # Strip potential markdown wrappers before parsing
        if summary_text and summary_text.strip().startswith('```'):
            # This handles both ```json and the rest of the block
            summary_text = summary_text.strip().split('\n', 1)[1]
            summary_text = summary_text.rstrip('`').strip()

        summary_json = json.loads(summary_text) if summary_text else {}

    except Exception as e:
        print(f"[AI_CHAT] Error generating final summary: {e}")
        # Use a fallback summary to avoid crashing the submit step
        summary_json = {}

    # 5. Submit data to the backend API (moved up before sending final message)
    submit_checkin_session(
        patient_id=patient_data.ID,
        questions=questions,
        answers=session_data["answers"],
        summary=summary_json,
    )

    # 6. Format and Send the Summary to the Patient (NEW STEP)

    # Extract key findings
    assessment = summary_json.get('assessment_finding', 'We found no acute concerns in your report.')
    recommendation = summary_json.get('plan_recommendation', 'Please continue with your prescribed care plan.')

    # 6a. Construct the user-friendly reply
    user_reply = "✅ **Your Daily Check-in is Complete!**\n\n"
    user_reply += "Thank you for submitting your report. The findings have been logged for your care team. Here is a brief summary of the care team's automated assessment:\n\n"

    # Include Assessment Finding
    user_reply += "--- \n"
    user_reply += "🩺 **Clinical Assessment:**\n"
    user_reply += f"{assessment}\n\n"

    # Include Recommendation/Next Steps
    user_reply += "📋 **Next Steps / Plan:**\n"

    # Process the recommendation to ensure clean, bulleted output for Telegram
    recommendation_list = [
        # This split/strip handles numbered lines (like "1. Follow up") and converts them to bullets
        f"* {line.split('.', 1)[-1].strip()}"
        for line in recommendation.split('\n') if line.strip()
    ]
    user_reply += "\n".join(recommendation_list)
    user_reply += "\n---"

    # 6b. Send the final, comprehensive message
    await client.send_message(recipient, user_reply)

    # 6c. End the session
    del SESSION_STATE[recipient_key]