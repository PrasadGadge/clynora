import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { AlertTriangle, ArrowLeft, ArrowRight, Check, CircleAlert, FileText, Loader2, ShieldCheck, Sparkles, Stethoscope, UserRound, ClipboardCheck } from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import {
  createReferral, createManualReferral, runDemoScenario, previewReferral,
  previewManualReferral, previewDemoScenario, listDemoScenarios,
  listPatients, listClinics, listDoctors, getErrorMessage,
} from "../lib/api";
import { canCreateReferrals } from "./referralOperations";

const STEPS = ["Intake method", "Patient & destination", "Clinical information", "Structure information", "Validation review", "Final review"];
const EMPTY_FORM = {
  patient_id: "", patient_age: "", patient_sex: "", reason_for_referral: "", urgency_documented: "",
  clinical_history: "", medications: "", allergies: "", bp: "", hr: "", spo2: "", temp: "",
  investigations: "", diagnosis_documented: "", imaging: "", destination_text: "", target_clinic_id: "",
  target_department_id: "", origin_facility_id: "", assigned_clinician_id: "", referring_physician_contact: "", treatment_documented: "",
};

const splitList = (value) => value.split(",").map((item) => item.trim()).filter(Boolean);
const toManualPayload = (form) => ({
  patient_id: form.patient_id || null,
  patient_age: form.patient_age ? Number.parseInt(form.patient_age, 10) : null,
  patient_sex: form.patient_sex || null,
  reason_for_referral: form.reason_for_referral.trim() || null,
  urgency_documented: form.urgency_documented || null,
  urgency_source: form.urgency_documented ? "document" : "not_documented",
  clinical_history: form.clinical_history.trim() || null,
  medications: splitList(form.medications), allergies: splitList(form.allergies),
  vitals: { blood_pressure: form.bp || null, heart_rate: form.hr || null, spo2: form.spo2 || null, temperature: form.temp || null },
  investigations: splitList(form.investigations), diagnosis_documented: form.diagnosis_documented || null,
  imaging: splitList(form.imaging), destination_text: form.destination_text || null,
  target_clinic_id: form.target_clinic_id || null, target_department_id: form.target_department_id || null,
  origin_facility_id: form.origin_facility_id || null,
  assigned_clinician_id: form.assigned_clinician_id || null,
  referring_physician_contact: form.referring_physician_contact || null,
  treatment_documented: form.treatment_documented || null,
});

function Field({ label, required, hint, children }) {
  return <label className="block min-w-0 text-sm font-medium text-slate-700">
    <span className="mb-1.5 block">{label}{required && <span className="ml-1 text-rose-700" aria-label="required">*</span>}</span>
    {children}
    {hint && <span className="mt-1 block text-xs font-normal text-slate-500">{hint}</span>}
  </label>;
}

const controlClass = "w-full min-h-11 rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 outline-none transition focus:border-[#2F6B4F] focus:ring-2 focus:ring-[#2F6B4F]/20 disabled:bg-slate-100";
const panelClass = "rounded-xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6";

export default function NewReferralPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [step, setStep] = useState(0);
  const [method, setMethod] = useState("");
  const [text, setText] = useState("");
  const [scenarioId, setScenarioId] = useState("");
  const [form, setForm] = useState(EMPTY_FORM);
  const [preview, setPreview] = useState(null);
  const [formError, setFormError] = useState("");

  useEffect(() => {
    if (process.env.NODE_ENV !== "test") window.scrollTo({ top: 0, behavior: "instant" });
  }, [step]);

  const patientsQuery = useQuery({ queryKey: ["patients"], queryFn: listPatients, enabled: step === 1 && method === "manual" });
  const clinicsQuery = useQuery({ queryKey: ["clinics"], queryFn: () => listClinics(), enabled: step === 1 && method === "manual" });
  const doctorsQuery = useQuery({ queryKey: ["doctors"], queryFn: listDoctors, enabled: step === 1 && method === "manual" });
  const scenariosQuery = useQuery({ queryKey: ["demo-scenarios"], queryFn: listDemoScenarios, enabled: method === "demo" && step <= 3, retry: false });

  const previewMutation = useMutation({
    mutationFn: () => method === "manual"
      ? previewManualReferral(toManualPayload(form))
      : method === "demo" ? previewDemoScenario(scenarioId) : previewReferral(text.trim()),
    onSuccess: (result) => { setPreview(result); setStep(4); setFormError(""); },
  });
  const submitMutation = useMutation({
    mutationFn: async () => method === "manual"
      ? createManualReferral(toManualPayload(form))
      : method === "demo" ? (await runDemoScenario(scenarioId)).referral
        : createReferral(text.trim(), preview?.analysis_token || null),
    onSuccess: (record) => {
      queryClient.invalidateQueries({ queryKey: ["referrals"] });
      queryClient.setQueryData(["referral", record.referral_id], record);
      toast.success(`Referral ${record.referral_id} created`);
      navigate(`/app/referrals/${record.referral_id}`);
    },
  });

  const scenarios = useMemo(() => scenariosQuery.data?.scenarios || [], [scenariosQuery.data]);
  const selectedScenario = useMemo(() => scenarios.find((scenario) => scenario.id === scenarioId), [scenarios, scenarioId]);
  const linkedPatient = (patientsQuery.data || []).find((patient) => patient.id === form.patient_id);
  const originClinic = (clinicsQuery.data || []).find((clinic) => clinic.id === form.origin_facility_id);
  const destinationClinic = (clinicsQuery.data || []).find((clinic) => clinic.id === form.target_clinic_id);
  const assignedDoctor = (doctorsQuery.data || []).find((doctor) => doctor.id === form.assigned_clinician_id);
  const destinationDoctors = (doctorsQuery.data || []).filter((doctor) => !form.target_clinic_id || doctor.clinic_id === form.target_clinic_id);
  const setField = (name, value) => { setForm((current) => ({ ...current, [name]: value })); setPreview(null); };
  const goTo = (next) => { setFormError(""); setStep(next); };

  const validateStep = () => {
    if (step === 0 && !method) return "Choose an intake method to continue.";
    if (step === 1 && method === "manual") {
      if (form.patient_age && (!Number.isInteger(Number(form.patient_age)) || Number(form.patient_age) < 0 || Number(form.patient_age) > 130)) return "Enter a valid age between 0 and 130, or leave it undocumented.";
    }
    if (step === 2 && method === "manual" && !form.reason_for_referral.trim()) return "Enter the reason for referral before continuing.";
    if (step === 2 && method === "text" && !text.trim()) return "Add the referral text before continuing.";
    if (step === 2 && method === "demo" && !scenarioId) return "Choose a synthetic scenario before continuing.";
    return "";
  };

  const nextStep = () => {
    const error = validateStep();
    if (error) { setFormError(error); return; }
    setFormError("");
    if (step === 3) { previewMutation.mutate(); return; }
    goTo(Math.min(step + 1, STEPS.length - 1));
  };

  if (!canCreateReferrals(user?.role)) {
    return <div className={panelClass} role="alert"><h1 className="text-xl font-semibold text-slate-900">Referral creation is unavailable</h1><p className="mt-2 text-sm text-slate-600">Your account role does not have permission to create referrals. Contact an administrator if you need this access.</p></div>;
  }

  const extracted = preview?.extracted;
  const validation = preview?.validation;
  const missing = validation?.missing_fields || [];
  const conflicts = validation?.potential_conflicts || [];
  const submitError = submitMutation.isError ? getErrorMessage(submitMutation.error, "Unable to create referral.") : "";
  const previewError = previewMutation.isError ? getErrorMessage(previewMutation.error, "Unable to prepare the referral review.") : "";

  return <main className="mx-auto w-full max-w-5xl space-y-6 pb-8" data-testid="new-referral-root">
    <header className="flex flex-col gap-2 border-b border-slate-200 pb-5 sm:flex-row sm:items-end sm:justify-between">
      <div><p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#2F6B4F]">Referral intake</p><h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-950 sm:text-3xl">Create a referral</h1><p className="mt-1.5 max-w-2xl text-sm text-slate-600">Collect the documented information, review system findings, then confirm creation.</p></div>
      <div className="text-sm text-slate-500">Signed in as <span className="font-medium text-slate-700">{user?.fullName || user?.username}</span></div>
    </header>

    <nav aria-label="Referral creation progress" className="pb-1">
      <div className="space-y-2 sm:hidden">
        <div className="flex items-center justify-between gap-3 text-xs">
          <span className="shrink-0 font-medium text-slate-500">Step {step + 1} of {STEPS.length}</span>
          <span className="text-right font-semibold text-slate-800">{STEPS[step]}</span>
        </div>
        <div className="h-1.5 overflow-hidden rounded-full bg-slate-200" role="progressbar" aria-label="Referral creation progress" aria-valuemin={1} aria-valuemax={STEPS.length} aria-valuenow={step + 1}>
          <span className="block h-full rounded-full bg-[#2F6B4F]" style={{ width: `${((step + 1) / STEPS.length) * 100}%` }} />
        </div>
      </div>
      <ol className="hidden min-w-[680px] items-center sm:flex">
        {STEPS.map((label, index) => <li key={label} className="flex flex-1 items-center last:flex-none">
          <button type="button" onClick={() => index < step && goTo(index)} disabled={index >= step} aria-current={index === step ? "step" : undefined} className="group flex items-center gap-2 text-left disabled:cursor-default">
            <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full border text-xs font-semibold ${index < step ? "border-[#2F6B4F] bg-[#2F6B4F] text-white" : index === step ? "border-[#2F6B4F] bg-white text-[#1E4634] ring-4 ring-[#2F6B4F]/10" : "border-slate-300 bg-white text-slate-500"}`}>{index < step ? <Check className="h-4 w-4" /> : index + 1}</span>
            <span className={`hidden text-xs font-medium sm:block ${index === step ? "text-slate-900" : index < step ? "text-[#1E4634]" : "text-slate-500"}`}>{label}</span>
          </button>{index < STEPS.length - 1 && <span className={`mx-2 h-px flex-1 ${index < step ? "bg-[#2F6B4F]" : "bg-slate-200"}`} />}
        </li>)}
      </ol>
    </nav>

    <section className={panelClass} aria-labelledby="step-title" aria-live="polite">
      <div className="mb-5 flex items-start gap-3 border-b border-slate-100 pb-4"><span className="flex h-10 w-10 items-center justify-center rounded-lg bg-[#F1F7F2] text-[#2F6B4F]">{step < 2 ? <UserRound className="h-5 w-5" /> : step < 4 ? <Stethoscope className="h-5 w-5" /> : <ClipboardCheck className="h-5 w-5" />}</span><div><p className="text-xs font-medium text-slate-500">Step {step + 1} of {STEPS.length}</p><h2 id="step-title" tabIndex="-1" className="text-lg font-semibold text-slate-900 focus:outline-none">{STEPS[step]}</h2></div></div>

      {step === 0 && <div className="space-y-4">
        <p className="text-sm text-slate-600">Choose how you want to prepare the referral. You can review the structured result before anything is saved.</p>
        <div className="grid gap-3 md:grid-cols-3">
          {[
            { id: "manual", title: "Manual referral", body: "Enter supported patient, routing, and clinical fields directly.", icon: <Stethoscope className="h-5 w-5" /> },
            { id: "text", title: "Unstructured referral", body: "Review a note and optionally use the configured extraction provider. External processing depends on privacy checks and provider configuration.", icon: <FileText className="h-5 w-5" /> },
            { id: "demo", title: "Synthetic demo scenario", body: "Explore deterministic scenarios with synthetic data. No live AI model is used.", icon: <Sparkles className="h-5 w-5" /> },
          ].map((item) => <button key={item.id} type="button" onClick={() => { setMethod(item.id); setPreview(null); setFormError(""); }} aria-pressed={method === item.id} className={`min-h-36 rounded-xl border p-4 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2F6B4F] focus-visible:ring-offset-2 ${method === item.id ? "border-[#2F6B4F] bg-[#F5F9F5] ring-1 ring-[#2F6B4F]" : "border-slate-200 bg-white hover:border-slate-400 hover:bg-slate-50"}`}><span className="mb-3 flex h-9 w-9 items-center justify-center rounded-lg bg-slate-100 text-[#2F6B4F]">{item.icon}</span><span className="block text-sm font-semibold text-slate-900">{item.title}</span><span className="mt-1 block text-xs leading-5 text-slate-600">{item.body}</span></button>)}
        </div>
        {method === "demo" && <div className="rounded-lg border border-amber-200 bg-amber-50 p-4"><div className="flex items-start gap-2"><ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-amber-800" /><div><p className="text-sm font-semibold text-amber-950">Synthetic environment · deterministic processing</p><p className="mt-1 text-xs leading-5 text-amber-900">Uses synthetic scenario data only and is available to demo-authorized accounts. No real patient information or external AI processing is used.</p></div></div>{scenariosQuery.isLoading && <p className="mt-3 text-xs text-slate-600">Loading available scenarios…</p>}{scenariosQuery.isError && <p role="alert" className="mt-3 text-xs text-rose-800">{getErrorMessage(scenariosQuery.error, "Demo scenarios are unavailable for this account.")}</p>}{scenarios.length > 0 && <div className="mt-4 grid gap-2 sm:grid-cols-2">{scenarios.map((scenario) => <button key={scenario.id} type="button" onClick={() => setScenarioId(scenario.id)} aria-pressed={scenarioId === scenario.id} className={`rounded-lg border px-3 py-3 text-left text-sm ${scenarioId === scenario.id ? "border-[#2F6B4F] bg-white ring-1 ring-[#2F6B4F]" : "border-amber-200 bg-white hover:border-slate-400"}`}><span className="block font-medium text-slate-900">{scenario.label}</span><span className="mt-1 block text-xs leading-5 text-slate-600">{scenario.description || "Synthetic scenario demonstrates structured referral review."}</span><span className="mt-2 block text-[11px] font-semibold text-amber-800">Synthetic · deterministic</span></button>)}</div>}</div>}
      </div>}

      {step === 1 && method === "manual" && <div className="space-y-7">
        <section><h3 className="text-sm font-semibold text-slate-900">Patient information</h3><p className="mb-4 mt-1 text-xs text-slate-500">Enter only documented details. Unknown information can remain blank.</p><div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Field label="Link an authorized patient record" hint="Optional. The backend checks access when you continue."><select className={controlClass} value={form.patient_id} onChange={(e) => { const id = e.target.value; const patient = (patientsQuery.data || []).find((p) => p.id === id); setForm((current) => ({ ...current, patient_id: id, patient_age: patient?.age ? String(patient.age) : current.patient_age, patient_sex: patient?.sex?.toLowerCase() || current.patient_sex, clinical_history: patient?.medical_history || current.clinical_history })); setPreview(null); }}><option value="">No linked record</option>{(patientsQuery.data || []).map((patient) => <option key={patient.id} value={patient.id}>{patient.name} · {patient.age} years</option>)}</select></Field>
          <Field label="Age"><input className={controlClass} type="number" min="0" max="130" value={form.patient_age} onChange={(e) => setField("patient_age", e.target.value)} placeholder="Not documented" /></Field>
          <Field label="Sex"><select className={controlClass} value={form.patient_sex} onChange={(e) => setField("patient_sex", e.target.value)}><option value="">Not documented</option><option value="female">Female</option><option value="male">Male</option><option value="other">Other</option></select></Field>
        </div></section>
        <section className="border-t border-slate-100 pt-5"><h3 className="text-sm font-semibold text-slate-900">Referral destination</h3><p className="mb-4 mt-1 text-xs text-slate-500">Choose a directory entry or describe the destination when no directory match is available.</p><div className="grid gap-4 sm:grid-cols-2">
          <Field label="Referring facility"><select className={controlClass} value={form.origin_facility_id} onChange={(e) => setField("origin_facility_id", e.target.value)}><option value="">Not specified</option>{(clinicsQuery.data || []).map((clinic) => <option key={clinic.id} value={clinic.id}>{clinic.name} · {clinic.locality}</option>)}</select></Field>
          <Field label="Receiving facility"><select className={controlClass} value={form.target_clinic_id} onChange={(e) => { const clinicId = e.target.value; setForm((current) => ({ ...current, target_clinic_id: clinicId, assigned_clinician_id: "" })); setPreview(null); }}><option value="">Select a facility</option>{(clinicsQuery.data || []).map((clinic) => <option key={clinic.id} value={clinic.id}>{clinic.name} · {clinic.locality}</option>)}</select></Field>
          <Field label="Receiving clinician" hint="Optional assignment. Select a facility to filter clinicians to that directory entry."><select className={controlClass} value={form.assigned_clinician_id} disabled={!form.target_clinic_id} onChange={(e) => setField("assigned_clinician_id", e.target.value)}><option value="">{form.target_clinic_id ? "Leave unassigned" : "Select a facility first"}</option>{destinationDoctors.map((doctor) => <option key={doctor.id} value={doctor.id}>{doctor.name} · {doctor.specialization}</option>)}</select></Field>
          <Field label="Destination or specialty"><input className={controlClass} value={form.destination_text} onChange={(e) => setField("destination_text", e.target.value)} placeholder="e.g. Cardiology" /></Field>
          <Field label="Referring clinician contact"><input className={controlClass} value={form.referring_physician_contact} onChange={(e) => setField("referring_physician_contact", e.target.value)} placeholder="Documented name or contact" /></Field>
        </div></section>
        {(patientsQuery.isError || clinicsQuery.isError || doctorsQuery.isError) && <p role="alert" className="text-sm text-rose-800">A directory could not be loaded. You may continue with fields available to your account or retry by revisiting this step.</p>}
      </div>}

      {step === 1 && method !== "manual" && <div className="rounded-lg bg-slate-50 p-4 text-sm text-slate-700">{method === "demo" ? <><strong>{selectedScenario?.label || "Choose a synthetic scenario"}</strong><p className="mt-1 text-xs text-slate-600">The scenario is fixed and deterministic. Patient and referral details are synthetic.</p></> : <>The source note and any extracted values remain reviewable in the next steps. External AI processing is optional and governed by the configured privacy gateway and provider.</>}</div>}

      {step === 2 && method === "manual" && <div className="space-y-7">
        <section><h3 className="text-sm font-semibold text-slate-900">Presenting complaint</h3><div className="mt-4 grid gap-4 sm:grid-cols-3"><div className="sm:col-span-2"><Field label="Reason for referral" required><input className={controlClass} value={form.reason_for_referral} onChange={(e) => setField("reason_for_referral", e.target.value)} maxLength={2000} placeholder="Document the reason for referral" /></Field></div><Field label="Documented urgency" hint="Leave blank when urgency is not stated."><select className={controlClass} value={form.urgency_documented} onChange={(e) => setField("urgency_documented", e.target.value)}><option value="">Not documented</option><option value="routine">Routine</option><option value="urgent">Urgent</option><option value="emergency">Emergency</option></select></Field></div></section>
        <section className="border-t border-slate-100 pt-5"><h3 className="text-sm font-semibold text-slate-900">Clinical background</h3><div className="mt-4 grid gap-4"><Field label="Relevant history"><textarea className={controlClass} rows="3" value={form.clinical_history} onChange={(e) => setField("clinical_history", e.target.value)} placeholder="Medical history documented in the referral" /></Field><div className="grid gap-4 sm:grid-cols-2"><Field label="Medications" hint="Separate entries with commas. Leave blank if not documented."><textarea className={controlClass} rows="2" value={form.medications} onChange={(e) => setField("medications", e.target.value)} placeholder="Medication and documented dose" /></Field><Field label="Allergies" hint="Blank means not documented; it does not mean no known allergies."><textarea className={controlClass} rows="2" value={form.allergies} onChange={(e) => setField("allergies", e.target.value)} placeholder="Documented allergy or reaction" /></Field></div></div></section>
        <section className="border-t border-slate-100 pt-5"><h3 className="text-sm font-semibold text-slate-900">Assessment and reports</h3><div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{[["bp","Blood pressure","e.g. 130/80 mmHg"],["hr","Heart rate","Use source units"],["spo2","SpO₂","Use source units"],["temp","Temperature","Include unit when documented"]].map(([key,label,placeholder])=><Field key={key} label={label}><input className={controlClass} value={form[key]} onChange={(e)=>setField(key,e.target.value)} placeholder={placeholder}/></Field>)}</div><div className="mt-4 grid gap-4 sm:grid-cols-2"><Field label="Investigations"><textarea className={controlClass} rows="2" value={form.investigations} onChange={(e)=>setField("investigations",e.target.value)} placeholder="Separate documented reports with commas"/></Field><Field label="Imaging"><textarea className={controlClass} rows="2" value={form.imaging} onChange={(e)=>setField("imaging",e.target.value)} placeholder="Separate documented reports with commas"/></Field><Field label="Diagnosis documented"><input className={controlClass} value={form.diagnosis_documented} onChange={(e)=>setField("diagnosis_documented",e.target.value)} placeholder="Only if documented by the referring clinician"/></Field><Field label="Treatment documented"><input className={controlClass} value={form.treatment_documented} onChange={(e)=>setField("treatment_documented",e.target.value)} placeholder="Only if documented"/></Field></div></section>
      </div>}

      {step === 2 && method === "text" && <div className="space-y-4"><Field label="Original referral text" required hint="Maximum 20,000 characters. Avoid including direct identifiers unless your organization has approved this processing path."><textarea className={`${controlClass} min-h-64 font-mono text-sm`} maxLength={20000} value={text} onChange={(e) => { setText(e.target.value); setPreview(null); }} placeholder="Paste the source referral text…" /></Field><div className="flex items-start gap-2 rounded-lg border border-blue-200 bg-blue-50 p-3 text-xs leading-5 text-blue-950"><ShieldCheck className="mt-0.5 h-4 w-4 shrink-0"/><span>External AI extraction is optional. The configured privacy gateway and provider policy apply when you request a preview. Review all extracted information before submission.</span></div></div>}

      {step === 2 && method === "demo" && <div className="space-y-3"><div className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950"><strong>Synthetic scenario selected</strong><p className="mt-1 text-xs leading-5">{selectedScenario?.label || "Select a scenario in the first step."} Deterministic scenario processing does not call an external AI model.</p></div></div>}

      {step === 3 && <div className="space-y-5">
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-4"><h3 className="text-sm font-semibold text-slate-900">Information processing</h3><p className="mt-1 text-sm text-slate-600">{method === "manual" ? "The backend will apply deterministic validation and prepare a draft SBAR from the information you entered." : method === "demo" ? "The selected synthetic case will be processed deterministically using the existing demo scenario service." : "The configured extraction service will structure the note. Provider errors are shown directly and do not create a referral."}</p></div>
        {method === "text" && <div className="max-h-56 overflow-auto whitespace-pre-wrap rounded-lg border border-slate-200 bg-white p-4 font-mono text-xs leading-5 text-slate-700">{text || "No source text entered."}</div>}
        {method === "demo" && <div className="rounded-lg border border-amber-200 bg-amber-50 p-4"><p className="text-sm font-semibold text-amber-950">{selectedScenario?.label}</p><p className="mt-1 text-xs leading-5 text-amber-900">{selectedScenario?.description || "Synthetic scenario demonstrates structured referral review."}</p><p className="mt-2 text-[11px] font-semibold text-amber-900">Synthetic data · deterministic processing · no real patient records</p></div>}
        <button type="button" onClick={() => previewMutation.mutate()} disabled={previewMutation.isPending || (method === "text" && !text.trim()) || (method === "demo" && !scenarioId)} className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-[#2F6B4F] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#1E4634] disabled:cursor-not-allowed disabled:opacity-60">{previewMutation.isPending ? <Loader2 className="h-4 w-4 animate-spin"/> : <Sparkles className="h-4 w-4"/>}{previewMutation.isPending ? "Preparing review…" : "Structure and review information"}</button>
        {previewError && <div role="alert" className="flex gap-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-900"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0"/><span>{previewError}</span></div>}
      </div>}

      {step === 4 && preview && <div className="space-y-5">
        <div className="grid gap-4 lg:grid-cols-2"><div className="rounded-lg border border-slate-200 p-4"><h3 className="text-sm font-semibold text-slate-900">{method === "manual" ? "Manual intake narrative" : "Original referral source"}</h3><p className="mt-1 text-xs text-slate-500">{method === "manual" ? "Backend-generated summary from the entered structured fields." : method === "demo" ? "Synthetic source text from the selected deterministic scenario." : "Source text provided for optional extraction; check every structured value against it."}</p><pre className="mt-3 max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-md bg-slate-50 p-3 font-mono text-xs leading-5 text-slate-700">{preview.raw_text}</pre></div><div className="rounded-lg border border-slate-200 p-4"><h3 className="text-sm font-semibold text-slate-900">Review status</h3><p className="mt-2 text-sm text-slate-700">{method === "demo" ? "Deterministic synthetic scenario output; no model used." : method === "manual" ? "Structured manual entry; no extraction model used." : "Extraction output is available for clinician review."}</p><p className="mt-2 text-xs text-slate-500">Evidence excerpts are heuristic and do not verify the clinical meaning of the extracted value.</p></div></div>
        {preview.privacy?.processed_locally && <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950"><p className="font-semibold">Privacy processing completed locally</p><p className="mt-1 text-xs">External transmission: {preview.privacy.external_transmission ? "reported by service" : "none"}. Detected identifier categories: {preview.privacy.masked_identifier_categories?.length ? preview.privacy.masked_identifier_categories.join(", ") : "none reported"}.</p></div>}
        <div className="grid gap-4 sm:grid-cols-3"><div className="rounded-lg border border-slate-200 p-4 sm:col-span-1"><p className="text-xs font-medium text-slate-500">Documentation Quality Score</p><p className="mt-1 text-3xl font-semibold text-slate-900">{validation?.quality_score ?? "—"}<span className="text-base font-medium text-slate-500"> / 100</span></p><p className="mt-2 text-xs font-semibold text-amber-800">Not a Clinical Risk Score</p><p className="mt-3 text-xs text-slate-600">Base {validation?.base_score ?? 100} · {validation?.missing_critical_count ?? 0} critical gaps · {validation?.missing_optional_count ?? 0} optional gaps · {validation?.conflict_count ?? 0} potential conflicts</p></div><div className="rounded-lg border border-slate-200 p-4 sm:col-span-2"><p className="text-sm font-semibold text-slate-900">System findings</p><p className="mt-1 text-xs text-slate-500">Documentation checks support review; they do not make clinical decisions.</p><ul className="mt-3 space-y-2">{missing.map((field) => <li key={field} className="flex gap-2 text-sm text-slate-700"><CircleAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-700"/><span><b>{field}</b> — not documented in the submitted information; verify with the source before handover.</span></li>)}{conflicts.map((finding, index) => <li key={`${finding}-${index}`} className="flex gap-2 text-sm text-slate-700"><CircleAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-700"/><span>{finding}</span></li>)}{missing.length === 0 && conflicts.length === 0 && <li className="text-sm text-slate-600">No missing fields or potential conflicts were returned by the deterministic validation engine.</li>}</ul></div></div>
        <div className="grid gap-4 lg:grid-cols-2"><div className="rounded-lg border border-slate-200 p-4"><h3 className="text-sm font-semibold text-slate-900">Structured information</h3><div className="mt-3 space-y-3">{[["Patient", `Age ${extracted?.patient?.patient_age ?? "not documented"}; sex ${extracted?.patient?.patient_sex || "not documented"}`],["Reason", extracted?.situation?.reason_for_referral || "Not documented"],["History", extracted?.background?.history || "Not documented"],["Medications", extracted?.background?.medications?.join(", ") || "Not documented"],["Allergies", extracted?.background?.allergies?.join(", ") || "Not documented"],["Destination", extracted?.recommendation?.referred_to || "Not documented"]].map(([label,value])=><div key={label} className="grid grid-cols-[7rem_1fr] gap-2 border-b border-slate-100 pb-2 last:border-0"><span className="text-xs font-medium text-slate-500">{label}</span><span className="text-sm text-slate-800">{value}</span></div>)}</div></div><div className="rounded-lg border border-slate-200 p-4"><h3 className="text-sm font-semibold text-slate-900">Source evidence</h3><p className="mt-1 text-xs text-slate-500">Excerpts are verbatim slices of the sanitized source representation with recorded offsets. They are heuristic attribution, not proof of clinical correctness.</p><div className="mt-3 max-h-64 space-y-2 overflow-auto">{Object.entries(preview.source_evidence || {}).map(([key,evidence])=>{
            const isV2 = evidence && typeof evidence === "object" && "field_path" in evidence;
            if (isV2) {
              const sup = evidence.supporting || []; const con = evidence.conflicting || [];
              const first = sup[0] || con[0];
              return <div key={key} className="rounded-md bg-slate-50 p-2.5"><p className="text-xs font-medium text-slate-700">{key}: {String(evidence.extracted_value ?? "Not documented")}</p><p className="mt-1 text-xs text-slate-600">{sup.length ? `${sup.length} supporting excerpt(s)${con.length ? `, ${con.length} conflicting` : ""}${first?.excerpt ? ` — e.g. “${first.excerpt}”` : ""}` : evidence.unavailable_reason ? `Evidence unavailable: ${evidence.unavailable_reason.replace(/_/g, " ")}` : "No source excerpt provided."}</p></div>;
            }
            return <div key={key} className="rounded-md bg-slate-50 p-2.5"><p className="text-xs font-medium text-slate-700">{evidence.field_name || key}: {String(evidence.value ?? "Not documented")}</p><p className="mt-1 text-xs text-slate-600">{evidence.source ? `Possible source excerpt: “${evidence.source}”` : "No source excerpt provided."}</p></div>;
          })}</div></div></div>
        {preview.sbar && <div className="rounded-lg border border-slate-200 p-4"><h3 className="text-sm font-semibold text-slate-900">SBAR draft · requires clinician review</h3><pre className="mt-3 whitespace-pre-wrap font-sans text-sm leading-6 text-slate-700">{preview.sbar}</pre></div>}
      </div>}

      {step === 5 && preview && <div className="space-y-5">
        <div className="rounded-lg border border-[#D4E1D6] bg-[#F5F9F5] p-4"><p className="flex items-center gap-2 text-sm font-semibold text-[#1E4634]"><ShieldCheck className="h-4 w-4"/>Ready for clinician review</p><p className="mt-1 text-xs leading-5 text-slate-700">Submitting creates a referral in the backend and records its initial version and events. You can review the created referral in its workspace. No referral has been saved yet.</p>{method === "text" && <p className="mt-2 text-xs leading-5 text-slate-700"><strong>Extraction note:</strong> The configured extraction service runs again during creation. The persisted referral returned by the server is authoritative; review it in the workspace after submission.</p>}</div>
        <div className="grid gap-4 sm:grid-cols-2"><div className="rounded-lg border border-slate-200 p-4"><h3 className="text-sm font-semibold text-slate-900">Intake source</h3><p className="mt-2 text-sm text-slate-700">{method === "manual" ? "Manual structured entry" : method === "demo" ? `Synthetic deterministic scenario: ${selectedScenario?.label || scenarioId}` : "Unstructured referral text with configured extraction"}</p><p className="mt-1 text-xs text-slate-500">Extraction status: {preview.ai_extraction_status === "not_used" ? method === "demo" ? "Deterministic scenario; no AI provider used" : "Not used" : preview.ai_extraction_status || "Not returned"}</p><p className="mt-1 text-xs text-slate-500">{method === "demo" ? "Synthetic data; no live model used." : method === "text" ? "Extraction is advisory and must be checked by a clinician." : "Missing information remains undocumented."}</p></div><div className="rounded-lg border border-slate-200 p-4"><h3 className="text-sm font-semibold text-slate-900">Review summary</h3><p className="mt-2 text-sm text-slate-700">Documentation quality: <b>{validation?.quality_score}/100</b></p><p className="mt-1 text-xs font-medium text-amber-800">Not a Clinical Risk Score</p><p className="mt-2 text-sm text-slate-700">{missing.length} missing fields · {conflicts.length} potential conflicts</p></div></div>
        <div className="rounded-lg border border-slate-200 p-4"><h3 className="text-sm font-semibold text-slate-900">Patient and routing summary</h3><div className="mt-3 grid gap-3 sm:grid-cols-2"><p className="text-sm text-slate-700"><span className="block text-xs font-medium text-slate-500">Patient</span>{linkedPatient?.name || (form.patient_id ? "Linked patient record" : "No linked patient record")} · Age {extracted?.patient?.patient_age ?? "not documented"} · Sex {extracted?.patient?.patient_sex || "not documented"}</p><p className="text-sm text-slate-700"><span className="block text-xs font-medium text-slate-500">Origin / destination</span>{originClinic?.name || "Origin not selected"} → {destinationClinic?.name || extracted?.recommendation?.referred_to || form.destination_text || "Destination not documented"}</p><p className="text-sm text-slate-700"><span className="block text-xs font-medium text-slate-500">Reason for referral</span>{extracted?.situation?.reason_for_referral || form.reason_for_referral || "Not documented"}</p><p className="text-sm text-slate-700"><span className="block text-xs font-medium text-slate-500">Assigned clinician</span>{assignedDoctor?.name || (form.assigned_clinician_id ? "Assigned directory clinician" : "Unassigned")}</p></div></div>
        {preview.sbar && <div className="rounded-lg border border-slate-200 p-4"><h3 className="text-sm font-semibold text-slate-900">SBAR draft · requires clinician review</h3><pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap font-sans text-sm leading-6 text-slate-700">{preview.sbar}</pre></div>}
        <label className="flex items-start gap-3 rounded-lg border border-slate-200 p-4 text-sm text-slate-700"><input type="checkbox" checked={form.clinicianConfirmed || false} onChange={(e)=>setForm((current)=>({...current,clinicianConfirmed:e.target.checked}))} className="mt-0.5 h-4 w-4 accent-[#2F6B4F]"/><span>I have reviewed the source and structured information, and understand that the system findings and SBAR are documentation aids requiring clinician judgment.<span className="mt-1 block text-xs text-slate-500">This is a local confirmation to enable submission; it is not recorded as a separate approval event.</span></span></label>
        {submitError && <div role="alert" aria-live="assertive" className="flex gap-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-900"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0"/><span>{submitError}</span></div>}
      </div>}

      {formError && <p role="alert" aria-live="assertive" className="mt-5 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950">{formError}</p>}
      <footer className="mt-7 flex flex-col-reverse gap-3 border-t border-slate-100 pt-5 sm:flex-row sm:items-center sm:justify-between">
        <button type="button" onClick={() => step === 0 ? navigate(-1) : goTo(step - 1)} disabled={submitMutation.isPending || previewMutation.isPending} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"><ArrowLeft className="h-4 w-4"/>{step === 0 ? "Cancel" : "Previous"}</button>
        {step < 3 && <button type="button" onClick={nextStep} disabled={(step === 0 && !method) || (step === 0 && method === "demo" && !scenarioId)} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-[#2F6B4F] px-4 py-2 text-sm font-semibold text-white hover:bg-[#1E4634] disabled:cursor-not-allowed disabled:opacity-50">Continue<ArrowRight className="h-4 w-4"/></button>}
        {step === 4 && <button type="button" onClick={() => goTo(5)} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-[#2F6B4F] px-4 py-2 text-sm font-semibold text-white hover:bg-[#1E4634]">Continue to confirmation<ArrowRight className="h-4 w-4"/></button>}
        {step === 5 && <button type="button" onClick={() => submitMutation.mutate()} disabled={!form.clinicianConfirmed || submitMutation.isPending} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-[#2F6B4F] px-4 py-2 text-sm font-semibold text-white hover:bg-[#1E4634] disabled:cursor-not-allowed disabled:opacity-50">{submitMutation.isPending ? <Loader2 className="h-4 w-4 animate-spin"/> : <Check className="h-4 w-4"/>}{submitMutation.isPending ? "Creating referral…" : "Confirm and create referral"}</button>}
      </footer>
    </section>
  </main>;
}
