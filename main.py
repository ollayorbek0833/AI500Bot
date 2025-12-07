# main.py

import asyncio
from datetime import datetime, time

from telethon import TelegramClient, events
from config import API_ID, API_HASH, SESSION_NAME
from api_client.patient_api import get_organization_id, get_all_patients
from models.state_manager import SESSION_STATE
from telegram_bot.checkin_sender import send_message_by_username
from telegram_bot.message_handler import handle_new_message

# NOTE: Removed the unused 'from models.patient import PatientSummary' line

# Initialize the Telethon Client
# sequential_updates=True is good for preserving message order
client = TelegramClient(SESSION_NAME, API_ID, API_HASH, sequential_updates=True)

# Flag to ensure the check-in only runs once per day
CHECKIN_SENT_TODAY = False


# --- 1. DAILY CHECK-IN LOGIC (Your existing function, slightly renamed) ---

async def run_daily_checkins():
    """Fetches patients and sends the initial check-in message, skipping those who checked in today."""

    # ... (Authorization and organization ID checks remain here) ...

    # Patient list is fetched from the backend API
    patients = get_all_patients(get_organization_id())
    # ... (Error checks remain here) ...

    today = datetime.now().date()  # Get today's date once
    print(f"[DAILY CHECKIN] Found {len(patients)} patient(s) to process for {today}.")

    for patient in patients:
        username = patient.telegram_username

        # --- NEW LOGIC: Check if the patient has already checked in today ---
        last_checkin = getattr(patient, 'last_checkin_date', None)

        # Convert last_checkin (which might be a string or datetime) to a date object for comparison
        if last_checkin:
            try:
                # Assuming last_checkin is a datetime object or can be parsed
                last_checkin_date_obj = last_checkin.date() if isinstance(last_checkin,
                                                                          datetime) else datetime.strptime(
                    str(last_checkin), '%Y-%m-%d').date()
            except:
                last_checkin_date_obj = None  # Fallback if parsing fails

            if last_checkin_date_obj == today:
                print(f"[DAILY CHECKIN] Skipping {username}. Check-in already completed today.")
                continue  # Skip this patient and go to the next one

        # --- (Rest of the check-in sending logic continues only if not skipped) ---
        if username:
            message_text = 'Welcome to the daily health check-in. Are you ready to begin? (Reply Yes/No)'
            message_result = await send_message_by_username(client, username, message_text)

            if message_result and message_result.peer_id:
                chat_id = message_result.peer_id.user_id
                key = str(chat_id)
                SESSION_STATE[key] = {'status': 'WAITING_CONSENT'}
                print(f"[DAILY CHECKIN] Message sent and state set for {username} (Chat ID: {key})")
            else:
                print(f"[DAILY CHECKIN] ⚠️ Could not send message or track session for {username}.")

        else:
            print(f"[DAILY CHECKIN] ⚠️ Skipping patient with no valid Telegram username: {patient.patient_id}")

    print("\n--- Scheduled Daily Check-in Process Complete ---")


# --- 2. SCHEDULING MECHANISM ---

async def daily_scheduler(client):
    """Checks the time every 60 seconds and triggers the check-in process at 9:00 AM."""

    global CHECKIN_SENT_TODAY

    # Target time: 9:00 AM
    TARGET_TIME = time(9, 0, 0)

    print(f"[SCHEDULER] Starting daily check-in scheduler. Target: {TARGET_TIME}")

    while True:
        now = datetime.now()
        current_time = now.time()

        # Logic to trigger between 9:00 AM and 9:59 AM, but only once
        if current_time >= TARGET_TIME and current_time.hour == 9 and not CHECKIN_SENT_TODAY:
            print(f"[SCHEDULER] 9:00 AM window detected. Running daily check-ins...")

            # --- Trigger the main check-in function ---
            await run_daily_checkins()

            # --- Set the flag to prevent duplicate sending for the rest of the day ---
            CHECKIN_SENT_TODAY = True
            print("[SCHEDULER] Check-in process finished. Waiting for next day.")

        # Logic to reset the flag after the check-in window (e.g., at 10 AM)
        if current_time.hour >= 10 and CHECKIN_SENT_TODAY:
            CHECKIN_SENT_TODAY = False
            print("[SCHEDULER] Flag reset for the next day.")

        # Wait for a brief interval before checking the time again
        await asyncio.sleep(60)  # Check the time every minute


# --- 3. MAIN EXECUTION ---

async def main():
    await client.start()
    print("✅ Telethon client connected and authorized.")

    # 1. Start the message handler (Telegram listener)
    client.add_event_handler(lambda e: handle_new_message(e, client),
                             events.NewMessage(incoming=True))
    print("Listening for incoming messages...")

    # 2. Start the scheduling task concurrently
    scheduler_task = asyncio.create_task(daily_scheduler(client))

    # 3. Keep the client running until disconnected
    try:
        await client.run_until_disconnected()
    finally:
        # Ensure the scheduler task is cancelled when the main loop exits
        scheduler_task.cancel()
        print("Bot stopped. Scheduler task cancelled.")


if __name__ == '__main__':
    # Ensure the user state in message_handler is consistently a dictionary
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nBot process manually stopped.")
    except Exception as e:
        print(f"An unexpected error occurred during execution: {e}")