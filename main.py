# main.py

from telethon import TelegramClient, events
from config import API_ID, API_HASH, SESSION_NAME
from api_client.patient_api import get_organization_id, get_all_patients
from telegram_bot.checkin_sender import send_message_by_username
from telegram_bot.message_handler import handle_new_message
from telegram_bot.message_handler import SESSION_STATE

# Initialize the Telethon Client
client = TelegramClient(SESSION_NAME, API_ID, API_HASH, sequential_updates=True)


async def run_daily_checkin():
    await client.start()
    if not await client.is_user_authorized():
        print("🛑 Client not authorized. Please log in first.")
        return

    print("🚀 Telethon client authorized. Starting daily check-in process.")

    org_id = get_organization_id()
    if not org_id:
        print("Could not retrieve Organization ID. Exiting.")
        return

    patients = get_all_patients(org_id)
    if not patients:
        print("No Patient records found for this organization. Exiting.")
        return

    print(f"Found {len(patients)} patient(s).")

    for patient in patients:
        print(f"\n3. Processing Patient: {patient.first_name} ({patient.patient_id}) {patient.telegram_username}")

        username = patient.telegram_username

        if username:
            print(f"   Messaging target username: {username}")

            message_result = await send_message_by_username(client, username, 'Welcome to the daily health check-in. Are you ready to begin? (Reply Yes/No)')

            if message_result and message_result.peer_id:
                # Extract the numeric chat_id from the message result
                # Note: For users, the peer_id is a User ID, which is the chat_id in a private chat.
                chat_id = message_result.peer_id.user_id
                key = str(chat_id)

                SESSION_STATE[key] = 'WAITING_CONSENT'
                print(f"   State set to 'WAITING_CONSENT' for Chat ID: {key}")
            else:
                print(f"   ⚠️ Could not determine chat_id for {username}. Skipping session tracking.")

        else:
            print(f"   ⚠️ Skipping patient with no valid Telegram username: {patient.patient_id}")

    print("\n--- Daily Check-in Process Complete ---")


if __name__ == '__main__':
    client.add_event_handler(lambda e: handle_new_message(e, client),
                             events.NewMessage(incoming=True))

    with client:
        print("Listening for incoming messages...")
        client.loop.run_until_complete(run_daily_checkin())
        client.run_until_disconnected()
