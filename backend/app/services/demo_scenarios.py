"""Fixed synthetic scenarios for an offline, explicitly non-AI demo path."""

from app.schemas.referral import ExtractedReferral

SCENARIOS: dict[str, dict] = {
    "clean-cardio": {
        "label": "Clean cardiology referral",
        "raw_text": "67-year-old female with exertional chest tightness (CCS Class II) for 3 weeks. History: hypertension (10 years), type 2 diabetes. Medications: amlodipine 5mg OD, metformin 500mg BD. Allergies: none documented. Vitals: BP 130/80 mmHg, HR 72 bpm, SpO2 98%, temperature 98.4 F. ECG: sinus rhythm with non-specific T-wave flattening V5-V6. Refer to Cardiology. Referring clinician: Dr. Aarti Deshmukh, phone +91 98220 11234.",
        "extracted": {"patient": {"patient_age": 67, "patient_sex": "female"}, "situation": {"reason_for_referral": "Exertional chest tightness (CCS Class II) for 3 weeks", "urgency_source": "not_documented"}, "background": {"history": "Hypertension (10 years), type 2 diabetes", "medications": ["amlodipine 5mg OD", "metformin 500mg BD"], "allergies": []}, "assessment": {"vitals": {"blood_pressure": "130/80 mmHg", "heart_rate": "72 bpm", "spo2": "98%", "temperature": "98.4 F"}, "investigations": ["ECG: sinus rhythm with non-specific T-wave flattening V5-V6"]}, "recommendation": {"referred_to": "Cardiology", "referring_physician_contact": "Dr. Aarti Deshmukh, phone +91 98220 11234"}},
    },
    "missing-info": {
        "label": "Missing information",
        "raw_text": "67-year-old female referred for chest pain. History of hypertension. Refer to cardiology.",
        "extracted": {"patient": {"patient_age": 67, "patient_sex": "female"}, "situation": {"reason_for_referral": "Chest pain", "urgency_source": "not_documented"}, "background": {"history": "Hypertension"}, "recommendation": {"referred_to": "Cardiology"}},
    },
    "med-allergy": {
        "label": "Potential medication/allergy conflict",
        "raw_text": "54-year-old male with community-acquired pneumonia. Penicillin allergy documented. Current medication: amoxicillin 500mg TDS. Refer to internal medicine.",
        "extracted": {"patient": {"patient_age": 54, "patient_sex": "male"}, "situation": {"reason_for_referral": "Community-acquired pneumonia", "urgency_source": "not_documented"}, "background": {"history": None, "medications": ["amoxicillin 500mg TDS"], "allergies": ["Penicillin"]}, "recommendation": {"referred_to": "Internal medicine"}},
    },
    "demographic": {
        "label": "Demographic inconsistency",
        "raw_text": "Patient aged 67 presenting with fatigue and unintentional weight loss. BP 138/86, on levothyroxine. Later documented age 61, referred to endocrinology.",
        "extracted": {"patient": {"patient_age": 67}, "situation": {"reason_for_referral": "Fatigue and unintentional weight loss", "urgency_source": "not_documented"}, "background": {"medications": ["levothyroxine"]}, "assessment": {"vitals": {"blood_pressure": "138/86"}}, "recommendation": {"referred_to": "Endocrinology"}},
    },
    "messy-shorthand": {
        "label": "Clinical shorthand",
        "raw_text": "67F c/o CP. Hx HTN + DM. BP 160/100, SpO2 91%. On ASA + metformin. Allergy: PCN. Refer cardio.",
        "extracted": {"patient": {"patient_age": 67, "patient_sex": "female"}, "situation": {"reason_for_referral": "CP", "urgency_source": "not_documented"}, "background": {"history": "HTN + DM", "medications": ["ASA", "metformin"], "allergies": ["PCN"]}, "assessment": {"vitals": {"blood_pressure": "160/100", "spo2": "91%"}}, "recommendation": {"referred_to": "Cardio"}},
    },
    "pune-specialist": {
        "label": "Specialist routing",
        "raw_text": "67-year-old female with exertional chest tightness and dyspnea. History of hypertension (10 years), on amlodipine. Known allergy to penicillin (severe rash). BP 150/92, HR 82 bpm, SpO2 96%. Refer to Cardiology at Kothrud Care Clinic, Pune. Referring clinician: Dr. Joshi, phone +91 98220 33456.",
        "extracted": {"patient": {"patient_age": 67, "patient_sex": "female"}, "situation": {"reason_for_referral": "Exertional chest tightness and dyspnea", "urgency_source": "not_documented"}, "background": {"history": "Hypertension (10 years)", "medications": ["amlodipine"], "allergies": ["penicillin (severe rash)"]}, "assessment": {"vitals": {"blood_pressure": "150/92", "heart_rate": "82 bpm", "spo2": "96%"}}, "recommendation": {"referred_to": "Cardiology at Kothrud Care Clinic, Pune", "referring_physician_contact": "Dr. Joshi, phone +91 98220 33456"}},
    },
}

SCENARIO_DESCRIPTIONS = {
    "clean-cardio": "Complete cardiology referral with history, medication, vitals and contact details.",
    "missing-info": "Demonstrates missing vitals, medication details and referring clinician contact.",
    "med-allergy": "Demonstrates a documented medication and allergy inconsistency for clinician review.",
    "demographic": "Demonstrates conflicting age statements within one referral narrative.",
    "messy-shorthand": "Demonstrates terse clinical shorthand and undocumented fields.",
    "pune-specialist": "Demonstrates a specialty referral with destination details and documented allergy information.",
}


def list_scenarios() -> list[dict[str, str]]:
    return [{
        "id": scenario_id,
        "label": data["label"],
        "description": SCENARIO_DESCRIPTIONS[scenario_id],
        "mode": "deterministic synthetic scenario",
    } for scenario_id, data in SCENARIOS.items()]


def get_scenario(scenario_id: str) -> tuple[dict, ExtractedReferral] | None:
    scenario = SCENARIOS.get(scenario_id)
    if scenario is None:
        return None
    return scenario, ExtractedReferral.model_validate(scenario["extracted"])
