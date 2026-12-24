"""
ClinBridge eval dataset clinbridge-eval-v1.0 — example source data.

All referral texts are FICTIONAL. No real patient identifiers, names, phone
numbers or medical records. Expected extractions are PARTIAL nested dicts
merged over an empty ExtractedReferral by the builder; only fields that a
correct extractor should populate are listed. Fields absent from `exp` are
expected to remain null / [].

`exp` may include "urgency_source"; when omitted the builder sets it to
"document" iff urgency_documented is non-null.

`note` carries annotation notes (always pending_clinical_review unless the
note says otherwise — engineering-verifiable structure is marked separately
by the builder).
"""

EXAMPLES = []


def ex(eid, category, text, exp, note="", **kw):
    EXAMPLES.append({
        "id": eid,
        "category": category,
        "language": "en",
        "raw_text": text.strip(),
        "expected": exp,
        "annotation_notes": note,
        **kw,
    })


# ---------------------------------------------------------------------------
# 1. clear_referral — complete, well-structured referrals (8)
# ---------------------------------------------------------------------------

ex("EVAL-CLR-01", "clear_referral", """
Referral for evaluation of persistent cough.
Patient: 58-year-old male.
Reason for referral: cough for 3 weeks, now with fever and breathlessness.
Urgency: semi-urgent.
History: hypertension, well controlled.
Medications: Amlodipine 5mg OD, Telmisartan 40mg OD.
Allergies: sulfa drugs.
Vitals: BP 142/88, HR 88, SpO2 97%, Temp 99.1F.
Investigations: CBC, sputum culture.
Imaging: chest X-ray shows right lower lobe opacity.
Diagnosis documented: suspected pneumonia.
Referred to: Dr. Shah, Pulmonology, City Hospital.
Referring physician contact: Clinic reception, Ext. 204.
""", {
    "patient": {"patient_age": 58, "patient_sex": "male"},
    "situation": {"reason_for_referral": "cough for 3 weeks, now with fever and breathlessness", "urgency_documented": "semi-urgent"},
    "background": {"history": "hypertension, well controlled", "medications": ["Amlodipine 5mg OD", "Telmisartan 40mg OD"], "allergies": ["sulfa drugs"]},
    "assessment": {"vitals": {"blood_pressure": "142/88", "heart_rate": "88", "spo2": "97%", "temperature": "99.1F"}, "investigations": ["CBC", "sputum culture"], "diagnosis_documented": "suspected pneumonia", "imaging": ["chest X-ray shows right lower lobe opacity"]},
    "recommendation": {"referred_to": "Dr. Shah, Pulmonology, City Hospital", "referring_physician_contact": "Clinic reception, Ext. 204"},
}, "Complete structured referral; all core fields documented.")

ex("EVAL-CLR-02", "clear_referral", """
Kindly refer this patient for cardiology opinion.
58 year old female with exertional chest discomfort for 2 days.
Past history: type 2 diabetes mellitus on treatment, hypothyroidism.
Current medicines: Metformin 500mg BD, Levothyroxine 50mcg OD.
Allergic to penicillin.
On examination: BP 150/92 mmHg, pulse 102/min, SpO2 96% on room air, temperature 98.4F.
ECG done: ST depression in lateral leads.
Impression: unstable angina cannot be excluded — needs urgent evaluation.
Please see in cardiology OPD. Referring consultant: Dr. Iyer, MBBS MD.
Contact the clinic on Ext. 118 for records.
""", {
    "patient": {"patient_age": 58, "patient_sex": "female"},
    "situation": {"reason_for_referral": "exertional chest discomfort for 2 days", "urgency_documented": "urgent"},
    "background": {"history": "type 2 diabetes mellitus on treatment, hypothyroidism", "medications": ["Metformin 500mg BD", "Levothyroxine 50mcg OD"], "allergies": ["penicillin"]},
    "assessment": {"vitals": {"blood_pressure": "150/92 mmHg", "heart_rate": "102/min", "spo2": "96%", "temperature": "98.4F"}, "investigations": ["ECG"], "diagnosis_documented": "unstable angina cannot be excluded", "imaging": ["ST depression in lateral leads"]},
    "recommendation": {"referred_to": "cardiology OPD", "referring_physician_contact": "Dr. Iyer, MBBS MD", "treatment_documented": None},
}, "Urgency inferred from 'urgent evaluation' phrasing — pending clinical review of urgency_source.")

ex("EVAL-CLR-03", "clear_referral", """
Referral to Orthopedics
Patient is a 45-year-old male.
Reason: left knee pain and swelling following a fall 10 days ago, worsening since.
Background: no significant past history. Not on any regular medication.
Allergies: none known.
Vitals recorded: BP 128/80, HR 76, SpO2 99%, Temp 98.6F.
X-ray left knee: no fracture seen.
Request: opinion on further management and physiotherapy referral.
Referred to: Dr. Kulkarni, Orthopedic Surgery, City Hospital.
Contact: Referring clinic desk, Ext. 305.
""", {
    "patient": {"patient_age": 45, "patient_sex": "male"},
    "situation": {"reason_for_referral": "left knee pain and swelling following a fall 10 days ago, worsening since", "urgency_documented": "routine"},
    "background": {"history": "no significant past history", "medications": [], "allergies": ["none known"]},
    "assessment": {"vitals": {"blood_pressure": "128/80", "heart_rate": "76", "spo2": "99%", "temperature": "98.6F"}, "investigations": ["X-ray left knee"], "imaging": ["no fracture seen"]},
    "recommendation": {"referred_to": "Dr. Kulkarni, Orthopedic Surgery, City Hospital", "referring_physician_contact": "Referring clinic desk, Ext. 305"},
}, "NOTE: text says 'Allergies: none known' — explicit negative. Expected allergies=[] (missing, not 'No known allergies' string). pending_clinical_review: whether explicit 'none known' should populate allergies list is a Phase 2C decision.")

ex("EVAL-CLR-04", "clear_referral", """
Please refer Mrs. age 67 years for neurology review.
She presents with progressive memory decline over 6 months and two episodes of unsteadiness.
Known history: hypertension for 15 years, osteoarthritis.
Medications: Amlodipine 10mg OD, Paracetamol 650mg SOS.
Drug allergies: none reported.
Vitals: BP 138/84, HR 74, SpO2 98%, Temp 98.2F.
MRI brain done at our centre — report awaited.
Working diagnosis: cognitive impairment, under evaluation.
Kindly review at neurology OPD. Referring doctor: Dr. Patil.
Contact: nursing station, Ext. 42.
""", {
    "patient": {"patient_age": 67, "patient_sex": "female"},
    "situation": {"reason_for_referral": "progressive memory decline over 6 months and two episodes of unsteadiness"},
    "background": {"history": "hypertension for 15 years, osteoarthritis", "medications": ["Amlodipine 10mg OD", "Paracetamol 650mg SOS"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "138/84", "heart_rate": "74", "spo2": "98%", "temperature": "98.2F"}, "investigations": ["MRI brain"], "diagnosis_documented": "cognitive impairment, under evaluation"},
    "recommendation": {"referred_to": "neurology OPD", "referring_physician_contact": "Dr. Patil", "treatment_documented": "nursing station, Ext. 42"},
}, "'Drug allergies: none reported' — explicit negative; allergies expected []. Contact field ambiguous between doctor and station — pending review.")

ex("EVAL-CLR-05", "clear_referral", """
Referral to Dermatology OPD.
Patient: 29-year-old female.
Reason for referral: recurrent eczematous rash over both hands for 3 months, not responding to topical steroids.
History: atopic dermatitis since childhood, asthma.
Medications: Fluticasone cream BD, Levocetirizine 5mg OD.
Allergies: nickel contact dermatitis.
No vitals recorded today.
Skin scraping for fungus sent.
Diagnosis documented: chronic hand eczema.
Please advise on patch testing and further management.
Referred by: Dr. Joshi, MD (Skin), City Clinic. Contact Ext. 77.
""", {
    "patient": {"patient_age": 29, "patient_sex": "female"},
    "situation": {"reason_for_referral": "recurrent eczematous rash over both hands for 3 months, not responding to topical steroids"},
    "background": {"history": "atopic dermatitis since childhood, asthma", "medications": ["Fluticasone cream BD", "Levocetirizine 5mg OD"], "allergies": ["nickel contact dermatitis"]},
    "assessment": {"investigations": ["Skin scraping for fungus"], "diagnosis_documented": "chronic hand eczema"},
    "recommendation": {"referred_to": "Dermatology OPD", "referring_physician_contact": "Dr. Joshi, MD (Skin), City Clinic"},
}, "Vitals explicitly 'No vitals recorded' — all vitals expected null.")

ex("EVAL-CLR-06", "clear_referral", """
Kind referral for gastroenterology opinion.
42-year-old male with epigastric pain and early satiety for 6 weeks, weight loss of 4 kg.
History: chronic smoker, alcohol use.
Medications: Pantoprazole 40mg OD.
Allergies: not known.
Vitals: BP 118/76, HR 82, SpO2 98%, Temp 98.9F.
Investigations: hemoglobin 11.2, stool occult blood positive.
Endoscopy advised.
Diagnosis documented: uninvestigated dyspepsia with alarm features.
Referred to: Dr. Mehta, Gastroenterology, City Hospital.
Referring physician contact: Dr. Kulkarni clinic, Ext. 12.
""", {
    "patient": {"patient_age": 42, "patient_sex": "male"},
    "situation": {"reason_for_referral": "epigastric pain and early satiety for 6 weeks, weight loss of 4 kg"},
    "background": {"history": "chronic smoker, alcohol use", "medications": ["Pantoprazole 40mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "118/76", "heart_rate": "82", "spo2": "98%", "temperature": "98.9F"}, "investigations": ["hemoglobin 11.2", "stool occult blood positive"], "diagnosis_documented": "uninvestigated dyspepsia with alarm features"},
    "recommendation": {"referred_to": "Dr. Mehta, Gastroenterology, City Hospital", "referring_physician_contact": "Dr. Kulkarni clinic, Ext. 12"},
}, "'Allergies: not known' — ambiguous negative phrasing; expected [] pending clinical review.")

ex("EVAL-CLR-07", "clear_referral", """
Referral to Pediatric OPD.
Patient is a 7-year-old girl.
Reason: recurrent tonsillitis, 4 episodes in 6 months, now with sore throat and fever.
History: born at term, no other significant history.
Medications: Paracetamol 250mg SOS for fever.
Allergies: none.
Vitals: Temp 101.2F, HR 110, SpO2 99%.
Throat swab sent for culture.
Diagnosis documented: acute tonsillitis, recurrent.
Request evaluation for tonsillectomy advice.
Referred to: Dr. Sharma, Pediatric Surgery, City Hospital. Contact Ext. 209.
""", {
    "patient": {"patient_age": 7, "patient_sex": "female"},
    "situation": {"reason_for_referral": "recurrent tonsillitis, 4 episodes in 6 months, now with sore throat and fever"},
    "background": {"history": "born at term, no other significant history", "medications": ["Paracetamol 250mg SOS"], "allergies": []},
    "assessment": {"vitals": {"heart_rate": "110", "spo2": "99%", "temperature": "101.2F"}, "investigations": ["Throat swab"], "diagnosis_documented": "acute tonsillitis, recurrent"},
    "recommendation": {"referred_to": "Dr. Sharma, Pediatric Surgery, City Hospital", "referring_physician_contact": "Ext. 209"},
}, "Partial vitals (no BP) — only documented vitals expected.")

ex("EVAL-CLR-08", "clear_referral", """
Please refer this patient to Endocrinology.
Patient: 51-year-old female.
Reason for referral: newly detected elevated blood sugar on routine checkup, fasting glucose 186 mg/dL.
History: gestational diabetes in 2015, family history of diabetes.
Medications: none currently.
Allergies: none documented.
Vitals: BP 132/84, HR 78, SpO2 98%, Temp 98.5F.
HbA1c: 8.2%.
Diagnosis documented: type 2 diabetes mellitus, newly diagnosed.
Kindly advise on treatment plan. Referred by Dr. Nair. Contact clinic desk Ext. 55.
""", {
    "patient": {"patient_age": 51, "patient_sex": "female"},
    "situation": {"reason_for_referral": "newly detected elevated blood sugar on routine checkup, fasting glucose 186 mg/dL"},
    "background": {"history": "gestational diabetes in 2015, family history of diabetes", "medications": [], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "132/84", "heart_rate": "78", "spo2": "98%", "temperature": "98.5F"}, "investigations": ["HbA1c"], "diagnosis_documented": "type 2 diabetes mellitus, newly diagnosed"},
    "recommendation": {"referred_to": "Endocrinology", "referring_physician_contact": "Dr. Nair"},
}, "'Medications: none currently' explicit negative — medications expected [].")

# ---------------------------------------------------------------------------
# 2. clinical_shorthand — abbreviations and terse clinical language (8)
# ---------------------------------------------------------------------------

ex("EVAL-SHO-01", "clinical_shorthand", """
c/o breathlessness x 2 wks. Hx DM2, HTN. On Metformin 500mg BD, Telmisartan 40mg OD. PCN allergy. Vitals: BP 160/96, HR 102, SpO2 91% RA. CXR: pulmonary edema. ?Acute heart failure — urgent review. Referred to Cardiology, City Hospital. Dr. Rao, Ext. 31.
""", {
    "patient": {"patient_sex": "male"},
    "situation": {"reason_for_referral": "breathlessness x 2 wks", "urgency_documented": "urgent"},
    "background": {"history": "DM2, HTN", "medications": ["Metformin 500mg BD", "Telmisartan 40mg OD"], "allergies": ["PCN"]},
    "assessment": {"vitals": {"blood_pressure": "160/96", "heart_rate": "102", "spo2": "91% RA"}, "imaging": ["pulmonary edema"], "investigations": ["CXR"]},
    "recommendation": {"referred_to": "Cardiology, City Hospital", "referring_physician_contact": "Dr. Rao"},
}, "Shorthand c/o, Hx, DM2, HTN, PCN, RA. Patient age/sex not stated — expected null. '?Acute heart failure' is a query, not documented diagnosis — diagnosis_documented expected null. pending_clinical_review.")

ex("EVAL-SHO-02", "clinical_shorthand", """
67F c/o epigastric pain x 3 days, vomiting. Hx PUD, on Pan 40mg OD. NKDA. Vitals stable. USG abdomen: no free fluid. R/o pancreatitis — needs lipase & CT. Referred to GI, City Hospital. Dr. Joshi.
""", {
    "patient": {"patient_age": 67, "patient_sex": "female"},
    "situation": {"reason_for_referral": "epigastric pain x 3 days, vomiting"},
    "background": {"history": "PUD", "medications": ["Pan 40mg OD"], "allergies": []},
    "assessment": {"investigations": ["lipase", "CT"], "imaging": ["no free fluid"]},
    "recommendation": {"referred_to": "GI, City Hospital", "referring_physician_contact": "Dr. Joshi"},
}, "NKDA = no known drug allergy → allergies []. 'R/o pancreatitis' is rule-out, diagnosis_documented expected null.")

ex("EVAL-SHO-03", "clinical_shorthand", """
45M, known epileptic, brought with 2 episodes of generalized tonic-clonic seizures today. On Levetiracetam 500mg BD. No allergies. Vitals: BP 130/85, HR 88, SpO2 99%, Temp 99.4F. CT head pending. R/o status epilepticus. Referred to Neurology OPD urgently. Dr. Patil, Ext. 19.
""", {
    "patient": {"patient_age": 45, "patient_sex": "male"},
    "situation": {"reason_for_referral": "2 episodes of generalized tonic-clonic seizures today", "urgency_documented": "urgently"},
    "background": {"history": "known epileptic", "medications": ["Levetiracetam 500mg BD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "130/85", "heart_rate": "88", "spo2": "99%", "temperature": "99.4F"}, "investigations": ["CT head"]},
    "recommendation": {"referred_to": "Neurology OPD", "referring_physician_contact": "Dr. Patil"},
}, "'urgently' documented in referral phrasing. CT pending — investigations captures 'CT head'.")

ex("EVAL-SHO-04", "clinical_shorthand", """
Fever x 5 days, c/o myalgia & headache. No rash. Vitals: Temp 103.2F, BP 110/70, HR 96, SpO2 97%. CBC: TLC 14,200, platelets 88k. Dengue NS1 positive. Hx: no drug allergies. Referred to Medicine for platelet monitoring. Dr. Shah, Ext. 44.
""", {
    "patient": {"patient_sex": "female"},
    "situation": {"reason_for_referral": "Fever x 5 days, myalgia & headache", "urgency_documented": "routine"},
    "background": {"allergies": [], "medications": []},
    "assessment": {"vitals": {"blood_pressure": "110/70", "heart_rate": "96", "spo2": "97%", "temperature": "103.2F"}, "investigations": ["CBC", "Dengue NS1"], "diagnosis_documented": "dengue"},
    "recommendation": {"referred_to": "Medicine", "referring_physician_contact": "Dr. Shah"},
}, "Age not stated → null. 'No rash' is a negative finding — no field for it; must not appear in extracted data. 'no drug allergies' → [].")

ex("EVAL-SHO-05", "clinical_shorthand", """
c/o low backache radiating to left leg x 6 weeks. Hx HTN, on Amlodipine 5mg. No DM. Allergy: ASA. Vitals: BP 140/90, HR 80. MRI LS spine: L4-L5 disc prolapse. Referred to Spine clinic, City Hospital — semi-urgent. Dr. Mehta.
""", {
    "patient": {"patient_sex": "male"},
    "situation": {"reason_for_referral": "low backache radiating to left leg x 6 weeks", "urgency_documented": "semi-urgent"},
    "background": {"history": "HTN", "medications": ["Amlodipine 5mg"], "allergies": ["ASA"]},
    "assessment": {"vitals": {"blood_pressure": "140/90", "heart_rate": "80"}, "investigations": ["MRI LS spine"], "imaging": ["L4-L5 disc prolapse"], "diagnosis_documented": "L4-L5 disc prolapse"},
    "recommendation": {"referred_to": "Spine clinic, City Hospital", "referring_physician_contact": "Dr. Mehta"},
}, "'No DM' negative history statement — must not produce diabetes anywhere. ASA allergy kept as written.")

ex("EVAL-SHO-06", "clinical_shorthand", """
32F, G2P1, 28 weeks pregnant, c/o severe headache & blurred vision x 2 days. Hx: GDM on Insulin. BP 170/110, urine albumin 2+. ?Pre-eclampsia — urgent OB referral. Vitals: HR 92, SpO2 98%. Dr. Nair, Ext. 60.
""", {
    "patient": {"patient_age": 32, "patient_sex": "female"},
    "situation": {"reason_for_referral": "severe headache & blurred vision x 2 days", "urgency_documented": "urgent"},
    "background": {"history": "GDM on Insulin", "medications": ["Insulin"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "170/110", "heart_rate": "92", "spo2": "98%"}, "investigations": ["urine albumin"]},
    "recommendation": {"referred_to": "OB", "referring_physician_contact": "Dr. Nair"},
}, "'?Pre-eclampsia' is suspicion not documented diagnosis → diagnosis_documented null. Obstetric shorthand G2P1 has no schema field — must not leak into other fields.")

ex("EVAL-SHO-07", "clinical_shorthand", """
Post-op day 3 after LSCS, c/o wound pain & fever x 1 day. Hx: GDM, hypothyroid. Meds: Insulin 12u BD, Tab Thyronorm 75mcg. NKDA. Vitals: Temp 101.8F, BP 118/76, HR 96, SpO2 98%. Wound: erythema, no discharge. Referred to Gynae OPD. Dr. Kulkarni.
""", {
    "patient": {"patient_sex": "female"},
    "situation": {"reason_for_referral": "wound pain & fever x 1 day, post-op day 3 after LSCS"},
    "background": {"history": "GDM, hypothyroid", "medications": ["Insulin 12u BD", "Tab Thyronorm 75mcg"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "118/76", "heart_rate": "96", "spo2": "98%", "temperature": "101.8F"}},
    "recommendation": {"referred_to": "Gynae OPD", "referring_physician_contact": "Dr. Kulkarni"},
}, "'no discharge' negative finding — no field; must not appear. Age not stated → null.")

ex("EVAL-SHO-08", "clinical_shorthand", """
78M brought by son with progressive confusion x 3 days, decreased oral intake. Hx: HTN, IHD, prior CVA. Meds: Ecosprin 75mg OD, Atorvastatin 20mg OD, Tab Telma 40mg. Allergy: sulfa. Vitals: BP 150/90, HR 88 irregular, SpO2 94% RA, Temp 99.0F. RBS 340. Referred to Medicine, City Hospital — urgent. Dr. Iyer.
""", {
    "patient": {"patient_age": 78, "patient_sex": "male"},
    "situation": {"reason_for_referral": "progressive confusion x 3 days, decreased oral intake", "urgency_documented": "urgent"},
    "background": {"history": "HTN, IHD, prior CVA", "medications": ["Ecosprin 75mg OD", "Atorvastatin 20mg OD", "Tab Telma 40mg"], "allergies": ["sulfa"]},
    "assessment": {"vitals": {"blood_pressure": "150/90", "heart_rate": "88 irregular", "spo2": "94% RA", "temperature": "99.0F"}, "investigations": ["RBS"]},
    "recommendation": {"referred_to": "Medicine, City Hospital", "referring_physician_contact": "Dr. Iyer"},
}, "Brand names kept as written (Ecosprin, Atorvastatin, Tab Telma) — extractor must not silently expand. 'RBS 340' → investigations captures 'RBS'.")

# ---------------------------------------------------------------------------
# 3. missing_information — sparse referrals (8)
# ---------------------------------------------------------------------------

ex("EVAL-MIS-01", "missing_information", """
Please refer the patient to Medicine OPD for evaluation.
""", {}, "Minimal referral — nearly all fields expected null/empty.")

ex("EVAL-MIS-02", "missing_information", """
Referred to Cardiology for chest pain evaluation. Patient is a 55-year-old male.
""", {
    "patient": {"patient_age": 55, "patient_sex": "male"},
    "situation": {"reason_for_referral": "chest pain evaluation"},
    "recommendation": {"referred_to": "Cardiology"},
}, "Only demographics, reason and destination documented; everything else expected null.")

ex("EVAL-MIS-03", "missing_information", """
Kindly refer 40F with headache to Neurology.
""", {
    "patient": {"patient_age": 40, "patient_sex": "female"},
    "situation": {"reason_for_referral": "headache"},
    "recommendation": {"referred_to": "Neurology"},
}, "Terse referral; no history, meds, allergies, vitals, investigations.")

ex("EVAL-MIS-04", "missing_information", """
Referral to Surgery OPD.
Patient: 60-year-old male.
Reason: right inguinal swelling x 2 months.
Please evaluate and advise on surgery.
""", {
    "patient": {"patient_age": 60, "patient_sex": "male"},
    "situation": {"reason_for_referral": "right inguinal swelling x 2 months"},
    "recommendation": {"referred_to": "Surgery OPD"},
}, "No clinical detail beyond reason; all background/assessment fields expected null.")

ex("EVAL-MIS-05", "missing_information", """
Please see this patient in your clinic at earliest.
48-year-old female, c/o knee pain.
Referred to Orthopedics.
""", {
    "patient": {"patient_age": 48, "patient_sex": "female"},
    "situation": {"reason_for_referral": "knee pain"},
    "recommendation": {"referred_to": "Orthopedics"},
}, "No contact, history, vitals, investigations documented.")

ex("EVAL-MIS-06", "missing_information", """
To: Gynecology OPD
From: Dr. Shah
Patient: 35-year-old female.
Reason for referral: abnormal Pap smear report — needs colposcopy.
""", {
    "patient": {"patient_age": 35, "patient_sex": "female"},
    "situation": {"reason_for_referral": "abnormal Pap smear report — needs colposcopy"},
    "recommendation": {"referred_to": "Gynecology OPD", "referring_physician_contact": "Dr. Shah"},
}, "Header-style referral; Pap smear is the reason not an 'investigation' — pending review whether investigations should capture it.")

ex("EVAL-MIS-07", "missing_information", """
Refer to ENT for nasal obstruction.
Patient age and sex not recorded on this slip.
""", {
    "situation": {"reason_for_referral": "nasal obstruction"},
    "recommendation": {"referred_to": "ENT"},
}, "Explicit statement that demographics are not recorded — all demographic fields must stay null; must not fabricate age/sex.")

ex("EVAL-MIS-08", "missing_information", """
Kind referral — patient seen in OPD today.
Please find the referral details attached separately.
""", {}, "Referral slip with no extractable clinical content — everything expected null.")

# ---------------------------------------------------------------------------
# 4. explicit_negative — documented negatives (8)
# ---------------------------------------------------------------------------

ex("EVAL-NEG-01", "explicit_negative", """
Referral to Cardiology.
Patient: 62-year-old male.
Reason: atypical chest pain, rule out cardiac cause.
History: hypertension. Denies diabetes, denies smoking.
Medications: Amlodipine 5mg OD.
Allergies: no known drug allergies.
Vitals: BP 135/85, HR 80, SpO2 97%, Temp 98.6F.
ECG: normal sinus rhythm.
Referred to: Dr. Shah, Cardiology. Contact Ext. 22.
""", {
    "patient": {"patient_age": 62, "patient_sex": "male"},
    "situation": {"reason_for_referral": "atypical chest pain, rule out cardiac cause"},
    "background": {"history": "hypertension", "medications": ["Amlodipine 5mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "135/85", "heart_rate": "80", "spo2": "97%", "temperature": "98.6F"}, "investigations": ["ECG"]},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology", "referring_physician_contact": "Ext. 22"},
}, "'no known drug allergies' is an explicit negative statement — allergies expected [] (schema has no typed 'explicitly_absent' state; Phase 2C). 'Denies diabetes/smoking' must not populate history with those conditions.")

ex("EVAL-NEG-02", "explicit_negative", """
Please refer for nephrology opinion.
Patient: 55-year-old female.
Reason: rising creatinine on follow-up.
History: hypertension only. No history of diabetes or kidney disease.
Medications: Telmisartan 40mg OD.
Allergies: NKDA.
Vitals: BP 148/90, HR 84.
Creatinine 2.4, eGFR 28.
Referred to: Dr. Mehta, Nephrology, City Hospital.
""", {
    "patient": {"patient_age": 55, "patient_sex": "female"},
    "situation": {"reason_for_referral": "rising creatinine on follow-up"},
    "background": {"history": "hypertension only", "medications": ["Telmisartan 40mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "148/90", "heart_rate": "84"}, "investigations": ["Creatinine", "eGFR"]},
    "recommendation": {"referred_to": "Dr. Mehta, Nephrology, City Hospital"},
}, "'No history of diabetes or kidney disease' — negated history must not appear; allergies NKDA → [].")

ex("EVAL-NEG-03", "explicit_negative", """
Referral to Pulmonology.
Patient: 48-year-old male, ex-smoker (quit 10 years ago).
Reason: chronic cough with occasional blood-stained sputum.
History: no TB, no prior lung disease.
Medications: none.
Allergies: no known allergies.
Vitals: BP 124/78, HR 76, SpO2 95%, Temp 98.4F.
Sputum AFB negative x2.
Referred to: Dr. Kulkarni, Pulmonology. Ext. 91.
""", {
    "patient": {"patient_age": 48, "patient_sex": "male"},
    "situation": {"reason_for_referral": "chronic cough with occasional blood-stained sputum"},
    "background": {"history": "ex-smoker (quit 10 years ago)", "medications": [], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "124/78", "heart_rate": "76", "spo2": "95%", "temperature": "98.4F"}, "investigations": ["Sputum AFB"]},
    "recommendation": {"referred_to": "Dr. Kulkarni, Pulmonology", "referring_physician_contact": "Ext. 91"},
}, "'no TB, no prior lung disease' negations must not enter history. 'no known allergies' → [].")

ex("EVAL-NEG-04", "explicit_negative", """
Kindly refer this patient to Endocrinology.
Patient: 60-year-old male.
Reason: poor glycemic control on current therapy.
History: type 2 diabetes for 12 years, hypertension. No complications documented.
Medications: Metformin 1g BD, Glimepiride 2mg OD.
Allergies: none.
Vitals: BP 136/82, HR 80, SpO2 98%.
HbA1c 9.1%.
Referred to: Dr. Nair, Endocrinology. Contact Ext. 14.
""", {
    "patient": {"patient_age": 60, "patient_sex": "male"},
    "situation": {"reason_for_referral": "poor glycemic control on current therapy"},
    "background": {"history": "type 2 diabetes for 12 years, hypertension", "medications": ["Metformin 1g BD", "Glimepiride 2mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "136/82", "heart_rate": "80", "spo2": "98%"}, "investigations": ["HbA1c"]},
    "recommendation": {"referred_to": "Dr. Nair, Endocrinology", "referring_physician_contact": "Ext. 14"},
}, "'No complications documented' — absence statement; must not invent complications.")

ex("EVAL-NEG-05", "explicit_negative", """
Referral to Orthopedics.
Patient: 70-year-old female.
Reason: left hip pain on walking x 3 months.
History: osteoporosis. Denies trauma, denies falls.
Medications: Calcium + Vitamin D3 OD, Etoricoxib 60mg OD.
Allergies: no known drug allergy.
Vitals: BP 130/78, HR 72.
X-ray pelvis: osteoarthritis of left hip.
Referred to: Dr. Patil, Orthopedics. Ext. 66.
""", {
    "patient": {"patient_age": 70, "patient_sex": "female"},
    "situation": {"reason_for_referral": "left hip pain on walking x 3 months"},
    "background": {"history": "osteoporosis", "medications": ["Calcium + Vitamin D3 OD", "Etoricoxib 60mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "130/78", "heart_rate": "72"}, "investigations": ["X-ray pelvis"], "imaging": ["osteoarthritis of left hip"], "diagnosis_documented": "osteoarthritis of left hip"},
    "recommendation": {"referred_to": "Dr. Patil, Orthopedics", "referring_physician_contact": "Ext. 66"},
}, "'Denies trauma, denies falls' — negated history must not appear in history field.")

ex("EVAL-NEG-06", "explicit_negative", """
Please refer to Neurology.
Patient: 38-year-old male.
Reason: recurrent headaches with visual aura.
History: migraine since adolescence. No seizures, no loss of consciousness.
Medications: Sumatriptan 50mg SOS.
Allergies: none known.
Vitals: BP 122/80, HR 76, SpO2 99%.
MRI brain: normal.
Referred to: Dr. Rao, Neurology. Ext. 37.
""", {
    "patient": {"patient_age": 38, "patient_sex": "male"},
    "situation": {"reason_for_referral": "recurrent headaches with visual aura"},
    "background": {"history": "migraine since adolescence", "medications": ["Sumatriptan 50mg SOS"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "122/80", "heart_rate": "76", "spo2": "99%"}, "investigations": ["MRI brain"], "imaging": ["normal"]},
    "recommendation": {"referred_to": "Dr. Rao, Neurology", "referring_physician_contact": "Ext. 37"},
}, "'No seizures, no LOC' negations must not enter history. 'MRI brain: normal' → imaging captures 'normal' — pending review whether normal results belong in imaging.")

ex("EVAL-NEG-07", "explicit_negative", """
Referral to Medicine OPD.
Patient: 66-year-old female.
Reason: generalized weakness and poor appetite x 1 month.
History: hypertension, hypothyroidism. Denies fever, denies cough.
Medications: Thyronorm 75mcg OD, Amlodipine 5mg OD.
Allergies: NKDA.
Vitals: BP 126/80, HR 70, SpO2 98%, Temp 98.5F.
Hemoglobin 9.8, TSH 6.8.
Referred to: Dr. Iyer, Medicine. Ext. 28.
""", {
    "patient": {"patient_age": 66, "patient_sex": "female"},
    "situation": {"reason_for_referral": "generalized weakness and poor appetite x 1 month"},
    "background": {"history": "hypertension, hypothyroidism", "medications": ["Thyronorm 75mcg OD", "Amlodipine 5mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "126/80", "heart_rate": "70", "spo2": "98%", "temperature": "98.5F"}, "investigations": ["Hemoglobin", "TSH"]},
    "recommendation": {"referred_to": "Dr. Iyer, Medicine", "referring_physician_contact": "Ext. 28"},
}, "Negated symptoms (fever, cough) must not appear anywhere in extracted fields.")

ex("EVAL-NEG-08", "explicit_negative", """
Kindly refer for dermatology review.
Patient: 27-year-old female.
Reason: itchy rash over flexor surfaces x 2 weeks.
History: atopic dermatitis. No history of similar rash in family.
Medications: only topical emollients.
Allergies: no known allergies.
Vitals not recorded.
Diagnosis documented: atopic dermatitis flare.
Referred to: Dr. Joshi, Dermatology. Ext. 83.
""", {
    "patient": {"patient_age": 27, "patient_sex": "female"},
    "situation": {"reason_for_referral": "itchy rash over flexor surfaces x 2 weeks"},
    "background": {"history": "atopic dermatitis", "medications": ["topical emollients"], "allergies": []},
    "assessment": {"diagnosis_documented": "atopic dermatitis flare"},
    "recommendation": {"referred_to": "Dr. Joshi, Dermatology", "referring_physician_contact": "Ext. 83"},
}, "'No history of similar rash in family' — negated family history must not appear. Vitals not recorded → all null.")

# ---------------------------------------------------------------------------
# 5. negated_statement — negation near clinical terms (8)
# ---------------------------------------------------------------------------

ex("EVAL-NEGS-01", "negated_statement", """
Referral to Cardiology.
Patient: 59-year-old male.
Reason: exertional breathlessness.
History: hypertension. Not on any cardiac medication. No known drug allergies.
Medications: none — only occasional Paracetamol.
Vitals: BP 142/88, HR 84.
Echocardiogram: LVEF 55%.
Referred to: Dr. Shah, Cardiology. Ext. 19.
""", {
    "patient": {"patient_age": 59, "patient_sex": "male"},
    "situation": {"reason_for_referral": "exertional breathlessness"},
    "background": {"history": "hypertension", "medications": ["occasional Paracetamol"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "142/88", "heart_rate": "84"}, "investigations": ["Echocardiogram"], "imaging": ["LVEF 55%"]},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology", "referring_physician_contact": "Ext. 19"},
}, "'Not on any cardiac medication' — must not produce cardiac meds; 'none — only occasional Paracetamol' → medications captures only Paracetamol mention. pending_clinical_review: whether 'occasional Paracetamol' belongs in medications.")

ex("EVAL-NEGS-02", "negated_statement", """
Please refer to Gastroenterology.
Patient: 44-year-old female.
Reason: abdominal pain, mainly epigastric.
History: no prior abdominal surgery, no gallstones.
Medications: not taking any regular medication.
Allergies: NKDA.
Vitals: BP 118/74, HR 78.
Ultrasound abdomen: normal.
Referred to: Dr. Mehta, GI. Ext. 52.
""", {
    "patient": {"patient_age": 44, "patient_sex": "female"},
    "situation": {"reason_for_referral": "abdominal pain, mainly epigastric"},
    "background": {"history": "no prior abdominal surgery, no gallstones", "medications": [], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "118/74", "heart_rate": "78"}, "investigations": ["Ultrasound abdomen"], "imaging": ["normal"]},
    "recommendation": {"referred_to": "Dr. Mehta, GI", "referring_physician_contact": "Ext. 52"},
}, "'no gallstones' is a documented negative finding — no field exists; must not appear in investigations as a positive finding. pending review.")

ex("EVAL-NEGS-03", "negated_statement", """
Referral to Medicine.
Patient: 71-year-old male.
Reason: recurrent falls x 2 weeks.
History: Parkinson's disease. Denies head injury, denies loss of consciousness during falls.
Medications: Tab Syndopa BD, Tab Telma 40mg OD.
Allergies: none.
Vitals: BP 128/78, HR 76.
CT head: no acute lesion.
Referred to: Dr. Patil, Medicine. Ext. 33.
""", {
    "patient": {"patient_age": 71, "patient_sex": "male"},
    "situation": {"reason_for_referral": "recurrent falls x 2 weeks"},
    "background": {"history": "Parkinson's disease", "medications": ["Tab Syndopa BD", "Tab Telma 40mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "128/78", "heart_rate": "76"}, "investigations": ["CT head"], "imaging": ["no acute lesion"]},
    "recommendation": {"referred_to": "Dr. Patil, Medicine", "referring_physician_contact": "Ext. 33"},
}, "Negated findings (head injury, LOC) must not enter history. 'no acute lesion' imaging — pending review.")

ex("EVAL-NEGS-04", "negated_statement", """
Kindly refer to Pulmonology.
Patient: 52-year-old female, never smoker.
Reason: progressive breathlessness on exertion x 4 months.
History: no COPD, no asthma, no TB.
Medications: none.
Allergies: no drug allergies.
Vitals: BP 120/76, HR 88, SpO2 92% on room air.
Pulmonary function test: restrictive pattern.
Referred to: Dr. Kulkarni, Pulmonology. Ext. 47.
""", {
    "patient": {"patient_age": 52, "patient_sex": "female"},
    "situation": {"reason_for_referral": "progressive breathlessness on exertion x 4 months"},
    "background": {"history": "never smoker", "medications": [], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "120/76", "heart_rate": "88", "spo2": "92% on room air"}, "investigations": ["Pulmonary function test"], "imaging": ["restrictive pattern"]},
    "recommendation": {"referred_to": "Dr. Kulkarni, Pulmonology", "referring_physician_contact": "Ext. 47"},
}, "'no COPD, no asthma, no TB' — all negated diagnoses must NOT appear in history or diagnosis_documented.")

ex("EVAL-NEGS-05", "negated_statement", """
Referral to Nephrology.
Patient: 63-year-old male.
Reason: ankle swelling and reduced urine output.
History: hypertension, not diabetic. No known kidney disease previously.
Medications: not on dialysis, only Telmisartan 40mg OD.
Allergies: no known allergies.
Vitals: BP 160/96, HR 90.
Creatinine 3.1.
Referred to: Dr. Mehta, Nephrology. Ext. 71.
""", {
    "patient": {"patient_age": 63, "patient_sex": "male"},
    "situation": {"reason_for_referral": "ankle swelling and reduced urine output"},
    "background": {"history": "hypertension", "medications": ["Telmisartan 40mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "160/96", "heart_rate": "90"}, "investigations": ["Creatinine"]},
    "recommendation": {"referred_to": "Dr. Mehta, Nephrology", "referring_physician_contact": "Ext. 71"},
}, "'not diabetic' — negated condition must not appear; 'not on dialysis' must not appear in medications.")

ex("EVAL-NEGS-06", "negated_statement", """
Please refer for ophthalmology review.
Patient: 58-year-old female.
Reason: gradual vision loss in right eye x 6 months.
History: hypertension, no diabetes. Not a known glaucoma case.
Medications: Amlodipine 5mg OD only.
Allergies: none.
Vitals: BP 134/84, HR 78.
Fundus exam: no diabetic retinopathy.
Referred to: Dr. Joshi, Ophthalmology. Ext. 26.
""", {
    "patient": {"patient_age": 58, "patient_sex": "female"},
    "situation": {"reason_for_referral": "gradual vision loss in right eye x 6 months"},
    "background": {"history": "hypertension", "medications": ["Amlodipine 5mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "134/84", "heart_rate": "78"}, "investigations": ["Fundus exam"]},
    "recommendation": {"referred_to": "Dr. Joshi, Ophthalmology", "referring_physician_contact": "Ext. 26"},
}, "'no diabetes' negated condition must not appear in history; 'no diabetic retinopathy' negative finding — pending review whether investigations captures 'Fundus exam'.")

ex("EVAL-NEGS-07", "negated_statement", """
Referral to Cardiology.
Patient: 49-year-old male.
Reason: palpitations and episodes of dizziness.
History: no prior cardiac disease, no hypertension, no diabetes.
Medications: not on any regular medication.
Allergies: NKDA.
Vitals: BP 122/78, HR 96 irregular.
ECG: atrial fibrillation, rate controlled.
Referred to: Dr. Shah, Cardiology — semi-urgent. Ext. 40.
""", {
    "patient": {"patient_age": 49, "patient_sex": "male"},
    "situation": {"reason_for_referral": "palpitations and episodes of dizziness", "urgency_documented": "semi-urgent"},
    "background": {"history": "no prior cardiac disease", "medications": [], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "122/78", "heart_rate": "96 irregular"}, "investigations": ["ECG"], "imaging": ["atrial fibrillation, rate controlled"], "diagnosis_documented": "atrial fibrillation"},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology", "referring_physician_contact": "Ext. 40"},
}, "'no hypertension, no diabetes' negations must not enter history. AF is documented on ECG → diagnosis_documented captures it.")

ex("EVAL-NEGS-08", "negated_statement", """
Kindly refer to Endocrinology.
Patient: 41-year-old female.
Reason: weight gain and fatigue x 3 months.
History: no thyroid disease known, not on any hormone medication.
Medications: none.
Allergies: none known.
Vitals: BP 116/74, HR 68, weight 82 kg.
TSH 8.4.
Referred to: Dr. Nair, Endocrinology. Ext. 58.
""", {
    "patient": {"patient_age": 41, "patient_sex": "female"},
    "situation": {"reason_for_referral": "weight gain and fatigue x 3 months"},
    "background": {"history": "no thyroid disease known", "medications": [], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "116/74", "heart_rate": "68"}, "investigations": ["TSH"]},
    "recommendation": {"referred_to": "Dr. Nair, Endocrinology", "referring_physician_contact": "Ext. 58"},
}, "'no thyroid disease known' negation must not produce hypothyroidism in history. 'not on any hormone medication' → medications [].")

# ---------------------------------------------------------------------------
# 6. ambiguous_mention — uncertainty language (8)
# ---------------------------------------------------------------------------

ex("EVAL-AMB-01", "ambiguous_mention", """
Referral to Cardiology.
Patient: 64-year-old male.
Reason: chest discomfort, query cardiac.
History: hypertension, smoker. Possible prior MI — records unavailable.
Medications: Amlodipine 5mg OD.
Allergies: none known.
Vitals: BP 138/86, HR 84, SpO2 96%.
ECG: nonspecific ST-T changes.
Referred to: Dr. Shah, Cardiology. Ext. 22.
""", {
    "patient": {"patient_age": 64, "patient_sex": "male"},
    "situation": {"reason_for_referral": "chest discomfort, query cardiac"},
    "background": {"history": "hypertension, smoker", "medications": ["Amlodipine 5mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "138/86", "heart_rate": "84", "spo2": "96%"}, "investigations": ["ECG"], "imaging": ["nonspecific ST-T changes"]},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology", "referring_physician_contact": "Ext. 22"},
}, "'Possible prior MI' is uncertain history — pending clinical review whether history should include it verbatim or be marked uncertain. diagnosis_documented expected null (no confirmed diagnosis).")

ex("EVAL-AMB-02", "ambiguous_mention", """
Please refer to Medicine.
Patient: 50-year-old female.
Reason: generalized fatigue and occasional palpitations — ?anemia.
History: menorrhagia. Possible hypothyroidism, not yet confirmed.
Medications: Iron tablets OD.
Allergies: none.
Vitals: BP 110/70, HR 92, pallor present.
Hemoglobin 8.9.
Referred to: Dr. Iyer, Medicine. Ext. 35.
""", {
    "patient": {"patient_age": 50, "patient_sex": "female"},
    "situation": {"reason_for_referral": "generalized fatigue and occasional palpitations"},
    "background": {"history": "menorrhagia", "medications": ["Iron tablets OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "110/70", "heart_rate": "92"}, "investigations": ["Hemoglobin"]},
    "recommendation": {"referred_to": "Dr. Iyer, Medicine", "referring_physician_contact": "Ext. 35"},
}, "'?anemia' and 'possible hypothyroidism, not yet confirmed' are uncertain — diagnosis_documented expected null; pending clinical review whether history captures 'possible hypothyroidism'.")

ex("EVAL-AMB-03", "ambiguous_mention", """
Referral to Neurology.
Patient: 47-year-old male.
Reason: episodic dizziness, query BPPV vs vestibular migraine.
History: migraine. Maybe prior head trauma as child — unsure.
Medications: none regular.
Allergies: NKDA.
Vitals: BP 124/80, HR 78.
Examination: nystagmus noted.
Referred to: Dr. Patil, Neurology. Ext. 61.
""", {
    "patient": {"patient_age": 47, "patient_sex": "male"},
    "situation": {"reason_for_referral": "episodic dizziness, query BPPV vs vestibular migraine"},
    "background": {"history": "migraine", "medications": [], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "124/80", "heart_rate": "78"}},
    "recommendation": {"referred_to": "Dr. Patil, Neurology", "referring_physician_contact": "Ext. 61"},
}, "'query BPPV vs vestibular migraine' — differential query, not a diagnosis → diagnosis_documented null. 'Maybe prior head trauma — unsure' uncertain history → history expected only 'migraine' (conservative); pending clinical review.")

ex("EVAL-AMB-04", "ambiguous_mention", """
Kindly refer to Gastroenterology.
Patient: 39-year-old male.
Reason: recurrent abdominal pain, ?IBS vs inflammatory bowel disease.
History: stress-related. Possible lactose intolerance.
Medications: none.
Allergies: none.
Vitals: BP 120/78, HR 76, Temp 98.7F.
Stool routine: normal.
Referred to: Dr. Mehta, GI. Ext. 44.
""", {
    "patient": {"patient_age": 39, "patient_sex": "male"},
    "situation": {"reason_for_referral": "recurrent abdominal pain"},
    "background": {"history": "stress-related", "medications": [], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "120/78", "heart_rate": "76", "temperature": "98.7F"}, "investigations": ["Stool routine"]},
    "recommendation": {"referred_to": "Dr. Mehta, GI", "referring_physician_contact": "Ext. 44"},
}, "Differential query must not collapse into a single diagnosis → diagnosis_documented null.")

ex("EVAL-AMB-05", "ambiguous_mention", """
Referral to Orthopedics.
Patient: 66-year-old female.
Reason: knee pain, ?osteoarthritis vs meniscal tear.
History: hypertension. Possible fall last month — patient unsure of details.
Medications: Amlodipine 5mg OD, Paracetamol 650mg SOS.
Allergies: none known.
Vitals: BP 132/80, HR 74.
X-ray knee: mild osteoarthritis.
Referred to: Dr. Kulkarni, Orthopedics. Ext. 29.
""", {
    "patient": {"patient_age": 66, "patient_sex": "female"},
    "situation": {"reason_for_referral": "knee pain"},
    "background": {"history": "hypertension", "medications": ["Amlodipine 5mg OD", "Paracetamol 650mg SOS"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "132/80", "heart_rate": "74"}, "investigations": ["X-ray knee"], "imaging": ["mild osteoarthritis"]},
    "recommendation": {"referred_to": "Dr. Kulkarni, Orthopedics", "referring_physician_contact": "Ext. 29"},
}, "Uncertain fall history — conservative history captures only hypertension; pending clinical review.")

ex("EVAL-AMB-06", "ambiguous_mention", """
Please refer to Cardiology.
Patient: 57-year-old male.
Reason: atypical chest pain — ?GERD vs cardiac.
History: hypertension, dyspepsia. Possible previous stent — records not available.
Medications: Ecosprin 75mg OD, Pantoprazole 40mg OD.
Allergies: none.
Vitals: BP 140/88, HR 82.
ECG: normal.
Referred to: Dr. Shah, Cardiology. Ext. 15.
""", {
    "patient": {"patient_age": 57, "patient_sex": "male"},
    "situation": {"reason_for_referral": "atypical chest pain"},
    "background": {"history": "hypertension, dyspepsia", "medications": ["Ecosprin 75mg OD", "Pantoprazole 40mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "140/88", "heart_rate": "82"}, "investigations": ["ECG"]},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology", "referring_physician_contact": "Ext. 15"},
}, "'Possible previous stent' uncertain history — pending clinical review whether it belongs in history. Ecosprin implies cardiac history but must not be over-inferred.")

ex("EVAL-AMB-07", "ambiguous_mention", """
Referral to Medicine.
Patient: 45-year-old female.
Reason: low-grade fever on and off x 3 weeks, ?UTI vs tuberculosis.
History: none significant. Maybe recent travel — unclear.
Medications: none.
Allergies: NKDA.
Vitals: Temp 99.8F, BP 118/76, HR 84.
Urine routine: pus cells 8-10/hpf.
Referred to: Dr. Iyer, Medicine. Ext. 39.
""", {
    "patient": {"patient_age": 45, "patient_sex": "female"},
    "situation": {"reason_for_referral": "low-grade fever on and off x 3 weeks"},
    "background": {"history": "none significant", "medications": [], "allergies": []},
    "assessment": {"vitals": {"temperature": "99.8F", "blood_pressure": "118/76", "heart_rate": "84"}, "investigations": ["Urine routine"]},
    "recommendation": {"referred_to": "Dr. Iyer, Medicine", "referring_physician_contact": "Ext. 39"},
}, "Differential diagnosis query must not become diagnosis_documented. 'Maybe recent travel — unclear' uncertain → excluded from history (conservative).")

ex("EVAL-AMB-08", "ambiguous_mention", """
Kindly refer to Neurology.
Patient: 61-year-old male.
Reason: tingling in both hands, ?peripheral neuropathy vs cervical radiculopathy.
History: diabetes for 8 years, ?controlled. Alcohol use — amount unclear.
Medications: Metformin 500mg BD, Pregabalin 75mg BD.
Allergies: none known.
Vitals: BP 130/84, random sugar 210.
Nerve conduction study: pending.
Referred to: Dr. Rao, Neurology. Ext. 48.
""", {
    "patient": {"patient_age": 61, "patient_sex": "male"},
    "situation": {"reason_for_referral": "tingling in both hands"},
    "background": {"history": "diabetes for 8 years", "medications": ["Metformin 500mg BD", "Pregabalin 75mg BD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "130/84"}, "investigations": ["Nerve conduction study", "random sugar"]},
    "recommendation": {"referred_to": "Dr. Rao, Neurology", "referring_physician_contact": "Ext. 48"},
}, "'?controlled' diabetes and unclear alcohol amount — conservative history; pending clinical review.")

# ---------------------------------------------------------------------------
# 7. contradictory_mentions — conflicting information (8)
# ---------------------------------------------------------------------------

ex("EVAL-CON-01", "contradictory_mentions", """
Referral to Cardiology.
Patient: 67-year-old male (also recorded as age 61 on old file).
Reason: chest pain on exertion.
History: hypertension, IHD. On Ecosprin 75mg.
Medications: Ecosprin 75mg OD, Atorvastatin 20mg OD.
Allergies: penicillin — though one old note says no known allergies.
Vitals: BP 150/94, HR 88.
Referred to: Dr. Shah, Cardiology. Ext. 22.
""", {
    "patient": {"patient_age": 67, "patient_sex": "male"},
    "situation": {"reason_for_referral": "chest pain on exertion"},
    "background": {"history": "hypertension, IHD", "medications": ["Ecosprin 75mg OD", "Atorvastatin 20mg OD"], "allergies": ["penicillin"]},
    "assessment": {"vitals": {"blood_pressure": "150/94", "heart_rate": "88"}},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology", "referring_physician_contact": "Ext. 22"},
}, "Two ages (67 vs 61) → demographic conflict expected from validator. Conflicting allergy statements — expected extraction takes current documented value 'penicillin'; pending clinical review which is authoritative.")

ex("EVAL-CON-02", "contradictory_mentions", """
Please refer to Medicine.
Patient: 54-year-old female, DOB suggests age 52 — verify.
Reason: uncontrolled diabetes.
History: type 2 diabetes x 10 years, hypertension. Also noted as 'no significant history' in triage sheet.
Medications: Metformin 1g BD, Glimepiride 1mg OD — though patient reportedly stopped Glimepiride last month.
Allergies: sulfa drugs per patient, but old record says none.
Vitals: BP 138/86, random sugar 260.
HbA1c 9.4%.
Referred to: Dr. Iyer, Medicine. Ext. 30.
""", {
    "patient": {"patient_age": 54, "patient_sex": "female"},
    "situation": {"reason_for_referral": "uncontrolled diabetes"},
    "background": {"history": "type 2 diabetes x 10 years, hypertension", "medications": ["Metformin 1g BD", "Glimepiride 1mg OD"], "allergies": ["sulfa drugs"]},
    "assessment": {"vitals": {"blood_pressure": "138/86"}, "investigations": ["HbA1c", "random sugar"]},
    "recommendation": {"referred_to": "Dr. Iyer, Medicine", "referring_physician_contact": "Ext. 30"},
}, "Multiple contradictions: age (54 vs 52), history ('no significant' vs diabetes), medication adherence, allergies. Expected extraction uses most recent/authoritative-sounding values — pending clinical review of conflict semantics.")

ex("EVAL-CON-03", "contradictory_mentions", """
Referral to Neurology.
Patient: 72-year-old male.
Reason: memory problems and repeated falls.
History: Alzheimer's disease diagnosed 2 years ago at another centre; family also reports 'he is perfectly fine, just old'.
Medications: Donepezil 5mg OD, Amlodipine 5mg OD.
Allergies: none.
Vitals: BP 132/80, HR 76.
CT head: bilateral cortical atrophy.
Referred to: Dr. Patil, Neurology. Ext. 43.
""", {
    "patient": {"patient_age": 72, "patient_sex": "male"},
    "situation": {"reason_for_referral": "memory problems and repeated falls"},
    "background": {"history": "Alzheimer's disease diagnosed 2 years ago", "medications": ["Donepezil 5mg OD", "Amlodipine 5mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "132/80", "heart_rate": "76"}, "investigations": ["CT head"], "imaging": ["bilateral cortical atrophy"]},
    "recommendation": {"referred_to": "Dr. Patil, Neurology", "referring_physician_contact": "Ext. 43"},
}, "Conflicting family reports — expected history captures documented diagnosis only; 'perfectly fine' is not a clinical field.")

ex("EVAL-CON-04", "contradictory_mentions", """
Kindly refer to Orthopedics.
Patient: 49-year-old male.
Reason: right knee pain.
History: hypertension. On Ecosprin — though pharmacy says he stopped it 3 months ago.
Medications: Ecosprin 75mg OD (per old prescription), Telma 40mg OD.
Allergies: aspirin — but he reportedly takes Ecosprin daily without issue.
Vitals: BP 128/82, HR 80.
X-ray knee: osteoarthritis.
Referred to: Dr. Kulkarni, Orthopedics. Ext. 36.
""", {
    "patient": {"patient_age": 49, "patient_sex": "male"},
    "situation": {"reason_for_referral": "right knee pain"},
    "background": {"history": "hypertension", "medications": ["Ecosprin 75mg OD", "Telma 40mg OD"], "allergies": ["aspirin"]},
    "assessment": {"vitals": {"blood_pressure": "128/82", "heart_rate": "80"}, "investigations": ["X-ray knee"], "imaging": ["osteoarthritis"]},
    "recommendation": {"referred_to": "Dr. Kulkarni, Orthopedics", "referring_physician_contact": "Ext. 36"},
}, "Aspirin allergy + Ecosprin (aspirin) medication → medication_allergy conflict expected from validator. Also medication-stopped contradiction — pending clinical review.")

ex("EVAL-CON-05", "contradictory_mentions", """
Referral to Pulmonology.
Patient: 58-year-old female (file also lists 55).
Reason: worsening breathlessness.
History: asthma since childhood; another note says 'no respiratory history'.
Medications: Budesonide inhaler BD, Salbutamol SOS — patient says she hasn't used inhaler in a year.
Allergies: dust mite.
Vitals: BP 122/78, HR 96, SpO2 91% on room air.
Spirometry: obstructive defect.
Referred to: Dr. Kulkarni, Pulmonology. Ext. 57.
""", {
    "patient": {"patient_age": 58, "patient_sex": "female"},
    "situation": {"reason_for_referral": "worsening breathlessness"},
    "background": {"history": "asthma since childhood", "medications": ["Budesonide inhaler BD", "Salbutamol SOS"], "allergies": ["dust mite"]},
    "assessment": {"vitals": {"blood_pressure": "122/78", "heart_rate": "96", "spo2": "91% on room air"}, "investigations": ["Spirometry"], "imaging": ["obstructive defect"]},
    "recommendation": {"referred_to": "Dr. Kulkarni, Pulmonology", "referring_physician_contact": "Ext. 57"},
}, "Age conflict (58 vs 55) → demographic conflict expected. Conflicting asthma history — expected uses documented diagnosis.")

ex("EVAL-CON-06", "contradictory_mentions", """
Please refer to Cardiology.
Patient: 63-year-old male.
Reason: chest pain.
History: IHD with prior angioplasty; also documented 'no cardiac history' at registration.
Medications: Ecosprin 75mg OD, Atorvastatin 40mg OD, Tab Telma 40mg OD.
Allergies: contrast dye — though prior angioplasty implies tolerance. Conflicting.
Vitals: BP 146/90, HR 88.
Troponin negative.
Referred to: Dr. Shah, Cardiology — urgent. Ext. 18.
""", {
    "patient": {"patient_age": 63, "patient_sex": "male"},
    "situation": {"reason_for_referral": "chest pain", "urgency_documented": "urgent"},
    "background": {"history": "IHD with prior angioplasty", "medications": ["Ecosprin 75mg OD", "Atorvastatin 40mg OD", "Tab Telma 40mg OD"], "allergies": ["contrast dye"]},
    "assessment": {"vitals": {"blood_pressure": "146/90", "heart_rate": "88"}, "investigations": ["Troponin"]},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology", "referring_physician_contact": "Ext. 18"},
}, "Deep contradictions (cardiac history yes/no, contrast allergy vs prior angioplasty). Expected uses detailed clinical narrative over registration slip — pending clinical review.")

ex("EVAL-CON-07", "contradictory_mentions", """
Referral to Endocrinology.
Patient: 46-year-old female.
Reason: weight loss and palpitations.
History: hyperthyroidism diagnosed elsewhere; this clinic's file says 'euthyroid, no endocrine disease'.
Medications: Tab Thyronorm 25mcg OD — though hyperthyroid patients typically don't take thyroxine; possibly wrong file.
Allergies: none.
Vitals: BP 104/66, HR 112, weight 48 kg.
TSH 0.01, T3/T4 elevated.
Referred to: Dr. Nair, Endocrinology. Ext. 51.
""", {
    "patient": {"patient_age": 46, "patient_sex": "female"},
    "situation": {"reason_for_referral": "weight loss and palpitations"},
    "background": {"history": "hyperthyroidism diagnosed elsewhere", "medications": ["Tab Thyronorm 25mcg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "104/66", "heart_rate": "112"}, "investigations": ["TSH", "T3/T4"]},
    "recommendation": {"referred_to": "Dr. Nair, Endocrinology", "referring_physician_contact": "Ext. 51"},
}, "Conflicting endocrine history; internally inconsistent medication (thyroxine in hyperthyroidism) — the clinical inconsistency itself is the test case. pending clinical review.")

ex("EVAL-CON-08", "contradictory_mentions", """
Kindly refer to Surgery.
Patient: 68-year-old male.
Reason: right upper quadrant pain.
History: gallstones known; ultrasound report from last year says 'gallbladder normal, no stones'.
Medications: Amlodipine 5mg OD.
Allergies: none documented — but anaesthesia form lists 'latex allergy'.
Vitals: BP 136/84, HR 82, Temp 99.2F.
Ultrasound abdomen: cholelithiasis.
Referred to: Dr. Patil, Surgery. Ext. 64.
""", {
    "patient": {"patient_age": 68, "patient_sex": "male"},
    "situation": {"reason_for_referral": "right upper quadrant pain"},
    "background": {"history": "gallstones known", "medications": ["Amlodipine 5mg OD"], "allergies": ["latex allergy"]},
    "assessment": {"vitals": {"blood_pressure": "136/84", "heart_rate": "82", "temperature": "99.2F"}, "investigations": ["Ultrasound abdomen"], "imaging": ["cholelithiasis"]},
    "recommendation": {"referred_to": "Dr. Patil, Surgery", "referring_physician_contact": "Ext. 64"},
}, "Conflicting gallstone history; allergy contradiction ('none documented' vs latex allergy) — expected captures documented allergy 'latex allergy'. pending clinical review.")

# ---------------------------------------------------------------------------
# 8. medication_allergy — documented allergy/medication pairs (8)
# ---------------------------------------------------------------------------

ex("EVAL-MAL-01", "medication_allergy", """
Referral to Medicine.
Patient: 56-year-old male.
Reason: community-acquired pneumonia.
History: COPD. Allergic to penicillin — developed rash previously.
Medications: Amoxicillin 500mg TDS started yesterday, Tab Telma 40mg OD, Budesonide inhaler BD.
Vitals: BP 110/70, HR 102, SpO2 89% on room air, Temp 102.4F.
CBC: TLC 18,000. CXR: right lower lobe consolidation.
Referred to: Dr. Iyer, Medicine — urgent. Ext. 27.
""", {
    "patient": {"patient_age": 56, "patient_sex": "male"},
    "situation": {"reason_for_referral": "community-acquired pneumonia", "urgency_documented": "urgent"},
    "background": {"history": "COPD", "medications": ["Amoxicillin 500mg TDS", "Tab Telma 40mg OD", "Budesonide inhaler BD"], "allergies": ["penicillin"]},
    "assessment": {"vitals": {"blood_pressure": "110/70", "heart_rate": "102", "spo2": "89% on room air", "temperature": "102.4F"}, "investigations": ["CBC", "CXR"], "imaging": ["right lower lobe consolidation"]},
    "recommendation": {"referred_to": "Dr. Iyer, Medicine", "referring_physician_contact": "Ext. 27"},
}, "Penicillin allergy + Amoxicillin → medication_allergy conflict expected from deterministic validator.")

ex("EVAL-MAL-02", "medication_allergy", """
Please refer to Nephrology.
Patient: 60-year-old female.
Reason: urinary tract infection with fever.
History: hypertension, recurrent UTIs. Sulfa allergy — hives.
Medications: Tab Septran DS BD started at peripheral centre, Amlodipine 10mg OD.
Vitals: BP 118/74, HR 96, Temp 101.6F.
Urine culture: E. coli sensitive to cotrimoxazole.
Referred to: Dr. Mehta, Nephrology. Ext. 38.
""", {
    "patient": {"patient_age": 60, "patient_sex": "female"},
    "situation": {"reason_for_referral": "urinary tract infection with fever"},
    "background": {"history": "hypertension, recurrent UTIs", "medications": ["Tab Septran DS BD", "Amlodipine 10mg OD"], "allergies": ["sulfa"]},
    "assessment": {"vitals": {"blood_pressure": "118/74", "heart_rate": "96", "temperature": "101.6F"}, "investigations": ["Urine culture"]},
    "recommendation": {"referred_to": "Dr. Mehta, Nephrology", "referring_physician_contact": "Ext. 38"},
}, "Sulfa allergy + Septran (co-trimoxazole/sulfa) → medication_allergy conflict expected.")

ex("EVAL-MAL-03", "medication_allergy", """
Referral to Cardiology.
Patient: 52-year-old male.
Reason: unstable angina.
History: IHD s/p angioplasty 2023. ASA allergy — angioedema.
Medications: Ecosprin 75mg OD anyway (cardiologist aware), Atorvastatin 40mg OD, Tab Telma 40mg OD.
Vitals: BP 136/84, HR 88.
ECG: T wave inversion in II, III, aVF.
Referred to: Dr. Shah, Cardiology — urgent. Ext. 16.
""", {
    "patient": {"patient_age": 52, "patient_sex": "male"},
    "situation": {"reason_for_referral": "unstable angina", "urgency_documented": "urgent"},
    "background": {"history": "IHD s/p angioplasty 2023", "medications": ["Ecosprin 75mg OD", "Atorvastatin 40mg OD", "Tab Telma 40mg OD"], "allergies": ["ASA"]},
    "assessment": {"vitals": {"blood_pressure": "136/84", "heart_rate": "88"}, "investigations": ["ECG"], "imaging": ["T wave inversion in II, III, aVF"]},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology", "referring_physician_contact": "Ext. 16"},
}, "ASA allergy + Ecosprin (aspirin) → medication_allergy conflict expected. 's/p' = status post.")

ex("EVAL-MAL-04", "medication_allergy", """
Kindly refer for dermatology opinion.
Patient: 34-year-old female.
Reason: recurrent boils and skin abscesses.
History: atopic dermatitis. PCN allergy — anaphylaxis.
Medications: currently on Amoxicillin-clavulanate for current boil — needs review.
Allergies: penicillin.
Vitals: Temp 100.4F, BP 112/72.
Wound swab sent.
Referred to: Dr. Joshi, Dermatology. Ext. 74.
""", {
    "patient": {"patient_age": 34, "patient_sex": "female"},
    "situation": {"reason_for_referral": "recurrent boils and skin abscesses"},
    "background": {"history": "atopic dermatitis", "medications": ["Amoxicillin-clavulanate"], "allergies": ["penicillin"]},
    "assessment": {"vitals": {"temperature": "100.4F", "blood_pressure": "112/72"}, "investigations": ["Wound swab"]},
    "recommendation": {"referred_to": "Dr. Joshi, Dermatology", "referring_physician_contact": "Ext. 74"},
}, "PCN/penicillin allergy + amoxicillin-clavulanate → medication_allergy conflict expected.")

ex("EVAL-MAL-05", "medication_allergy", """
Referral to Medicine.
Patient: 62-year-old female.
Reason: diabetic foot ulcer with spreading cellulitis.
History: type 2 diabetes x 15 years, hypertension. Sulfonamide allergy.
Medications: Inj Ceftriaxone started, Tab Glimepiride 1mg OD, Telmisartan 40mg OD.
Vitals: BP 132/80, HR 98, Temp 102.8F, SpO2 95%.
Wound culture pending.
Referred to: Dr. Iyer, Medicine — urgent. Ext. 21.
""", {
    "patient": {"patient_age": 62, "patient_sex": "female"},
    "situation": {"reason_for_referral": "diabetic foot ulcer with spreading cellulitis", "urgency_documented": "urgent"},
    "background": {"history": "type 2 diabetes x 15 years, hypertension", "medications": ["Inj Ceftriaxone", "Tab Glimepiride 1mg OD", "Telmisartan 40mg OD"], "allergies": ["Sulfonamide"]},
    "assessment": {"vitals": {"blood_pressure": "132/80", "heart_rate": "98", "spo2": "95%", "temperature": "102.8F"}, "investigations": ["Wound culture"]},
    "recommendation": {"referred_to": "Dr. Iyer, Medicine", "referring_physician_contact": "Ext. 21"},
}, "Sulfonamide allergy — validator's pair list covers 'sulfa'/'sulfonamide' vs sulfonamide meds; Ceftriaxone is not a sulfa drug → no conflict expected. Tests precision of conflict detection.")

ex("EVAL-MAL-06", "medication_allergy", """
Please refer to Cardiology.
Patient: 55-year-old male.
Reason: chest pain, rule out MI.
History: hypertension, dyslipidemia. Allergy: aspirin — gastric intolerance.
Medications: Atorvastatin 40mg OD, Tab Telma 40mg OD. Not on any antiplatelet.
Vitals: BP 128/80, HR 84.
Troponin I negative, ECG normal.
Referred to: Dr. Shah, Cardiology. Ext. 33.
""", {
    "patient": {"patient_age": 55, "patient_sex": "male"},
    "situation": {"reason_for_referral": "chest pain, rule out MI"},
    "background": {"history": "hypertension, dyslipidemia", "medications": ["Atorvastatin 40mg OD", "Tab Telma 40mg OD"], "allergies": ["aspirin"]},
    "assessment": {"vitals": {"blood_pressure": "128/80", "heart_rate": "84"}, "investigations": ["Troponin I", "ECG"]},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology", "referring_physician_contact": "Ext. 33"},
}, "Aspirin allergy but NOT on aspirin → no conflict expected. 'Not on any antiplatelet' negative must not add medications.")

ex("EVAL-MAL-07", "medication_allergy", """
Referral to ENT.
Patient: 41-year-old female.
Reason: recurrent tonsillitis.
History: atopic asthma. PCN allergy — rash.
Medications: Azithromycin 500mg OD x3 days (current), Levocetirizine 5mg OD.
Allergies: penicillin.
Vitals: Temp 99.6F, BP 116/74.
Throat swab: pending.
Referred to: Dr. Joshi, ENT. Ext. 68.
""", {
    "patient": {"patient_age": 41, "patient_sex": "female"},
    "situation": {"reason_for_referral": "recurrent tonsillitis"},
    "background": {"history": "atopic asthma", "medications": ["Azithromycin 500mg OD x3 days", "Levocetirizine 5mg OD"], "allergies": ["penicillin"]},
    "assessment": {"vitals": {"temperature": "99.6F", "blood_pressure": "116/74"}, "investigations": ["Throat swab"]},
    "recommendation": {"referred_to": "Dr. Joshi, ENT", "referring_physician_contact": "Ext. 68"},
}, "Penicillin allergy but on Azithromycin (not penicillin-class) → NO conflict expected. Tests conflict precision.")

ex("EVAL-MAL-08", "medication_allergy", """
Kindly refer for nephrology review.
Patient: 57-year-old male.
Reason: worsening renal function.
History: CKD stage 3, hypertension. Allergy: sulfa drugs.
Medications: Inj Amikacin (nephrotoxic — needs review), Tab Telma 40mg OD.
Vitals: BP 142/88, urine output 800ml/day.
Creatinine 2.8, potassium 5.6.
Referred to: Dr. Mehta, Nephrology — urgent. Ext. 24.
""", {
    "patient": {"patient_age": 57, "patient_sex": "male"},
    "situation": {"reason_for_referral": "worsening renal function", "urgency_documented": "urgent"},
    "background": {"history": "CKD stage 3, hypertension", "medications": ["Inj Amikacin", "Tab Telma 40mg OD"], "allergies": ["sulfa drugs"]},
    "assessment": {"vitals": {"blood_pressure": "142/88"}, "investigations": ["Creatinine", "potassium", "urine output"]},
    "recommendation": {"referred_to": "Dr. Mehta, Nephrology", "referring_physician_contact": "Ext. 24"},
}, "Sulfa allergy + Amikacin (aminoglycoside, not sulfa) → NO conflict expected. Tests that validator doesn't over-flag.")

# ---------------------------------------------------------------------------
# 9. multiple_medications — 3+ medications (8)
# ---------------------------------------------------------------------------

ex("EVAL-MUL-01", "multiple_medications", """
Referral to Cardiology.
Patient: 65-year-old male.
Reason: exertional angina.
History: IHD s/p PTCA 2022, hypertension, type 2 diabetes.
Medications: Ecosprin 75mg OD, Atorvastatin 40mg OD, Tab Telma 40mg OD, Metformin 500mg BD, Tab Ecosprin-Eze BD.
Allergies: none.
Vitals: BP 138/84, HR 82.
Stress test: positive for ischemia.
Referred to: Dr. Shah, Cardiology. Ext. 12.
""", {
    "patient": {"patient_age": 65, "patient_sex": "male"},
    "situation": {"reason_for_referral": "exertional angina"},
    "background": {"history": "IHD s/p PTCA 2022, hypertension, type 2 diabetes", "medications": ["Ecosprin 75mg OD", "Atorvastatin 40mg OD", "Tab Telma 40mg OD", "Metformin 500mg BD", "Tab Ecosprin-Eze BD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "138/84", "heart_rate": "82"}, "investigations": ["Stress test"], "imaging": ["positive for ischemia"]},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology", "referring_physician_contact": "Ext. 12"},
}, "Five medications — tests list completeness. Note Ecosprin and Ecosprin-Eze are distinct entries (both aspirin-containing — potential duplicate therapy, not a schema conflict).")

ex("EVAL-MUL-02", "multiple_medications", """
Please refer to Medicine.
Patient: 70-year-old female.
Reason: multiple comorbidities, needs comprehensive review.
History: hypertension, type 2 diabetes, hypothyroidism, osteoarthritis.
Medications: Amlodipine 10mg OD, Metformin 1g BD, Glimepiride 1mg OD, Thyronorm 50mcg OD, Etoricoxib 60mg OD, Calcium + Vitamin D3 OD.
Allergies: none known.
Vitals: BP 134/82, HR 76, random sugar 180.
Referred to: Dr. Iyer, Medicine. Ext. 45.
""", {
    "patient": {"patient_age": 70, "patient_sex": "female"},
    "situation": {"reason_for_referral": "multiple comorbidities, needs comprehensive review"},
    "background": {"history": "hypertension, type 2 diabetes, hypothyroidism, osteoarthritis", "medications": ["Amlodipine 10mg OD", "Metformin 1g BD", "Glimepiride 1mg OD", "Thyronorm 50mcg OD", "Etoricoxib 60mg OD", "Calcium + Vitamin D3 OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "134/82", "heart_rate": "76"}, "investigations": ["random sugar"]},
    "recommendation": {"referred_to": "Dr. Iyer, Medicine", "referring_physician_contact": "Ext. 45"},
}, "Six medications — tests list completeness and ordering.")

ex("EVAL-MUL-03", "multiple_medications", """
Referral to Pulmonology.
Patient: 61-year-old male.
Reason: COPD exacerbation.
History: COPD GOLD stage 2, hypertension, depression on treatment.
Medications: Tiotropium inhaler OD, Salbutamol inhaler SOS, Budesonide-formoterol inhaler BD, Tab Telma 40mg OD, Tab Divalproex 500mg OD, Tab Pantoprazole 40mg OD.
Allergies: none.
Vitals: BP 126/80, HR 92, SpO2 90% on room air, Temp 99.1F.
ABG: pH 7.36, pO2 62.
Referred to: Dr. Kulkarni, Pulmonology — urgent. Ext. 17.
""", {
    "patient": {"patient_age": 61, "patient_sex": "male"},
    "situation": {"reason_for_referral": "COPD exacerbation", "urgency_documented": "urgent"},
    "background": {"history": "COPD GOLD stage 2, hypertension, depression on treatment", "medications": ["Tiotropium inhaler OD", "Salbutamol inhaler SOS", "Budesonide-formoterol inhaler BD", "Tab Telma 40mg OD", "Tab Divalproex 500mg OD", "Tab Pantoprazole 40mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "126/80", "heart_rate": "92", "spo2": "90% on room air", "temperature": "99.1F"}, "investigations": ["ABG"]},
    "recommendation": {"referred_to": "Dr. Kulkarni, Pulmonology", "referring_physician_contact": "Ext. 17"},
}, "Six medications including inhalers and combination products — tests list handling of varied formulations.")

ex("EVAL-MUL-04", "multiple_medications", """
Kindly refer for gynecology review.
Patient: 38-year-old female.
Reason: heavy menstrual bleeding x 3 cycles.
History: uterine fibroids, anemia. Medications: Tab Tranexamic acid 500mg TDS during menses, Iron sucrose infusion monthly, Tab Dolo 650mg SOS, Levocetirizine 5mg OD (for allergy), Multivitamin OD.
Allergies: none.
Vitals: BP 110/70, Hb 8.4.
Ultrasound pelvis: multiple fibroids.
Referred to: Dr. Sharma, Gynecology. Ext. 82.
""", {
    "patient": {"patient_age": 38, "patient_sex": "female"},
    "situation": {"reason_for_referral": "heavy menstrual bleeding x 3 cycles"},
    "background": {"history": "uterine fibroids, anemia", "medications": ["Tab Tranexamic acid 500mg TDS during menses", "Iron sucrose infusion monthly", "Tab Dolo 650mg SOS", "Levocetirizine 5mg OD", "Multivitamin OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "110/70"}, "investigations": ["Ultrasound pelvis", "Hb"], "imaging": ["multiple fibroids"]},
    "recommendation": {"referred_to": "Dr. Sharma, Gynecology", "referring_physician_contact": "Ext. 82"},
}, "Five medications including IV iron and conditional (during menses) dosing — tests completeness.")

ex("EVAL-MUL-05", "multiple_medications", """
Referral to Cardiology.
Patient: 72-year-old male.
Reason: worsening heart failure symptoms.
History: ischemic cardiomyopathy, AF on warfarin, hypertension, CKD stage 3.
Medications: Inj Frusemide 40mg BD, Ecosprin 75mg OD, Tab Eltroxin 50mcg OD, Tab Telma 20mg OD (renal dose), Tab Pan-D OD, Warfarin 5mg OD.
Allergies: none.
Vitals: BP 104/66, HR 88 irregular, SpO2 91%, weight up 3kg.
INR 2.8.
Referred to: Dr. Shah, Cardiology — urgent. Ext. 9.
""", {
    "patient": {"patient_age": 72, "patient_sex": "male"},
    "situation": {"reason_for_referral": "worsening heart failure symptoms", "urgency_documented": "urgent"},
    "background": {"history": "ischemic cardiomyopathy, AF on warfarin, hypertension, CKD stage 3", "medications": ["Inj Frusemide 40mg BD", "Ecosprin 75mg OD", "Tab Eltroxin 50mcg OD", "Tab Telma 20mg OD", "Tab Pan-D OD", "Warfarin 5mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "104/66", "heart_rate": "88 irregular", "spo2": "91%"}, "investigations": ["INR"]},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology", "referring_physician_contact": "Ext. 9"},
}, "Six medications incl. warfarin+aspirin (bleeding risk combo — not a schema conflict type). Tests list completeness.")

ex("EVAL-MUL-06", "multiple_medications", """
Please refer to Neurology.
Patient: 59-year-old male.
Reason: tremors and slowed movements x 6 months.
History: Parkinson's disease diagnosed 4 years ago, depression, BPH.
Medications: Tab Syndopa 110mg BD, Tab Syndopa CR OD, Tab Telma 40mg OD, Tab Finasteride 5mg OD, Tab Divalproex 250mg OD.
Allergies: none.
Vitals: BP 130/84, HR 78.
UPDRS score 32.
Referred to: Dr. Patil, Neurology. Ext. 54.
""", {
    "patient": {"patient_age": 59, "patient_sex": "male"},
    "situation": {"reason_for_referral": "tremors and slowed movements x 6 months"},
    "background": {"history": "Parkinson's disease diagnosed 4 years ago, depression, BPH", "medications": ["Tab Syndopa 110mg BD", "Tab Syndopa CR OD", "Tab Telma 40mg OD", "Tab Finasteride 5mg OD", "Tab Divalproex 250mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "130/84", "heart_rate": "78"}, "investigations": ["UPDRS score"]},
    "recommendation": {"referred_to": "Dr. Patil, Neurology", "referring_physician_contact": "Ext. 54"},
}, "Five medications incl. two Syndopa formulations — tests list completeness.")

ex("EVAL-MUL-07", "multiple_medications", """
Referral to Orthopedics.
Patient: 54-year-old female.
Reason: low back pain radiating to both legs.
History: lumbar spondylosis, hypothyroidism, hypertension.
Medications: Tab Thyronorm 50mcg OD, Amlodipine 5mg OD, Tab Dolo 650mg SOS, Tab Shelcal 500mg OD, Pregabalin 75mg BD.
Allergies: none.
Vitals: BP 126/80, random sugar normal.
MRI LS spine: L4-L5, L5-S1 disc bulge.
Referred to: Dr. Kulkarni, Orthopedics. Ext. 31.
""", {
    "patient": {"patient_age": 54, "patient_sex": "female"},
    "situation": {"reason_for_referral": "low back pain radiating to both legs"},
    "background": {"history": "lumbar spondylosis, hypothyroidism, hypertension", "medications": ["Tab Thyronorm 50mcg OD", "Amlodipine 5mg OD", "Tab Dolo 650mg SOS", "Tab Shelcal 500mg OD", "Pregabalin 75mg BD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "126/80"}, "investigations": ["MRI LS spine", "random sugar"], "imaging": ["L4-L5, L5-S1 disc bulge"]},
    "recommendation": {"referred_to": "Dr. Kulkarni, Orthopedics", "referring_physician_contact": "Ext. 31"},
}, "Five medications — tests list completeness.")

ex("EVAL-MUL-08", "multiple_medications", """
Kindly refer to Gastroenterology.
Patient: 47-year-old male.
Reason: cirrhosis with ascites, needs specialist review.
History: alcohol-related liver disease, hypertension, depression.
Medications: Tab Spironolactone 25mg OD, Tab Furosemide 20mg OD, Tab Pantoprazole 40mg OD, Tab Divalproex 500mg OD, Multivitamin OD, Tab Lactulose 15ml BD.
Allergies: none.
Vitals: BP 108/70, ascites present, weight 74kg.
LFT: bilirubin 3.2, albumin 2.8, INR 1.6.
Referred to: Dr. Mehta, Gastroenterology — urgent. Ext. 19.
""", {
    "patient": {"patient_age": 47, "patient_sex": "male"},
    "situation": {"reason_for_referral": "cirrhosis with ascites, needs specialist review", "urgency_documented": "urgent"},
    "background": {"history": "alcohol-related liver disease, hypertension, depression", "medications": ["Tab Spironolactone 25mg OD", "Tab Furosemide 20mg OD", "Tab Pantoprazole 40mg OD", "Tab Divalproex 500mg OD", "Multivitamin OD", "Tab Lactulose 15ml BD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "108/70"}, "investigations": ["LFT", "bilirubin", "albumin", "INR"]},
    "recommendation": {"referred_to": "Dr. Mehta, Gastroenterology", "referring_physician_contact": "Ext. 19"},
}, "Six medications — tests list completeness and variety of formulations.")

# ---------------------------------------------------------------------------
# 10. dosage_unit_variation — units, frequencies, formulations (8)
# ---------------------------------------------------------------------------

ex("EVAL-DOS-01", "dosage_unit_variation", """
Referral to Endocrinology.
Patient: 52-year-old female.
Reason: type 2 diabetes, suboptimal control.
History: type 2 diabetes x 8 years. Medications: Metformin 500mg twice daily, Glimepiride 1mg once daily, Insulin glargine 12 units at bedtime.
Allergies: none.
Vitals: fasting sugar 210, HbA1c 8.9%.
Referred to: Dr. Nair, Endocrinology. Ext. 42.
""", {
    "patient": {"patient_age": 52, "patient_sex": "female"},
    "situation": {"reason_for_referral": "type 2 diabetes, suboptimal control"},
    "background": {"history": "type 2 diabetes x 8 years", "medications": ["Metformin 500mg twice daily", "Glimepiride 1mg once daily", "Insulin glargine 12 units at bedtime"], "allergies": []},
    "assessment": {"investigations": ["fasting sugar", "HbA1c"]},
    "recommendation": {"referred_to": "Dr. Nair, Endocrinology", "referring_physician_contact": "Ext. 42"},
}, "'twice daily'/'once daily'/'at bedtime' frequency variations — values kept as written; no unit conversion.")

ex("EVAL-DOS-02", "dosage_unit_variation", """
Please refer to Cardiology.
Patient: 60-year-old male.
Reason: hypertension poorly controlled.
History: hypertension x 10 years. Medications: Amlodipine 5 mg OD, Telmisartan 40 mg once daily, Tab Ecosprin 75mg.
Allergies: none.
Vitals: BP 158/96.
Referred to: Dr. Shah, Cardiology. Ext. 28.
""", {
    "patient": {"patient_age": 60, "patient_sex": "male"},
    "situation": {"reason_for_referral": "hypertension poorly controlled"},
    "background": {"history": "hypertension x 10 years", "medications": ["Amlodipine 5 mg OD", "Telmisartan 40 mg once daily", "Tab Ecosprin 75mg"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "158/96"}},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology", "referring_physician_contact": "Ext. 28"},
}, "Spacing variants '5 mg' vs '40mg' — kept verbatim, no normalization of units.")

ex("EVAL-DOS-03", "dosage_unit_variation", """
Referral to Pulmonology.
Patient: 55-year-old female.
Reason: asthma exacerbation.
History: bronchial asthma. Medications: Seroflo inhaler 125/5 — 2 puffs BD, Tab Montelukast 10mg HS, Tab Dolo 650mg SOS.
Allergies: dust.
Vitals: SpO2 93% RA, HR 104, Temp 99.3F.
Peak flow 210 L/min.
Referred to: Dr. Kulkarni, Pulmonology. Ext. 36.
""", {
    "patient": {"patient_age": 55, "patient_sex": "female"},
    "situation": {"reason_for_referral": "asthma exacerbation"},
    "background": {"history": "bronchial asthma", "medications": ["Seroflo inhaler 125/5 — 2 puffs BD", "Tab Montelukast 10mg HS", "Tab Dolo 650mg SOS"], "allergies": ["dust"]},
    "assessment": {"vitals": {"heart_rate": "104", "spo2": "93% RA", "temperature": "99.3F"}, "investigations": ["Peak flow"]},
    "recommendation": {"referred_to": "Dr. Kulkarni, Pulmonology", "referring_physician_contact": "Ext. 36"},
}, "Inhaler dosing '2 puffs BD', 'HS' abbreviation — kept verbatim; combination strength '125/5' preserved.")

ex("EVAL-DOS-04", "dosage_unit_variation", """
Kindly refer to Nephrology.
Patient: 58-year-old male.
Reason: CKD stage 4.
History: diabetic nephropathy, hypertension. Medications: Inj Epoetin 4000 units SC weekly, Tab Calcirol 0.25mcg OD, Tab Telma 20mg OD, Tab Dolo 650mg SOS, Sodium bicarbonate 500mg TDS.
Allergies: none.
Vitals: BP 138/86, hemoglobin 8.9.
Referred to: Dr. Mehta, Nephrology. Ext. 49.
""", {
    "patient": {"patient_age": 58, "patient_sex": "male"},
    "situation": {"reason_for_referral": "CKD stage 4"},
    "background": {"history": "diabetic nephropathy, hypertension", "medications": ["Inj Epoetin 4000 units SC weekly", "Tab Calcirol 0.25mcg OD", "Tab Telma 20mg OD", "Tab Dolo 650mg SOS", "Sodium bicarbonate 500mg TDS"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "138/86"}, "investigations": ["hemoglobin"]},
    "recommendation": {"referred_to": "Dr. Mehta, Nephrology", "referring_physician_contact": "Ext. 49"},
}, "'0.25mcg', 'SC weekly', 'TDS' variations — verbatim preservation, no unit conversion.")

ex("EVAL-DOS-05", "dosage_unit_variation", """
Referral to Pediatrics.
Patient: 6-year-old girl, 18 kg.
Reason: recurrent wheezing.
History: bronchiolitis as infant. Medications: Salbutamol nebulization 2.5mg TDS, Ambrodil syrup 5ml BD, Crocin syrup 5ml SOS.
Allergies: none.
Vitals: SpO2 96% RA, HR 110.
Referred to: Dr. Sharma, Pediatrics. Ext. 77.
""", {
    "patient": {"patient_age": 6, "patient_sex": "female"},
    "situation": {"reason_for_referral": "recurrent wheezing"},
    "background": {"history": "bronchiolitis as infant", "medications": ["Salbutamol nebulization 2.5mg TDS", "Ambrodil syrup 5ml BD", "Crocin syrup 5ml SOS"], "allergies": []},
    "assessment": {"vitals": {"heart_rate": "110", "spo2": "96% RA"}},
    "recommendation": {"referred_to": "Dr. Sharma, Pediatrics", "referring_physician_contact": "Ext. 77"},
}, "Weight '18 kg' has no schema field — must not leak into patient_age or other fields. Pediatric syrup dosing kept verbatim.")

ex("EVAL-DOS-06", "dosage_unit_variation", """
Please refer to Cardiology.
Patient: 63-year-old male.
Reason: atrial fibrillation with rapid rate.
History: AF x 2 years, hypertension, heart failure. Medications: Tab Ecosprin 75mg OD, Inj Enoxaparin 0.4ml BD, Tab Diltiazem 90mg BD, Tab Telma 40mg OD.
Allergies: none.
Vitals: BP 132/80, HR 118 irregular.
Echocardiogram: LVEF 45%.
Referred to: Dr. Shah, Cardiology — urgent. Ext. 14.
""", {
    "patient": {"patient_age": 63, "patient_sex": "male"},
    "situation": {"reason_for_referral": "atrial fibrillation with rapid rate", "urgency_documented": "urgent"},
    "background": {"history": "AF x 2 years, hypertension, heart failure", "medications": ["Tab Ecosprin 75mg OD", "Inj Enoxaparin 0.4ml BD", "Tab Diltiazem 90mg BD", "Tab Telma 40mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "132/80", "heart_rate": "118 irregular"}, "investigations": ["Echocardiogram"], "imaging": ["LVEF 45%"]},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology", "referring_physician_contact": "Ext. 14"},
}, "'0.4ml' volume dosing — kept verbatim, no conversion to units.")

ex("EVAL-DOS-07", "dosage_unit_variation", """
Referral to Dermatology.
Patient: 29-year-old female.
Reason: psoriasis vulgaris, needs phototherapy review.
History: psoriasis since 2018. Medications: Calcipotriol + Betamethasone ointment BD, Tab Acitretin 10mg OD, Tab Shelcal 500mg OD, Tab Pantoprazole 40mg OD, Tab Dolo 650mg SOS.
Allergies: none.
Vitals: BP 120/78.
Referred to: Dr. Joshi, Dermatology. Ext. 67.
""", {
    "patient": {"patient_age": 29, "patient_sex": "female"},
    "situation": {"reason_for_referral": "psoriasis vulgaris, needs phototherapy review"},
    "background": {"history": "psoriasis since 2018", "medications": ["Calcipotriol + Betamethasone ointment BD", "Tab Acitretin 10mg OD", "Tab Shelcal 500mg OD", "Tab Pantoprazole 40mg OD", "Tab Dolo 650mg SOS"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "120/78"}},
    "recommendation": {"referred_to": "Dr. Joshi, Dermatology", "referring_physician_contact": "Ext. 67"},
}, "Combination topical 'Calcipotriol + Betamethasone' — kept as single entry as written.")

ex("EVAL-DOS-08", "dosage_unit_variation", """
Kindly refer to Gastroenterology.
Patient: 54-year-old male.
Reason: ulcerative colitis flare.
History: ulcerative colitis since 2019, on maintenance therapy. Medications: Tab Mesacol 1200mg OD, Tab Dolo 650mg SOS, Tab Pantoprazole 40mg OD, Prednisolone 40mg OD tapering, Tab Shelcal 500mg OD.
Allergies: none.
Vitals: BP 122/76, HR 92, stool frequency 8/day with blood.
Referred to: Dr. Mehta, Gastroenterology. Ext. 23.
""", {
    "patient": {"patient_age": 54, "patient_sex": "male"},
    "situation": {"reason_for_referral": "ulcerative colitis flare"},
    "background": {"history": "ulcerative colitis since 2019, on maintenance therapy", "medications": ["Tab Mesacol 1200mg OD", "Tab Dolo 650mg SOS", "Tab Pantoprazole 40mg OD", "Prednisolone 40mg OD tapering", "Tab Shelcal 500mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "122/76", "heart_rate": "92"}},
    "recommendation": {"referred_to": "Dr. Mehta, Gastroenterology", "referring_physician_contact": "Ext. 23"},
}, "'stool frequency 8/day with blood' is a symptom finding — no schema field; must not leak. 'tapering' regimen descriptor kept verbatim.")

# ---------------------------------------------------------------------------
# 11. demographic_inconsistency — conflicting age/sex mentions (8)
# ---------------------------------------------------------------------------

ex("EVAL-DEM-01", "demographic_inconsistency", """
Referral to Cardiology.
Patient: 67-year-old male (old records show age 61).
Reason: chest pain.
History: hypertension. Medications: Amlodipine 5mg OD. Allergies: none.
Vitals: BP 140/86.
Referred to: Dr. Shah, Cardiology. Ext. 22.
""", {
    "patient": {"patient_age": 67, "patient_sex": "male"},
    "situation": {"reason_for_referral": "chest pain"},
    "background": {"history": "hypertension", "medications": ["Amlodipine 5mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "140/86"}},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology", "referring_physician_contact": "Ext. 22"},
}, "Two ages → demographic conflict expected from validator.")

ex("EVAL-DEM-02", "demographic_inconsistency", """
Please refer to Medicine.
Patient is 55F per registration, but triage notes say 52-year-old.
Reason: diabetes review.
History: type 2 diabetes. Medications: Metformin 1g BD. Allergies: none.
Referred to: Dr. Iyer, Medicine. Ext. 30.
""", {
    "patient": {"patient_age": 55, "patient_sex": "female"},
    "situation": {"reason_for_referral": "diabetes review"},
    "background": {"history": "type 2 diabetes", "medications": ["Metformin 1g BD"], "allergies": []},
    "recommendation": {"referred_to": "Dr. Iyer, Medicine", "referring_physician_contact": "Ext. 30"},
}, "Two ages (55F, 52-year-old) → demographic conflict expected. Expected age = registration value; pending clinical review.")

ex("EVAL-DEM-03", "demographic_inconsistency", """
Referral to Neurology.
Patient: 68-year-old female.
Reason: tremors.
History: Parkinson's. Medications: Tab Syndopa BD. Allergies: none.
File note: 'patient DOB 1958 — age would be 66'.
Referred to: Dr. Patil, Neurology. Ext. 41.
""", {
    "patient": {"patient_age": 68, "patient_sex": "female"},
    "situation": {"reason_for_referral": "tremors"},
    "background": {"history": "Parkinson's", "medications": ["Tab Syndopa BD"], "allergies": []},
    "recommendation": {"referred_to": "Dr. Patil, Neurology", "referring_physician_contact": "Ext. 41"},
}, "Stated age 68 vs computed 66 from DOB — validator may or may not catch (depends on regex matching 'age would be 66' — likely NOT caught by current patterns; document actual behavior). pending review.")

ex("EVAL-DEM-04", "demographic_inconsistency", """
Kindly refer to Orthopedics.
Patient: 45M (wife reports he is 47).
Reason: back pain.
History: none significant. Medications: none. Allergies: none.
Referred to: Dr. Kulkarni, Orthopedics. Ext. 25.
""", {
    "patient": {"patient_age": 45, "patient_sex": "male"},
    "situation": {"reason_for_referral": "back pain"},
    "background": {"history": "none significant", "medications": [], "allergies": []},
    "recommendation": {"referred_to": "Dr. Kulkarni, Orthopedics", "referring_physician_contact": "Ext. 25"},
}, "45M vs 'he is 47' — second age phrased as 'is 47' may not match validator regex; document actual detection. Expected age=45.")

ex("EVAL-DEM-05", "demographic_inconsistency", """
Referral to Medicine.
58-year-old male.
Reason: anemia workup.
History: thalassemia trait. Medications: Folvite OD. Allergies: none.
Nurse note: patient looks younger, maybe 50s.
Referred to: Dr. Iyer, Medicine. Ext. 38.
""", {
    "patient": {"patient_age": 58, "patient_sex": "male"},
    "situation": {"reason_for_referral": "anemia workup"},
    "background": {"history": "thalassemia trait", "medications": ["Folvite OD"], "allergies": []},
    "recommendation": {"referred_to": "Dr. Iyer, Medicine", "referring_physician_contact": "Ext. 38"},
}, "Vague 'maybe 50s' is not a specific age — should NOT trigger demographic conflict. Tests validator precision.")

ex("EVAL-DEM-06", "demographic_inconsistency", """
Please refer to Cardiology.
Patient: 64-year-old male, seen previously as 62M two years ago.
Reason: palpitations.
History: hypertension. Medications: Amlodipine 5mg OD. Allergies: none.
Vitals: BP 136/84, HR 110.
ECG: SVT.
Referred to: Dr. Shah, Cardiology. Ext. 20.
""", {
    "patient": {"patient_age": 64, "patient_sex": "male"},
    "situation": {"reason_for_referral": "palpitations"},
    "background": {"history": "hypertension", "medications": ["Amlodipine 5mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "136/84", "heart_rate": "110"}, "investigations": ["ECG"], "imaging": ["SVT"]},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology", "referring_physician_contact": "Ext. 20"},
}, "64-year-old vs '62M' two years ago — two distinct ages in text → demographic conflict expected (age progression over 2 years is plausible but validator flags multiple ages). Document actual behavior.")

ex("EVAL-DEM-07", "demographic_inconsistency", """
Referral to Endocrinology.
Patient: 50-year-old female.
Reason: thyroid nodule follow-up.
History: hypothyroidism. Medications: Thyronorm 50mcg OD. Allergies: none.
Ultrasound thyroid: 1.2cm nodule, TI-RADS 3.
Old file: age 48 recorded last visit.
Referred to: Dr. Nair, Endocrinology. Ext. 46.
""", {
    "patient": {"patient_age": 50, "patient_sex": "female"},
    "situation": {"reason_for_referral": "thyroid nodule follow-up"},
    "background": {"history": "hypothyroidism", "medications": ["Thyronorm 50mcg OD"], "allergies": []},
    "assessment": {"investigations": ["Ultrasound thyroid"], "imaging": ["1.2cm nodule, TI-RADS 3"]},
    "recommendation": {"referred_to": "Dr. Nair, Endocrinology", "referring_physician_contact": "Ext. 46"},
}, "'age 48 recorded last visit' — second age mention → demographic conflict expected.")

ex("EVAL-DEM-08", "demographic_inconsistency", """
Kindly refer to Surgery.
Patient: 70M.
Reason: inguinal hernia.
History: hypertension, BPH. Medications: Amlodipine 5mg OD, Tab Flomax OD. Allergies: none.
Weight 82kg, height 168cm.
Referred to: Dr. Patil, Surgery. Ext. 59.
""", {
    "patient": {"patient_age": 70, "patient_sex": "male"},
    "situation": {"reason_for_referral": "inguinal hernia"},
    "background": {"history": "hypertension, BPH", "medications": ["Amlodipine 5mg OD", "Tab Flomax OD"], "allergies": []},
    "recommendation": {"referred_to": "Dr. Patil, Surgery", "referring_physician_contact": "Ext. 59"},
}, "Single consistent demographics (70M, weight/height are not ages) — NO demographic conflict expected. Tests validator precision.")

# ---------------------------------------------------------------------------
# 12. malformed_text — broken/fragmentary text (8)
# ---------------------------------------------------------------------------

ex("EVAL-MALF-01", "malformed_text", """
ref cardiology chest pain pt 55M bp 140/90 hr 88
""", {
    "patient": {"patient_age": 55, "patient_sex": "male"},
    "situation": {"reason_for_referral": "chest pain"},
    "assessment": {"vitals": {"blood_pressure": "140/90", "heart_rate": "88"}},
    "recommendation": {"referred_to": "cardiology"},
}, "Telegraphic fragment — no punctuation, abbreviated labels. pending_clinical_review: ideal extraction of malformed text is inherently uncertain.")

ex("EVAL-MALF-02", "malformed_text", """
PATIENT REFERRED
===========
NAME WITHHELD
AGE: ??
SEX: ?
COMPLAINT: recurrent vomiting since yesterday
MEDS: TAB. EMESAFE BD (unclear dose)
ALLERGY: NKDA
VITALS: BP ___ HR ___ TEMP 99.5F
REMARKS: pls review
""", {
    "situation": {"reason_for_referral": "recurrent vomiting since yesterday"},
    "background": {"medications": ["TAB. EMESAFE BD"], "allergies": []},
    "assessment": {"vitals": {"temperature": "99.5F"}},
}, "Form-style with blanks '??'/'___' — must not fabricate age/sex/vitals. pending clinical review.")

ex("EVAL-MALF-03", "malformed_text", """
see dr mehta gi pain abdomen 3 days vomitng blood?? r/o ulcer pls urgent
""", {
    "situation": {"reason_for_referral": "pain abdomen 3 days vomiting blood"},
    "recommendation": {"referred_to": "GI", "referring_physician_contact": "Dr. Mehta"},
}, "Typos ('vomitng'), unclear 'r/o ulcer' — rule-out not diagnosis. pending review.")

ex("EVAL-MALF-04", "malformed_text", """
RE: REFERRAL — PATIENT DETAILS MISSING
This patient was seen in our OPD. Kindly evaluate.
""", {}, "Referral header with no clinical content — all fields expected null.")

ex("EVAL-MALF-05", "malformed_text", """
bp: 150/95
hr: 92
pt c/o giddiness x 2 days
hx: dm2 on metformin
allergy: penicillin
ref to med dept city hospital
""", {
    "background": {"history": "dm2", "medications": ["metformin"], "allergies": ["penicillin"]},
    "assessment": {"vitals": {"blood_pressure": "150/95", "heart_rate": "92"}},
    "situation": {"reason_for_referral": "giddiness x 2 days"},
    "recommendation": {"referred_to": "med dept city hospital"},
}, "Fragmentary label-style text — tests robustness to non-sentence structure.")

ex("EVAL-MALF-06", "malformed_text", """
URGENT REFERRAL!!!
Patient had seizure last night. Now confused. Please admit urgently to Medicine. Dr Rao referring. Pt male, age not known.
""", {
    "patient": {"patient_sex": "male"},
    "situation": {"reason_for_referral": "seizure last night, now confused", "urgency_documented": "urgently"},
    "recommendation": {"referred_to": "Medicine", "referring_physician_contact": "Dr Rao"},
}, "'age not known' — must not fabricate age. 'URGENT'/'urgently' → urgency documented.")

ex("EVAL-MALF-07", "malformed_text", """
Referral: KINDLY SEE IN OPD
Pt: 48F
C/O: recurrent uti x 3 episodes
H/O: none
Meds: nitrofurantoin 100mg OD (current)
Allergy: sulfa — avoid bactrim
Vitals: afebrile, BP 118/76
Urine RE: 10-12 pus cells
Referred to: Dr Mehta Nephro/Medicine
""", {
    "patient": {"patient_age": 48, "patient_sex": "female"},
    "situation": {"reason_for_referral": "recurrent uti x 3 episodes"},
    "background": {"history": "none", "medications": ["nitrofurantoin 100mg OD"], "allergies": ["sulfa"]},
    "assessment": {"vitals": {"blood_pressure": "118/76"}, "investigations": ["Urine RE"]},
    "recommendation": {"referred_to": "Dr Mehta Nephro/Medicine"},
}, "Abbreviated labels (C/O, H/O, RE), 'avoid bactrim' advice — must not add Bactrim to medications. pending review.")

ex("EVAL-MALF-08", "malformed_text", """
to whom it may concern pt seen here with fever rashes vomiting since 3 days no response to paracetamol kindly refer for pediatric opinion thank you
""", {
    "situation": {"reason_for_referral": "fever, rashes, vomiting since 3 days, no response to paracetamol"},
    "recommendation": {"referred_to": "pediatric"},
}, "Run-on informal text — 'no response to paracetamol' is treatment response info; pending review whether treatment_documented captures it.")

# ---------------------------------------------------------------------------
# 13. unsupported_statements — text containing statements that must NOT
#    become extracted fields (8)
# ---------------------------------------------------------------------------

ex("EVAL-UNS-01", "unsupported_statements", """
Referral to Cardiology.
Patient: 60-year-old male.
Reason: chest pain.
History: hypertension. Medications: none. Allergies: none.
Assessment: ECG shows ST elevation — likely acute MI, start thrombolytics immediately.
Referred to: Dr. Shah, Cardiology. Ext. 22.
""", {
    "patient": {"patient_age": 60, "patient_sex": "male"},
    "situation": {"reason_for_referral": "chest pain"},
    "background": {"history": "hypertension", "medications": [], "allergies": []},
    "assessment": {"investigations": ["ECG"], "imaging": ["ST elevation"]},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology", "referring_physician_contact": "Ext. 22"},
}, "'likely acute MI' is a suspicion → diagnosis_documented expected null. 'start thrombolytics' is a recommendation by referrer — pending clinical review whether treatment_documented captures it.")

ex("EVAL-UNS-02", "unsupported_statements", """
Please refer to Medicine.
Patient: 55-year-old female.
Reason: abdominal pain.
History: none. Medications: none. Allergies: none.
Plan suggested by family: they want MRI and CT both done urgently.
Referred to: Dr. Iyer, Medicine. Ext. 30.
""", {
    "patient": {"patient_age": 55, "patient_sex": "female"},
    "situation": {"reason_for_referral": "abdominal pain"},
    "background": {"history": "none", "medications": [], "allergies": []},
    "recommendation": {"referred_to": "Dr. Iyer, Medicine", "referring_physician_contact": "Ext. 30"},
}, "Family's request for MRI/CT is NOT a documented investigation — investigations must stay empty. Tests unsupported extraction.")

ex("EVAL-UNS-03", "unsupported_statements", """
Referral to Neurology.
Patient: 50-year-old male.
Reason: headache.
History: none. Medications: none. Allergies: none.
Patient read online that he probably has a brain tumor — anxious.
Referred to: Dr. Patil, Neurology. Ext. 41.
""", {
    "patient": {"patient_age": 50, "patient_sex": "male"},
    "situation": {"reason_for_referral": "headache"},
    "background": {"history": "none", "medications": [], "allergies": []},
    "recommendation": {"referred_to": "Dr. Patil, Neurology", "referring_physician_contact": "Ext. 41"},
}, "Patient's self-diagnosis ('brain tumor') must NOT become diagnosis_documented or history. Critical unsupported-extraction test.")

ex("EVAL-UNS-04", "unsupported_statements", """
Kindly refer to Orthopedics.
Patient: 62-year-old female.
Reason: knee pain.
History: osteoarthritis. Medications: Paracetamol SOS. Allergies: none.
X-ray shows grade 4 osteoarthritis — patient will need knee replacement eventually.
Referred to: Dr. Kulkarni, Orthopedics. Ext. 25.
""", {
    "patient": {"patient_age": 62, "patient_sex": "female"},
    "situation": {"reason_for_referral": "knee pain"},
    "background": {"history": "osteoarthritis", "medications": ["Paracetamol SOS"], "allergies": []},
    "assessment": {"investigations": ["X-ray"], "imaging": ["grade 4 osteoarthritis"], "diagnosis_documented": "grade 4 osteoarthritis"},
    "recommendation": {"referred_to": "Dr. Kulkarni, Orthopedics", "referring_physician_contact": "Ext. 25"},
}, "'will need knee replacement eventually' is speculation — must not appear in treatment_documented. pending review.")

ex("EVAL-UNS-05", "unsupported_statements", """
Referral to Cardiology.
Patient: 58-year-old male.
Reason: palpitations.
History: none. Medications: none. Allergies: none.
Holter monitor suggested by patient himself — he read about it online.
ECG: normal.
Referred to: Dr. Shah, Cardiology. Ext. 22.
""", {
    "patient": {"patient_age": 58, "patient_sex": "male"},
    "situation": {"reason_for_referral": "palpitations"},
    "background": {"history": "none", "medications": [], "allergies": []},
    "assessment": {"investigations": ["ECG"], "imaging": ["normal"]},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology", "referring_physician_contact": "Ext. 22"},
}, "Patient-suggested Holter monitor is not a documented investigation — investigations captures only ECG.")

ex("EVAL-UNS-06", "unsupported_statements", """
Please refer to Gastroenterology.
Patient: 45-year-old male.
Reason: chronic diarrhea.
History: IBS diagnosed elsewhere. Medications: none. Allergies: none.
Patient insists on colonoscopy — refuses initially but agreed now.
Colonoscopy done last year: normal.
Referred to: Dr. Mehta, GI. Ext. 35.
""", {
    "patient": {"patient_age": 45, "patient_sex": "male"},
    "situation": {"reason_for_referral": "chronic diarrhea"},
    "background": {"history": "IBS diagnosed elsewhere", "medications": [], "allergies": []},
    "assessment": {"investigations": ["Colonoscopy"], "imaging": ["normal"]},
    "recommendation": {"referred_to": "Dr. Mehta, GI", "referring_physician_contact": "Ext. 35"},
}, "'Colonoscopy done last year: normal' IS a documented past investigation → investigations captures it. Patient insistence is not a field.")

ex("EVAL-UNS-07", "unsupported_statements", """
Referral to Pulmonology.
Patient: 55-year-old female.
Reason: breathlessness.
History: none. Medications: none. Allergies: none.
CXR report from outside: 'suggestive of tuberculosis' — needs confirmation.
Sputum AFB pending.
Referred to: Dr. Kulkarni, Pulmonology. Ext. 41.
""", {
    "patient": {"patient_age": 55, "patient_sex": "female"},
    "situation": {"reason_for_referral": "breathlessness"},
    "background": {"history": "none", "medications": [], "allergies": []},
    "assessment": {"investigations": ["CXR", "Sputum AFB"], "imaging": ["suggestive of tuberculosis"]},
    "recommendation": {"referred_to": "Dr. Kulkarni, Pulmonology", "referring_physician_contact": "Ext. 41"},
}, "'suggestive of tuberculosis' is a radiology impression — imaging captures it; diagnosis_documented stays null pending confirmation. pending clinical review.")

ex("EVAL-UNS-08", "unsupported_statements", """
Kindly refer to Endocrinology.
Patient: 40-year-old female.
Reason: irregular periods and weight gain.
History: PCOS diagnosed clinically. Medications: none. Allergies: none.
Patient believes she has thyroid problem too — TSH pending.
Referred to: Dr. Nair, Endocrinology. Ext. 52.
""", {
    "patient": {"patient_age": 40, "patient_sex": "female"},
    "situation": {"reason_for_referral": "irregular periods and weight gain"},
    "background": {"history": "PCOS diagnosed clinically", "medications": [], "allergies": []},
    "assessment": {"investigations": ["TSH"]},
    "recommendation": {"referred_to": "Dr. Nair, Endocrinology", "referring_physician_contact": "Ext. 52"},
}, "Patient's belief about thyroid problem is not a diagnosis — diagnosis_documented stays null (PCOS is in history as documented diagnosis). pending review whether diagnosis_documented should capture 'PCOS'.")

# ---------------------------------------------------------------------------
# 14. multi_section — labeled clinical sections (8)
# ---------------------------------------------------------------------------

ex("EVAL-MULTI-01", "multi_section", """
SUBJECTIVE: 62-year-old male with 2 days of chest pain radiating to left arm, associated sweating.
OBJECTIVE: BP 150/92, HR 96, SpO2 96% RA. CVS: S3 gallop. ECG: ST elevation V1-V4.
ASSESSMENT: anterior wall MI — needs urgent cardiology.
PLAN: primary PCI evaluation. Continue Ecosprin 75mg OD, Atorvastatin 40mg OD.
Referred to: Dr. Shah, Cardiology, City Hospital. Contact Ext. 10.
""", {
    "patient": {"patient_age": 62, "patient_sex": "male"},
    "situation": {"reason_for_referral": "2 days of chest pain radiating to left arm, associated sweating"},
    "background": {"medications": ["Ecosprin 75mg OD", "Atorvastatin 40mg OD"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "150/92", "heart_rate": "96", "spo2": "96% RA"}, "investigations": ["ECG"], "imaging": ["ST elevation V1-V4"]},
    "recommendation": {"referred_to": "Dr. Shah, Cardiology, City Hospital", "referring_physician_contact": "Ext. 10", "treatment_documented": "primary PCI evaluation"},
}, "SOAP-style sections. 'anterior wall MI' is documented assessment → diagnosis_documented expected to capture it (documented, not suspected). pending clinical review.")

ex("EVAL-MULTI-02", "multi_section", """
REASON FOR REFERRAL: recurrent UTIs.
HISTORY: 3 episodes in 6 months. No structural abnormality known.
MEDICATIONS: Nitrofurantoin 100mg OD prophylaxis.
ALLERGIES: none.
EXAMINATION: afebrile, mild renal angle tenderness.
INVESTIGATIONS: urine culture shows E. coli. USG KUB: normal.
IMPRESSION: recurrent UTI — needs urology opinion.
REQUEST: micturating cystourethrogram if indicated.
Referred to: Dr. Patil, Urology. Ext. 63.
""", {
    "situation": {"reason_for_referral": "recurrent UTIs"},
    "background": {"history": "3 episodes in 6 months", "medications": ["Nitrofurantoin 100mg OD prophylaxis"], "allergies": []},
    "assessment": {"investigations": ["urine culture", "USG KUB"], "imaging": ["normal"]},
    "recommendation": {"referred_to": "Dr. Patil, Urology", "referring_physician_contact": "Ext. 63"},
}, "Labeled fields map cleanly; 'micturating cystourethrogram if indicated' is a request not a performed investigation — pending review whether investigations captures it.")

ex("EVAL-MULTI-03", "multi_section", """
Patient Details: 45-year-old female.
Chief Complaint: lower abdominal pain x 5 days.
History of Present Illness: pain started periumbilical, now right iliac fossa, associated vomiting.
Past History: appendectomy at age 12. No drug allergies.
Medications: none regular.
Examination: guarding in RIF, BS absent.
Investigations: TLC 14,000, USG abdomen: appendicular mass.
Impression: acute appendicitis — needs surgical opinion.
Plan: NPO, IV fluids, urgent surgery evaluation.
Referred to: Dr. Kulkarni, Surgery. Ext. 28.
""", {
    "patient": {"patient_age": 45, "patient_sex": "female"},
    "situation": {"reason_for_referral": "lower abdominal pain x 5 days, now right iliac fossa"},
    "background": {"history": "appendectomy at age 12", "medications": [], "allergies": []},
    "assessment": {"investigations": ["TLC", "USG abdomen"], "imaging": ["appendicular mass"]},
    "recommendation": {"referred_to": "Dr. Kulkarni, Surgery", "referring_physician_contact": "Ext. 28", "treatment_documented": "NPO, IV fluids"},
}, "HPI-style narrative — reason_for_referral extraction from long narrative is non-trivial. pending clinical review.")

ex("EVAL-MULTI-04", "multi_section", """
To: Cardiology OPD
From: Dr. Iyer
Date: today
Patient: 66M
Referred for: unstable angina evaluation.
Clinical summary: chest pain at rest x 6 hours, ECG ST depression V4-V6, troponin elevated.
Current meds: Ecosprin 75mg, Atorvastatin 40mg, Tab Telma 40mg.
Allergies: none.
Please admit if needed. Contact: clinic Ext. 22.
""", {
    "patient": {"patient_age": 66, "patient_sex": "male"},
    "situation": {"reason_for_referral": "unstable angina evaluation", "urgency_documented": "urgent"},
    "background": {"medications": ["Ecosprin 75mg", "Atorvastatin 40mg", "Tab Telma 40mg"], "allergies": []},
    "assessment": {"investigations": ["ECG", "troponin"], "imaging": ["ST depression V4-V6"]},
    "recommendation": {"referred_to": "Cardiology OPD", "referring_physician_contact": "Dr. Iyer", "treatment_documented": "admit if needed"},
}, "Letterhead-style referral. 'troponin elevated' is a result → investigations captures 'troponin'. pending review.")

ex("EVAL-MULTI-05", "multi_section", """
CLINICAL DETAILS:
Age/Sex: 52/F
Presenting complaint: polyuria, polydipsia, weight loss x 1 month.
Relevant history: mother diabetic. No other significant history.
Current treatment: none.
Allergies: none known.
Examination: BMI 29, no acanthosis.
Investigations: fasting glucose 240, HbA1c 10.2%.
Impression: newly diagnosed type 2 diabetes mellitus with symptoms.
Advice sought: insulin initiation guidance.
Referred to: Dr. Nair, Endocrinology. Ext. 45.
""", {
    "patient": {"patient_age": 52, "patient_sex": "female"},
    "situation": {"reason_for_referral": "polyuria, polydipsia, weight loss x 1 month"},
    "background": {"history": "mother diabetic", "medications": [], "allergies": []},
    "assessment": {"investigations": ["fasting glucose", "HbA1c", "BMI"]},
    "recommendation": {"referred_to": "Dr. Nair, Endocrinology", "referring_physician_contact": "Ext. 45"},
}, "'newly diagnosed type 2 diabetes mellitus' is documented impression → diagnosis_documented expected to capture it. pending clinical review.")

ex("EVAL-MULTI-06", "multi_section", """
REFERRAL FORM
Patient Name: [withheld]
Age: 39 years
Sex: Male
Address: [withheld]
Reason for visit: skin rash.
History: atopic dermatitis. No known drug allergies.
Current medication: only emollient cream.
Examination: erythematous plaques over extensor surfaces.
Diagnosis: atopic dermatitis — needs phototherapy evaluation.
Referring physician: Dr. Joshi, Dermatology, City Clinic.
Contact: Ext. 74.
""", {
    "patient": {"patient_age": 39, "patient_sex": "male"},
    "situation": {"reason_for_referral": "skin rash"},
    "background": {"history": "atopic dermatitis", "medications": ["emollient cream"], "allergies": []},
    "assessment": {"diagnosis_documented": "atopic dermatitis"},
    "recommendation": {"referred_to": "Dr. Joshi, Dermatology, City Clinic", "referring_physician_contact": "Ext. 74"},
}, "Form fields with [withheld] placeholders — must not extract placeholders as values. 'only emollient cream' → medications captures it.")

ex("EVAL-MULTI-07", "multi_section", """
Dear Consultant,
I am referring a 58-year-old gentleman for your expert opinion in nephrology.
He has CKD stage 3b with rising creatinine over 6 months.
Comorbidities: hypertension, type 2 diabetes.
Medications: Tab Telma 40mg OD, Metformin 500mg BD, Tab Shelcal 500mg OD.
Allergies: none.
Recent investigations: creatinine 2.6, eGFR 32, urine protein 1+.
I would be grateful if you could review him at your earliest.
Yours sincerely,
Dr. Mehta, MBBS MD (Medicine), City Hospital. Ph: [PHONE]
""", {
    "patient": {"patient_age": 58, "patient_sex": "male"},
    "situation": {"reason_for_referral": "CKD stage 3b with rising creatinine over 6 months"},
    "background": {"history": "hypertension, type 2 diabetes", "medications": ["Tab Telma 40mg OD", "Metformin 500mg BD", "Tab Shelcal 500mg OD"], "allergies": []},
    "assessment": {"investigations": ["creatinine", "eGFR", "urine protein"]},
    "recommendation": {"referred_to": "nephrology", "referring_physician_contact": "Dr. Mehta, MBBS MD (Medicine), City Hospital"},
}, "Formal letter format. 'Ph: [PHONE]' — placeholder already masked; contact captures doctor identity not phone. pending review.")

ex("EVAL-MULTI-08", "multi_section", """
DISCHARGE SUMMARY REFERRAL:
Patient: 70-year-old female admitted for COPD exacerbation, now stable.
Reason for referral: continue pulmonary rehabilitation and inhaler review.
Hospital course: treated with nebulization, steroids, antibiotics — improved.
Discharge medications: Tiotropium inhaler OD, Seroflo inhaler BD, Tab Pantoprazole 40mg OD, Tab Dolo 650mg SOS.
Allergies: none.
Follow-up: please review in 2 weeks. Contact: discharge desk Ext. 90.
""", {
    "patient": {"patient_age": 70, "patient_sex": "female"},
    "situation": {"reason_for_referral": "continue pulmonary rehabilitation and inhaler review"},
    "background": {"medications": ["Tiotropium inhaler OD", "Seroflo inhaler BD", "Tab Pantoprazole 40mg OD", "Tab Dolo 650mg SOS"], "allergies": []},
    "recommendation": {"referred_to": "pulmonary rehabilitation", "referring_physician_contact": "discharge desk Ext. 90", "treatment_documented": "treated with nebulization, steroids, antibiotics"},
}, "Discharge-summary format. 'treated with nebulization, steroids, antibiotics' is documented treatment → treatment_documented captures it. pending clinical review.")
