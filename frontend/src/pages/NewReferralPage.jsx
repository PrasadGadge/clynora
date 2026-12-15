import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { createReferral, createManualReferral, listPatients, listClinics, listDoctors, getErrorMessage } from "../lib/api";
import { TEST_IDS } from "../constants/testIds/clinbridge";
import {
  Loader2,
  AlertTriangle,
  Sparkles,
  RotateCcw,
  ArrowRight,
  ShieldCheck,
  PlayCircle,
  FileText,
  Edit3,
  User,
  Heart,
  Stethoscope,
  Building2,
} from "lucide-react";

const DEMO_SCENARIOS = [
  {
    id: "clean-cardio",
    label: "1. Clean Cardiology Referral",
    description: "Complete referral with vitals, history, meds, and clear contact.",
    text: `67-year-old female presenting with exertional chest tightness (CCS Class II) for 3 weeks.
History: Hypertension (10 yrs) on Amlodipine 5mg OD, Type 2 Diabetes on Metformin 500mg BD.
Allergies: None documented.
Vitals: BP 130/80 mmHg, HR 72 bpm, SpO2 98% on room air, Temp 98.4 F.
Investigations: ECG shows normal sinus rhythm with non-specific T-wave flattening in V5-V6.
Refer to Cardiology — Dr. Vivek Rao at Shivajinagar Heart Hospital, Pune.
Referring Clinician: Dr. Aarti Deshmukh, Kothrud Care Clinic (+91 98220 11234).`,
  },
  {
    id: "missing-info",
    label: "2. Missing Vitals & Contact",
    description: "Incomplete referral lacking vitals, background meds, and contact phone.",
    text: `67-year-old female referred for chest pain.
History of hypertension.
Refer to cardiology.`,
  },
  {
    id: "med-allergy",
    label: "3. Medication–Allergy Conflict",
    description: "Documented penicillin allergy with active amoxicillin prescription.",
    text: `54-year-old male, community-acquired pneumonia.
Penicillin allergy documented.
Current medication: amoxicillin 500mg TDS.
Refer to internal medicine — Dr. Rao, Pune.`,
  },
  {
    id: "demographic",
    label: "4. Demographic Discrepancy",
    description: "Contradictory age statements across referral narrative.",
    text: `Patient aged 67 presenting with fatigue and unintentional weight loss.
BP 138/86, on levothyroxine.
Later documented age 61, referred to endocrinology.`,
  },
  {
    id: "messy-shorthand",
    label: "5. Messy Clinical Shorthand",
    description: "Dense clinical abbreviations (c/o, Hx, HTN, DM, ASA, PCN).",
    text: `67F c/o CP.
Hx HTN + DM.
BP 160/100, SpO2 91%.
On ASA + metformin.
Allergy: PCN.
Refer cardio.`,
  },
  {
    id: "pune-specialist",
    label: "6. Pune Specialist Referral",
    description: "Specialist handover directed to Dr. Aarti Deshmukh in Kothrud, Pune.",
    text: `67-year-old female presenting with exertional chest tightness and dyspnea.
History of hypertension (10 yrs) on amlodipine.
Known allergy to Penicillin (severe rash).
BP 150/92, HR 82 bpm, SpO2 96%.
Refer to Cardiology — Dr. Aarti Deshmukh at Kothrud Care Clinic, Paud Road, Pune.
Referring Clinician: Dr. Joshi (+91 98220 33456).`,
  },
];

const STAGES = [
  "Extracting documented information",
  "Checking completeness",
  "Checking consistency",
  "Preparing structured handover",
];

export default function NewReferralPage() {
  const [intakeMode, setIntakeMode] = useState("extract"); // "extract" | "manual"
  const [text, setText] = useState("");
  const [stage, setStage] = useState(0);
  const [activeScenario, setActiveScenario] = useState(null);

  // Manual intake form state
  const [manualForm, setManualForm] = useState({
    patient_id: "",
    patient_age: "",
    patient_sex: "",
    reason_for_referral: "",
    urgency_documented: "routine",
    clinical_history: "",
    medications: "",
    allergies: "",
    bp: "",
    hr: "",
    spo2: "",
    temp: "",
    investigations: "",
    diagnosis_documented: "",
    imaging: "",
    destination_text: "",
    target_clinic_id: "",
    target_department_id: "",
    assigned_clinician_id: "",
    referring_physician_contact: "",
    treatment_documented: "",
  });

  const qc = useQueryClient();
  const navigate = useNavigate();

  // Queries for selectors in manual intake
  const { data: patients = [] } = useQuery({
    queryKey: ["patients"],
    queryFn: listPatients,
    enabled: intakeMode === "manual",
  });

  const { data: clinics = [] } = useQuery({
    queryKey: ["clinics"],
    queryFn: () => listClinics(),
    enabled: intakeMode === "manual",
  });

  const { data: doctors = [] } = useQuery({
    queryKey: ["doctors"],
    queryFn: () => listDoctors(),
    enabled: intakeMode === "manual",
  });

  const aiMutation = useMutation({
    mutationFn: async (raw) => {
      let s = 0;
      setStage(0);
      const timer = setInterval(() => {
        s = Math.min(s + 1, STAGES.length - 1);
        setStage(s);
      }, 1400);
      try {
        return await createReferral(raw);
      } finally {
        clearInterval(timer);
      }
    },
    onSuccess: (record) => {
      qc.invalidateQueries({ queryKey: ["referrals"] });
      qc.setQueryData(["referral", record.referral_id], record);
      toast.success(`Referral ${record.referral_id} processed`);
      navigate(`/app/referrals/${record.referral_id}`);
    },
    onError: (err) => {
      toast.error(getErrorMessage(err, "Unable to analyze referral. Please try again."));
    },
  });

  const manualMutation = useMutation({
    mutationFn: async (formData) => {
      const payload = {
        patient_id: formData.patient_id || null,
        patient_age: formData.patient_age ? parseInt(formData.patient_age, 10) : null,
        patient_sex: formData.patient_sex || null,
        reason_for_referral: formData.reason_for_referral || null,
        urgency_documented: formData.urgency_documented || null,
        clinical_history: formData.clinical_history || null,
        medications: formData.medications
          ? formData.medications.split(",").map((s) => s.trim()).filter(Boolean)
          : [],
        allergies: formData.allergies
          ? formData.allergies.split(",").map((s) => s.trim()).filter(Boolean)
          : [],
        vitals: {
          blood_pressure: formData.bp || null,
          heart_rate: formData.hr || null,
          spo2: formData.spo2 || null,
          temperature: formData.temp || null,
        },
        investigations: formData.investigations
          ? formData.investigations.split(",").map((s) => s.trim()).filter(Boolean)
          : [],
        diagnosis_documented: formData.diagnosis_documented || null,
        imaging: formData.imaging
          ? formData.imaging.split(",").map((s) => s.trim()).filter(Boolean)
          : [],
        destination_text: formData.destination_text || null,
        target_clinic_id: formData.target_clinic_id || null,
        target_department_id: formData.target_department_id || null,
        assigned_clinician_id: formData.assigned_clinician_id || null,
        referring_physician_contact: formData.referring_physician_contact || null,
        treatment_documented: formData.treatment_documented || null,
      };
      return await createManualReferral(payload);
    },
    onSuccess: (record) => {
      qc.invalidateQueries({ queryKey: ["referrals"] });
      qc.setQueryData(["referral", record.referral_id], record);
      toast.success(`Manual referral ${record.referral_id} created`);
      navigate(`/app/referrals/${record.referral_id}`);
    },
    onError: (err) => {
      toast.error(getErrorMessage(err, "Unable to create manual referral."));
    },
  });

  const loadScenario = (s) => {
    setText(s.text);
    setActiveScenario(s);
    setIntakeMode("extract");
  };

  const handlePatientSelect = (patId) => {
    const pat = patients.find((p) => p.id === patId);
    if (pat) {
      setManualForm((prev) => ({
        ...prev,
        patient_id: pat.id,
        patient_age: pat.age ? String(pat.age) : prev.patient_age,
        patient_sex: pat.gender ? pat.gender.toLowerCase() : prev.patient_sex,
        clinical_history: pat.medical_history || prev.clinical_history,
      }));
    } else {
      setManualForm((prev) => ({ ...prev, patient_id: "" }));
    }
  };

  const disabledAi = aiMutation.isPending || text.trim().length === 0;
  const disabledManual = manualMutation.isPending || !manualForm.reason_for_referral.trim();

  return (
    <div data-testid={TEST_IDS.newReferralRoot} className="max-w-4xl mx-auto space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-slate-900">New Referral</h1>
          <p className="text-sm text-slate-500 mt-1">
            Choose an intake method: extract structured data from unstructured text with AI, or enter clinical fields directly.
          </p>
        </div>

        {/* Mode Selector */}
        <div className="inline-flex bg-slate-100 p-1 rounded-xl border border-slate-200 shrink-0">
          <button
            type="button"
            onClick={() => setIntakeMode("extract")}
            className={`inline-flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition ${
              intakeMode === "extract"
                ? "bg-white text-slate-900 shadow-sm"
                : "text-slate-600 hover:text-slate-900"
            }`}
          >
            <FileText className="h-3.5 w-3.5 text-[#2F6B4F]" />
            Extract From Text / AI
          </button>
          <button
            type="button"
            onClick={() => setIntakeMode("manual")}
            className={`inline-flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition ${
              intakeMode === "manual"
                ? "bg-white text-slate-900 shadow-sm"
                : "text-slate-600 hover:text-slate-900"
            }`}
          >
            <Edit3 className="h-3.5 w-3.5 text-[#2F6B4F]" />
            Enter Referral Manually
          </button>
        </div>
      </div>

      {intakeMode === "extract" ? (
        <>
          {/* Demo Mode Scenarios Bar */}
          <div className="bg-[#FBF6EE] border border-[#E5DFD1] rounded-xl p-4 sm:p-5 space-y-3">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <div className="flex items-center gap-2">
                <PlayCircle className="h-4 w-4 text-[#2F6B4F]" />
                <h2 className="text-xs font-bold uppercase tracking-wider text-[#1E4634]">
                  SIH Demo Mode — Synthetic Scenarios
                </h2>
              </div>
              <span className="text-[11px] font-medium bg-[#2F6B4F]/10 text-[#1E4634] px-2.5 py-0.5 rounded-full">
                Synthetic Demo Data — For Demonstration Only
              </span>
            </div>
            <p className="text-xs text-slate-600">
              Click any preset case to populate the referral note. The complete extraction, validation, and scoring pipeline will execute live.
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-2 pt-1">
              {DEMO_SCENARIOS.map((s, i) => (
                <button
                  key={s.id}
                  type="button"
                  data-testid={i === 0 ? TEST_IDS.loadSampleBtn : `${TEST_IDS.loadSampleBtn}-${i}`}
                  disabled={aiMutation.isPending}
                  onClick={() => loadScenario(s)}
                  className={`text-left p-2.5 rounded-lg border transition text-xs ${
                    activeScenario?.id === s.id && text === s.text
                      ? "border-[#2F6B4F] bg-[#F1F7F2] font-semibold text-[#1E4634]"
                      : "border-[#E5DFD1] bg-white hover:bg-slate-50 text-slate-700"
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-medium">
                    <Sparkles className="h-3 w-3 text-[#2F6B4F] shrink-0" />
                    <span>{s.label}</span>
                  </div>
                  <div className="text-[11px] text-slate-500 mt-0.5 line-clamp-1">{s.description}</div>
                </button>
              ))}
            </div>
          </div>

          <div className="bg-white border border-slate-200/80 rounded-xl shadow-sm p-5 sm:p-6 space-y-4">
            <label htmlFor="referral" className="block text-sm font-medium text-slate-700">
              Raw Referral Note
            </label>
            <textarea
              id="referral"
              data-testid={TEST_IDS.referralTextInput}
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                if (activeScenario && e.target.value !== activeScenario.text) {
                  setActiveScenario(null);
                }
              }}
              disabled={aiMutation.isPending}
              rows={12}
              placeholder="Paste the referral note as written by the referring clinician or select a demo scenario above…"
              className="w-full rounded-lg border border-[#E5DFD1] bg-white focus:border-[#2F6B4F] focus:ring-2 focus:ring-[#2F6B4F]/15 outline-none px-4 py-3 text-sm font-mono resize-y disabled:bg-slate-50"
            />

            <div className="flex flex-wrap items-center gap-3 justify-between">
              <div className="text-xs text-slate-500 max-w-md flex items-center gap-1.5">
                <ShieldCheck className="h-4 w-4 text-[#2F6B4F] shrink-0" />
                <span>AI assists extraction. Rules validate completeness. Clinicians decide.</span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  data-testid={TEST_IDS.resetBtn}
                  disabled={aiMutation.isPending || text.length === 0}
                  onClick={() => {
                    setText("");
                    setActiveScenario(null);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white hover:bg-slate-50 px-3 py-2 text-sm font-medium text-slate-700 disabled:opacity-50 transition"
                >
                  <RotateCcw className="h-4 w-4" /> Reset
                </button>
                <button
                  type="button"
                  data-testid={TEST_IDS.analyzeButton}
                  disabled={disabledAi}
                  onClick={() => aiMutation.mutate(text.trim())}
                  className="inline-flex items-center gap-2 rounded-full bg-[#2F6B4F] hover:bg-[#1E4634] text-white px-5 py-2.5 text-sm font-semibold shadow-sm disabled:opacity-60 transition"
                >
                  {aiMutation.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowRight className="h-4 w-4" />}
                  {aiMutation.isPending ? "Processing Referral…" : "Analyze Referral"}
                </button>
              </div>
            </div>

            {aiMutation.isPending && (
              <div data-testid={TEST_IDS.processingIndicator} className="rounded-lg border border-[#D4E1D6] bg-[#F1F7F2] p-4 space-y-2">
                <div className="flex items-center gap-2 text-[#1E4634] text-sm font-medium">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Contacting ClinBridge backend…
                </div>
                <ul className="text-xs text-[#1E4634]/80 space-y-1">
                  {STAGES.map((label, i) => (
                    <li key={label} className="flex items-center gap-2">
                      <span
                        className={`inline-block h-1.5 w-1.5 rounded-full ${
                          i < stage ? "bg-[#2F6B4F]" : i === stage ? "bg-[#2F6B4F] animate-pulse" : "bg-slate-300"
                        }`}
                      />
                      <span className={i <= stage ? "text-[#1E4634] font-medium" : "text-slate-500"}>{label}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {aiMutation.isError && !aiMutation.isPending && (
              <div data-testid={TEST_IDS.submitError} className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800 flex gap-2">
                <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />
                <div>
                  <div className="font-medium">Unable to analyze referral.</div>
                  <div className="text-rose-700/90 mt-0.5">
                    {aiMutation.error?.response?.data?.detail || aiMutation.error?.message || "Please try again in a moment."}
                  </div>
                </div>
              </div>
            )}
          </div>
        </>
      ) : (
        /* Manual Structured Clinical Intake Form */
        <div className="bg-white border border-slate-200/80 rounded-xl shadow-sm p-6 space-y-6">
          <div className="border-b border-slate-100 pb-4">
            <h2 className="text-lg font-bold text-slate-900 flex items-center gap-2">
              <User className="h-5 w-5 text-[#2F6B4F]" />
              Direct Clinical Intake Form
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Enter structured patient and referral information directly. Deterministic validation, quality scoring, and SBAR generation run immediately.
            </p>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              manualMutation.mutate(manualForm);
            }}
            className="space-y-6"
          >
            {/* Section 1: Patient Link & Demographics */}
            <div className="space-y-4">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">1. Patient Information</h3>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Link Registered Patient (Optional)</label>
                  <select
                    value={manualForm.patient_id}
                    onChange={(e) => handlePatientSelect(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 text-xs px-3 py-2 bg-white outline-none focus:border-[#2F6B4F]"
                  >
                    <option value="">-- Manual Demographics --</option>
                    {patients.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({p.gender || "Unk"}, {p.age || "?"}y)
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Patient Age</label>
                  <input
                    type="number"
                    placeholder="e.g. 67"
                    value={manualForm.patient_age}
                    onChange={(e) => setManualForm({ ...manualForm, patient_age: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 text-xs px-3 py-2 outline-none focus:border-[#2F6B4F]"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Patient Sex</label>
                  <select
                    value={manualForm.patient_sex}
                    onChange={(e) => setManualForm({ ...manualForm, patient_sex: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 text-xs px-3 py-2 bg-white outline-none focus:border-[#2F6B4F]"
                  >
                    <option value="">Unspecified</option>
                    <option value="female">Female</option>
                    <option value="male">Male</option>
                    <option value="other">Other</option>
                  </select>
                </div>
              </div>
            </div>

            {/* Section 2: Situation */}
            <div className="space-y-4 pt-2 border-t border-slate-100">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700 flex items-center gap-1.5">
                <Heart className="h-4 w-4 text-[#2F6B4F]" /> 2. Situation
              </h3>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div className="sm:col-span-2">
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Reason for Referral <span className="text-rose-500">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Exertional chest pain CCS Class II for 3 weeks"
                    value={manualForm.reason_for_referral}
                    onChange={(e) => setManualForm({ ...manualForm, reason_for_referral: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 text-xs px-3 py-2 outline-none focus:border-[#2F6B4F]"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Documented Urgency</label>
                  <select
                    value={manualForm.urgency_documented}
                    onChange={(e) => setManualForm({ ...manualForm, urgency_documented: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 text-xs px-3 py-2 bg-white outline-none focus:border-[#2F6B4F]"
                  >
                    <option value="routine">Routine</option>
                    <option value="urgent">Urgent</option>
                    <option value="emergency">Emergency</option>
                  </select>
                </div>
              </div>
            </div>

            {/* Section 3: Background */}
            <div className="space-y-4 pt-2 border-t border-slate-100">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">3. Background</h3>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Clinical History</label>
                <textarea
                  rows={2}
                  placeholder="e.g. Hypertension (10 yrs), Type 2 Diabetes"
                  value={manualForm.clinical_history}
                  onChange={(e) => setManualForm({ ...manualForm, clinical_history: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 text-xs px-3 py-2 outline-none focus:border-[#2F6B4F]"
                />
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Medications (comma-separated)</label>
                  <input
                    type="text"
                    placeholder="e.g. Amlodipine 5mg OD, Metformin 500mg BD"
                    value={manualForm.medications}
                    onChange={(e) => setManualForm({ ...manualForm, medications: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 text-xs px-3 py-2 outline-none focus:border-[#2F6B4F]"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Allergies (comma-separated)</label>
                  <input
                    type="text"
                    placeholder="e.g. Penicillin, Sulfa drugs"
                    value={manualForm.allergies}
                    onChange={(e) => setManualForm({ ...manualForm, allergies: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 text-xs px-3 py-2 outline-none focus:border-[#2F6B4F]"
                  />
                </div>
              </div>
            </div>

            {/* Section 4: Assessment & Vitals */}
            <div className="space-y-4 pt-2 border-t border-slate-100">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700 flex items-center gap-1.5">
                <Stethoscope className="h-4 w-4 text-[#2F6B4F]" /> 4. Assessment & Vitals
              </h3>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Blood Pressure</label>
                  <input
                    type="text"
                    placeholder="e.g. 130/80"
                    value={manualForm.bp}
                    onChange={(e) => setManualForm({ ...manualForm, bp: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 text-xs px-3 py-2 outline-none focus:border-[#2F6B4F]"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Heart Rate (bpm)</label>
                  <input
                    type="text"
                    placeholder="e.g. 72"
                    value={manualForm.hr}
                    onChange={(e) => setManualForm({ ...manualForm, hr: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 text-xs px-3 py-2 outline-none focus:border-[#2F6B4F]"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">SpO2 (%)</label>
                  <input
                    type="text"
                    placeholder="e.g. 98%"
                    value={manualForm.spo2}
                    onChange={(e) => setManualForm({ ...manualForm, spo2: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 text-xs px-3 py-2 outline-none focus:border-[#2F6B4F]"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Temp</label>
                  <input
                    type="text"
                    placeholder="e.g. 98.4 F"
                    value={manualForm.temp}
                    onChange={(e) => setManualForm({ ...manualForm, temp: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 text-xs px-3 py-2 outline-none focus:border-[#2F6B4F]"
                  />
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Working Diagnosis</label>
                  <input
                    type="text"
                    placeholder="e.g. Angina pectoris / CCS II"
                    value={manualForm.diagnosis_documented}
                    onChange={(e) => setManualForm({ ...manualForm, diagnosis_documented: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 text-xs px-3 py-2 outline-none focus:border-[#2F6B4F]"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Investigations (comma-separated)</label>
                  <input
                    type="text"
                    placeholder="e.g. ECG normal sinus, Troponin T negative"
                    value={manualForm.investigations}
                    onChange={(e) => setManualForm({ ...manualForm, investigations: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 text-xs px-3 py-2 outline-none focus:border-[#2F6B4F]"
                  />
                </div>
              </div>
            </div>

            {/* Section 5: Recommendation & Routing */}
            <div className="space-y-4 pt-2 border-t border-slate-100">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700 flex items-center gap-1.5">
                <Building2 className="h-4 w-4 text-[#2F6B4F]" /> 5. Recommendation & Routing
              </h3>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Target Facility / Clinic</label>
                  <select
                    value={manualForm.target_clinic_id}
                    onChange={(e) => setManualForm({ ...manualForm, target_clinic_id: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 text-xs px-3 py-2 bg-white outline-none focus:border-[#2F6B4F]"
                  >
                    <option value="">-- Select Destination Facility --</option>
                    {clinics.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name} ({c.locality})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Assign Clinician</label>
                  <select
                    value={manualForm.assigned_clinician_id}
                    onChange={(e) => setManualForm({ ...manualForm, assigned_clinician_id: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 text-xs px-3 py-2 bg-white outline-none focus:border-[#2F6B4F]"
                  >
                    <option value="">-- Unassigned (Triage Pool) --</option>
                    {doctors.map((d) => (
                      <option key={d.id} value={d.name}>
                        {d.name} ({d.specialization})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Referring Physician Contact</label>
                  <input
                    type="text"
                    placeholder="e.g. Dr. Deshmukh (+91 98220 11234)"
                    value={manualForm.referring_physician_contact}
                    onChange={(e) => setManualForm({ ...manualForm, referring_physician_contact: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 text-xs px-3 py-2 outline-none focus:border-[#2F6B4F]"
                  />
                </div>
              </div>
            </div>

            <div className="flex items-center justify-end gap-3 pt-4 border-t border-slate-100">
              <button
                type="button"
                onClick={() =>
                  setManualForm({
                    patient_id: "",
                    patient_age: "",
                    patient_sex: "",
                    reason_for_referral: "",
                    urgency_documented: "routine",
                    clinical_history: "",
                    medications: "",
                    allergies: "",
                    bp: "",
                    hr: "",
                    spo2: "",
                    temp: "",
                    investigations: "",
                    diagnosis_documented: "",
                    imaging: "",
                    destination_text: "",
                    target_clinic_id: "",
                    target_department_id: "",
                    assigned_clinician_id: "",
                    referring_physician_contact: "",
                    treatment_documented: "",
                  })
                }
                className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white hover:bg-slate-50 px-3 py-2 text-xs font-medium text-slate-700"
              >
                <RotateCcw className="h-3.5 w-3.5" /> Clear Form
              </button>
              <button
                type="submit"
                disabled={disabledManual}
                className="inline-flex items-center gap-2 rounded-full bg-[#2F6B4F] hover:bg-[#1E4634] text-white px-5 py-2.5 text-xs font-semibold shadow-sm disabled:opacity-60 transition"
              >
                {manualMutation.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowRight className="h-4 w-4" />}
                {manualMutation.isPending ? "Creating Referral…" : "Submit Structured Referral"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

