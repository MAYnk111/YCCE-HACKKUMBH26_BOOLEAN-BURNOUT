"""Tests for English-to-ISL translation, confidence validation, and consultation safety."""


def test_translate_to_isl_sov_and_honest_signkit_fallback(client):
    resp = client.post(
        "/api/v1/ai/translate-to-isl",
        json={"text": "Do you have chest pain?", "session_id": "s-1"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["isl_glosses"] == ["YOU", "CHEST", "PAIN"]
    assert body["sov_structure"]["subject"] == ["YOU"]
    assert body["signkit_ready"] is True
    assert body["coverage_ratio"] == 0.3333
    assert body["high_contrast_caption"] == "Do you have chest pain?"
    assert body["animations"][0]["available"] is True
    assert body["animations"][0]["animation_id"] == "signkit:word:YOU"
    assert body["animations"][1]["available"] is False
    assert body["animations"][2]["available"] is False


def test_validate_translation_requires_confirmation_below_high_threshold(client):
    resp = client.post(
        "/api/v1/ai/validate-translation",
        json={
            "session_id": "s-2",
            "gloss_sequence": ["HEAD", "PAIN", "TWO", "DAY"],
            "candidate_english": "I have had a headache for two days.",
            "confidence": 0.65,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["approved"] is False
    assert body["status"] == "needs_confirmation"
    assert body["confidence_level"] == "medium"
    assert body["clarification_prompt"] is not None


def test_validate_translation_accepts_patient_correction(client):
    resp = client.post(
        "/api/v1/ai/validate-translation",
        json={
            "session_id": "s-2",
            "gloss_sequence": ["STOMACH", "PAIN"],
            "candidate_english": "Chest pain",
            "confidence": 0.50,
            "patient_confirmed": False,
            "patient_correction": "I have stomach pain, not chest pain.",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["approved"] is True
    assert body["status"] == "corrected"
    assert body["final_english"] == "I have stomach pain, not chest pain."


def test_validate_translation_blocks_unverified_prescription_claim(client):
    resp = client.post(
        "/api/v1/ai/validate-translation",
        json={
            "session_id": "s-3",
            "gloss_sequence": ["FEVER", "MEDICINE"],
            "candidate_english": "Take 500 mg paracetamol twice daily.",
            "confidence": 0.95,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["approved"] is False
    assert body["status"] == "rejected_safety"
    assert len(body["safety_warnings"]) >= 1


def test_consultation_summary_requires_confirmation_on_tasks(client):
    resp = client.post(
        "/api/v1/ai/consultation/summary",
        json={
            "session_id": "consult-1",
            "turns": [
                {
                    "speaker": "patient",
                    "text": "Fever for two days.",
                    "glosses": ["FEVER", "TWO", "DAY"],
                    "confidence": 0.72,
                    "confirmed": False,
                },
                {
                    "speaker": "doctor",
                    "text": "Drink fluids and rest.",
                    "confirmed": True,
                },
            ],
            "verified_doctor_instructions": ["Monitor temperature twice daily."],
            "patient_consent_for_summary": True,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["unconfirmed_turn_count"] == 1
    assert body["requires_clinician_and_patient_review"] is True
    assert len(body["proposed_tasks"]) == 2
    assert all(task["requires_confirmation"] is True for task in body["proposed_tasks"])
    assert all(task["confirmed"] is False for task in body["proposed_tasks"])


def test_consultation_summary_respects_consent_false(client):
    resp = client.post(
        "/api/v1/ai/consultation/summary",
        json={
            "session_id": "consult-no-consent",
            "turns": [{"speaker": "patient", "text": "Headache", "confirmed": True}],
            "patient_consent_for_summary": False,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["proposed_tasks"] == []
    assert "consent" in body["summary_text"].lower()
