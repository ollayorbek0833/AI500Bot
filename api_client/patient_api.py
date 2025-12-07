# api_client/patient_api.py

from models.patient import Patient, PatientData
from config import BASE_URL, API_VERSION, HEADERS
import requests
from typing import Optional, Dict, Any



def get_organization_id():
    endpoint = f"{BASE_URL}/{API_VERSION}/organizations"
    print(f"1. Fetching organization list from: {endpoint}")

    try:
        response = requests.get(endpoint, headers=HEADERS)
        response.raise_for_status()
        data = response.json()

        orgs = data.get('data')

        if orgs and isinstance(orgs, list) and orgs[0].get('ID'):
            org_id = orgs[0]['ID']
            print(f"✅ Found Organization ID: {org_id}")
            return org_id
        else:
            print("❌ API response successful but missing Organization ID.")
            return None

    except requests.exceptions.RequestException as e:
        print(f"❌ API Error fetching organization list: {e}")
        return None


def get_all_patients(organization_id):
    endpoint = f"{BASE_URL}/{API_VERSION}/users/patients"
    params = {'orgId': organization_id}
    print(f"2. Fetching all patients for Org ID: {organization_id}")

    try:
        response = requests.get(endpoint, headers=HEADERS, params=params)
        response.raise_for_status()
        data = response.json()

        if data and isinstance(data.get('data'), list):
            patients = []
            for patient_data in data['data']:
                username = patient_data.get('TelegramUsername')

                if username:
                    patient = Patient(
                        patient_id=patient_data.get('ID'),
                        telegram_username=username,
                        phone_number=patient_data.get('PhoneNumber'),
                        first_name=patient_data.get('FirstName')
                    )
                    patients.append(patient)

            return patients
        else:
            print("❌ API response successful but missing 'data' list.")
            return []

    except requests.exceptions.RequestException as e:
        print(f"❌ API Error fetching patient list: {e}")
        return []


def get_patient_by_username(telegram_username):
    """
    Fetches the internal Patient record using the Telegram Username.
    Uses the endpoint: GET /users/patient/tg/{username}
    """
    clean_username = telegram_username.lstrip('@')
    endpoint = f"{BASE_URL}/{API_VERSION}/users/patients/telegram/{clean_username}"
    print(f"   [API] Looking up Patient ID for username: {telegram_username}")

    try:
        # ... (rest of the API request and Patient object creation) ...
        response = requests.get(endpoint, headers=HEADERS)
        response.raise_for_status()
        patient_data = response.json()

        if patient_data:
            return Patient(
                patient_id=patient_data.get('ID'),
                telegram_username=patient_data.get('TelegramUsername'),
                phone_number=patient_data.get('PhoneNumber'),
                first_name=patient_data.get('FirstName')
            )
        else:
            return None

    except requests.exceptions.RequestException as e:
        if response.status_code == 404:
            print(f"   [API] Error: Username {telegram_username} not found in backend.")
        else:
            print(f"   [API] Error during username lookup: {e}")
        return None



def get_patient_by_id(
    patient_id: str,
) -> Optional[PatientData]:

    endpoint_url = f"{BASE_URL}/{API_VERSION}/users/patients/{patient_id}"

    try:
        print(f"   [API] Fetching full patient record for ID: {patient_id}")
        response = requests.get(endpoint_url)
        response.raise_for_status()

        raw_data: Dict[str, Any] = response.json()

        return PatientData.from_dict(raw_data)

    except requests.exceptions.HTTPError as http_err:
        print(f"❌ HTTP error {response.status_code} occurred: {http_err}")
    except requests.exceptions.RequestException as req_err:
        print(f"❌ Request error occurred: {req_err}")
    except KeyError as key_err:
        print(f"❌ Parsing Error: Missing required key in API response: {key_err}")
    except Exception as e:
        print(f"❌ An unexpected error occurred: {e}")

    return None


def submit_checkin_session(patient_id: str, questions: Any, answers: Any, summary: Any) -> bool:
    endpoint = f"{BASE_URL}/{API_VERSION}/users/patients/{patient_id}/checkins"
    payload = {
        "questions": questions,
        "answers": answers,
        "summary": summary,
    }
    try:
        response = requests.post(endpoint, headers=HEADERS, json=payload)
        response.raise_for_status()
        return True
    except requests.exceptions.RequestException:
        return False


