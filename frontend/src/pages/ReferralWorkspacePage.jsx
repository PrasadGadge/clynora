import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertTriangle, ArrowLeft, ArrowRight, CheckCircle2, ChevronRight, Clock3,
  FileText, History, Info, Layers3, LoaderCircle, LockKeyhole, ShieldCheck,
  Stethoscope, UserRound,
} from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import { getPatient, getClinic, getDoctor, getReferral, getReferralHistory, getReferralVersion, getReferralVersions, approveReferral, updateReferralStatus, rejectReferral, getErrorMessage, STATUS_LABEL } from "../lib/api";
import { StatusBadge } from "../components/StatusBadges";
import AssignmentModal from "../components/AssignmentModal";
import { canAssignReferral } from "./referralOperations";

const TABS = [
  { id: "overview", label: "Overview", icon: FileText },
  { id: "clinical", label: "Clinical data", icon: Stethoscope },
  { id: "intelligence", label: "Intelligence", icon: ShieldCheck },
  { id: "sbar", label: "SBAR handover", icon: FileText },
  { id: "activity", label: "Activity", icon: History },
  { id: "versions", label: "Versions", icon: Layers3 },
];

const FIELD_LABELS = {
  "patient.patient_age": "Age",
  "patient.patient_sex": "Sex",
  "situation.reason_for_referral": "Reason for referral",
  "situation.urgency_documented": "Documented urgency",
  "situation.urgency_source": "Urgency source",
  "background.history": "Relevant history",
  "background.medications": "Medications",
  "background.allergies": "Allergies",
  "assessment.vitals.blood_pressure": "Blood pressure",
  "assessment.vitals.heart_rate": "Heart rate",
  "assessment.vitals.spo2": "Oxygen saturation",
  "assessment.vitals.temperature": "Temperature",
  "assessment.investigations": "Investigations",
  "assessment.diagnosis_documented": "Documented diagnosis",
  "assessment.imaging": "Imaging",
  "recommendation.referred_to": "Referral destination",
  "recommendation.referring_physician_contact": "Referring clinician contact",
  "recommendation.treatment_documented": "Documented treatment",
};

const STATUS_FLOW = ["created", "reviewed", "approved", "sent", "acknowledged", "closed"];
const FINAL_STATUSES = new Set(["approved", "sent", "acknowledged", "closed"]);

function formatDate(value) {
  if (!value) return "Not available";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

function readableField(path) {
  return FIELD_LABELS[path] || path.split(".").map((part) => part.replace(/_/g, " ")).map((part) => part.charAt(0).toUpperCase() + part.slice(1)).join(" · ");
}

function valueText(value) {
  if (value === null || value === undefined || value === "" || (Array.isArray(value) && value.length === 0)) return "Not documented";
  if (Array.isArray(value)) return value.map((item) => typeof item === "string" ? item : JSON.stringify(item)).join(", ");
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "object") return Object.entries(value).map(([key, entry]) => `${readableField(key)}: ${valueText(entry)}`).join(" · ");
  return String(value);
}

function flattenFields(value, prefix = "") {
  if (value === null || value === undefined || typeof value !== "object" || Array.isArray(value)) {
    return [{ key: prefix, value }];
  }
  return Object.entries(value).flatMap(([key, child]) => flattenFields(child, prefix ? `${prefix}.${key}` : key));
}

// ---------------------------------------------------------------------------
// Evidence V2 rendering helpers (Phase 2B)
// ---------------------------------------------------------------------------

const UNAVAILABLE_REASON_LABELS = {
  no_match: "No matching mention found in the sanitized source",
  source_unavailable: "Source text is not available for this record",
  masked_identifier: "The only mention sits inside a masked identifier region",
  ambiguous_match: "The match is ambiguous and needs manual verification",
  conflicting_mentions: "Only conflicting source mentions were found",
  unsupported_mapping: "No evidence mapping exists for this field",
};

const MATCH_METHOD_LABELS = {
  exact: "Exact match",
  normalized: "Normalized match",
  fuzzy: "Fuzzy match",
  model_citation: "Model citation",
  none: "No match",
};

const EXTRACTION_METHOD_LABELS = {
  provider_llm: "AI provider extraction",
  manual_entry: "Manual entry",
  demo_scenario: "Synthetic demo scenario",
  eval_fixture: "Evaluation fixture",
};

const CLINICIAN_STATE_LABELS = {
  unreviewed: "Unreviewed",
  confirmed: "Confirmed",
  rejected: "Rejected",
  edited: "Edited",
};

function isV2Evidence(evidence) {
  return Boolean(evidence && typeof evidence === "object" && "field_path" in evidence);
}

function hasAnyEvidence(evidence) {
  if (!evidence) return false;
  if (evidence.source) return true;
  return (evidence.supporting?.length || 0) > 0 || (evidence.conflicting?.length || 0) > 0;
}

function spanOffsetsVerified(span, sourceText) {
  if (!sourceText || span?.start == null || span?.end == null) return false;
  return sourceText.slice(span.start, span.end).trim() === String(span.excerpt || "").trim();
}

function EvidenceSpanCard({ span, sourceText, conflicting = false }) {
  const verified = spanOffsetsVerified(span, sourceText);
  return <figure className={`rounded-md border p-3 ${conflicting ? "border-rose-200 bg-rose-50" : "border-slate-200 bg-slate-50"}`}>
    <blockquote className={`border-l-2 pl-3 text-sm leading-6 ${conflicting ? "border-rose-300 text-rose-950" : "border-slate-300 text-slate-800"}`}>{span.excerpt}</blockquote>
    <figcaption className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-slate-500">
      <span>{MATCH_METHOD_LABELS[span.match_method] || span.match_method || "Unknown method"}</span>
      {span.start != null && span.end != null && <span>chars {span.start}–{span.end}</span>}
      <span className={verified ? "font-medium text-emerald-800" : "text-slate-500"}>{verified ? "Offsets verified against sanitized source" : "Offsets not verifiable"}</span>
      {span.source_representation && <span>{span.source_representation}</span>}
    </figcaption>
  </figure>;
}

function HighlightedSanitizedSource({ text, spans }) {
  const verified = (spans || [])
    .filter((span) => spanOffsetsVerified(span, text))
    .sort((a, b) => (a.start ?? 0) - (b.start ?? 0));
  if (!text || verified.length === 0) return null;
  const parts = [];
  let cursor = 0;
  verified.forEach((span, index) => {
    if (span.start > cursor) parts.push(<span key={`pre-${index}`}>{text.slice(cursor, span.start)}</span>);
    parts.push(<mark key={`mark-${index}`} className="rounded-sm bg-amber-200 px-0.5 text-slate-900">{text.slice(span.start, span.end)}</mark>);
    cursor = Math.max(cursor, span.end);
  });
  if (cursor < text.length) parts.push(<span key="tail">{text.slice(cursor)}</span>);
  return <details className="rounded-lg border border-slate-200 bg-slate-50 p-3">
    <summary className="cursor-pointer text-xs font-semibold text-slate-700">Sanitized source with verified highlights ({verified.length} span{verified.length === 1 ? "" : "s"})</summary>
    <p className="mt-2 whitespace-pre-wrap font-mono text-[11px] leading-5 text-slate-700">{parts}</p>
    <p className="mt-2 text-[11px] leading-4 text-slate-500">This is the sanitized source representation the evidence offsets refer to. Identifiers masked before processing remain masked here; highlights show where each excerpt was located.</p>
  </details>;
}

function EvidenceV2Panel({ evidence, sourceText }) {
  const supporting = evidence.supporting || [];
  const conflicting = evidence.conflicting || [];
  const items = evidence.items || [];
  const allSpans = [...supporting, ...conflicting, ...items.flatMap((item) => [...(item.supporting || []), ...(item.conflicting || [])])];
  const reasonLabel = evidence.unavailable_reason ? (UNAVAILABLE_REASON_LABELS[evidence.unavailable_reason] || evidence.unavailable_reason) : null;
  const sourceHash = supporting[0]?.source_hash || conflicting[0]?.source_hash || "";
  return <div className="space-y-4">
    <dl className="grid gap-2 text-xs sm:grid-cols-2">
      <div><dt className="text-slate-500">Extraction method</dt><dd className="mt-0.5 font-medium text-slate-800">{EXTRACTION_METHOD_LABELS[evidence.extraction_method] || evidence.extraction_method || "Not recorded"}</dd></div>
      <div><dt className="text-slate-500">Source representation</dt><dd className="mt-0.5 font-medium text-slate-800">{supporting[0]?.source_representation || conflicting[0]?.source_representation || "sanitized_referral_v1"}</dd></div>
      <div><dt className="text-slate-500">Clinician state</dt><dd className="mt-0.5 font-medium text-slate-800">{CLINICIAN_STATE_LABELS[evidence.clinician_state] || evidence.clinician_state || "Unreviewed"}</dd></div>
      <div><dt className="text-slate-500">Source hash</dt><dd className="mt-0.5 break-all font-mono text-[11px] text-slate-600">{sourceHash ? `${sourceHash.slice(0, 16)}…` : "Not available"}</dd></div>
    </dl>
    {supporting.length > 0 && <div>
      <p className="text-[11px] font-semibold uppercase tracking-wide text-emerald-800">Supporting excerpts ({supporting.length})</p>
      <div className="mt-2 space-y-2">{supporting.map((span, index) => <EvidenceSpanCard key={`sup-${index}`} span={span} sourceText={sourceText} />)}</div>
    </div>}
    {conflicting.length > 0 && <div>
      <p className="text-[11px] font-semibold uppercase tracking-wide text-rose-800">Conflicting excerpts ({conflicting.length})</p>
      <p className="mt-1 text-xs leading-5 text-rose-900">These mentions conflict with or negate the extracted value. They are preserved separately for clinician review and are never resolved automatically.</p>
      <div className="mt-2 space-y-2">{conflicting.map((span, index) => <EvidenceSpanCard key={`con-${index}`} span={span} sourceText={sourceText} conflicting />)}</div>
    </div>}
    {items.length > 0 && <div>
      <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Item-level evidence ({items.length} item{items.length === 1 ? "" : "s"})</p>
      <ul className="mt-2 space-y-2">{items.map((item, index) => <li key={`item-${index}`} className="rounded-md border border-slate-200 p-3">
        <p className="text-sm font-medium text-slate-800">{item.value}</p>
        <p className="mt-1 text-[11px] text-slate-500">
          {(item.supporting?.length || 0) > 0 ? `${item.supporting.length} supporting span(s)` : "No supporting span"}
          {(item.conflicting?.length || 0) > 0 ? ` · ${item.conflicting.length} conflicting` : ""}
          {item.unavailable_reason ? ` · ${UNAVAILABLE_REASON_LABELS[item.unavailable_reason] || item.unavailable_reason}` : ""}
        </p>
        <div className="mt-2 space-y-2">
          {(item.supporting || []).map((span, spanIndex) => <EvidenceSpanCard key={`is-${index}-${spanIndex}`} span={span} sourceText={sourceText} />)}
          {(item.conflicting || []).map((span, spanIndex) => <EvidenceSpanCard key={`ic-${index}-${spanIndex}`} span={span} sourceText={sourceText} conflicting />)}
        </div>
      </li>)}</ul>
    </div>}
    {reasonLabel && <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-950"><strong>Evidence unavailable:</strong> {reasonLabel}.</p>}
    {!supporting.length && !conflicting.length && !items.length && !reasonLabel && <p className="text-sm text-slate-600">No evidence spans are stored for this field. Verify the value against the original referral.</p>}
    <p className="text-[11px] leading-4 text-slate-500">Evidence excerpts are verbatim slices of the sanitized source representation. Matching is heuristic text attribution — it is not proof of clinical correctness and does not verify the extracted value.</p>
    <HighlightedSanitizedSource text={sourceText} spans={allSpans} />
  </div>;
}

// ---------------------------------------------------------------------------
// SBAR evidence anchors (Phase 2E)
// ---------------------------------------------------------------------------

const SBAR_STATE_META = {
  supported: { label: "Source match", badge: "border-sky-200 bg-sky-50 text-sky-900", dot: "bg-sky-400" },
  conflicting: { label: "Conflicting mentions", badge: "border-rose-200 bg-rose-50 text-rose-900", dot: "bg-rose-500" },
  unsupported: { label: "No source support", badge: "border-amber-200 bg-amber-50 text-amber-900", dot: "bg-amber-500" },
  unavailable: { label: "Evidence unavailable", badge: "border-slate-200 bg-slate-50 text-slate-700", dot: "bg-slate-400" },
  manual_entry: { label: "Manual entry", badge: "border-slate-200 bg-slate-50 text-slate-700", dot: "bg-slate-400" },
  not_documented: { label: "Not documented", badge: "border-slate-100 bg-slate-50 text-slate-500", dot: "bg-slate-300" },
};

const SBAR_SECTION_LABELS = {
  patient: "Patient",
  situation: "S — Situation",
  background: "B — Background",
  assessment: "A — Assessment",
  recommendation: "R — Recommendation",
};

function resolveAnchorEvidence(sourceEvidence, anchor) {
  const ev = sourceEvidence?.[anchor.field_key];
  if (!ev) return null;
  if (anchor.item_index != null && Array.isArray(ev.items) && ev.items.length) {
    return ev.items[anchor.item_index] || null;
  }
  return ev;
}

function SbarAnchorDetail({ evidence, sourceText }) {
  if (!evidence) {
    return <p className="mt-2 text-xs text-slate-500">No stored evidence record for this field. Verify the value against the original referral.</p>;
  }
  // Legacy heuristic SourceEvidence shape (field_name/value/source).
  if ("source" in evidence && !("supporting" in evidence)) {
    return <div className="mt-2 space-y-2">
      {evidence.source
        ? <figure className="rounded-md border border-slate-200 bg-slate-50 p-3"><blockquote className="border-l-2 border-slate-300 pl-3 text-sm leading-6 text-slate-800">{evidence.source}</blockquote><figcaption className="mt-2 text-[11px] text-slate-500">Legacy heuristic excerpt — recorded before Evidence V2 offsets existed.</figcaption></figure>
        : <p className="text-xs text-slate-500">Legacy evidence record has no stored excerpt.</p>}
    </div>;
  }
  const supporting = evidence.supporting || [];
  const conflicting = evidence.conflicting || [];
  return <div className="mt-2 space-y-2">
    {supporting.length > 0 && <div>
      <p className="text-[11px] font-semibold uppercase tracking-wide text-emerald-800">Supporting excerpts ({supporting.length})</p>
      <div className="mt-1 space-y-2">{supporting.map((span, index) => <EvidenceSpanCard key={`as-${index}`} span={span} sourceText={sourceText} />)}</div>
    </div>}
    {conflicting.length > 0 && <div>
      <p className="text-[11px] font-semibold uppercase tracking-wide text-rose-800">Conflicting excerpts ({conflicting.length})</p>
      <p className="mt-1 text-xs leading-5 text-rose-900">Preserved for clinician review — never resolved automatically.</p>
      <div className="mt-1 space-y-2">{conflicting.map((span, index) => <EvidenceSpanCard key={`ac-${index}`} span={span} sourceText={sourceText} conflicting />)}</div>
    </div>}
    {evidence.unavailable_reason && <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-950"><strong>Evidence unavailable:</strong> {UNAVAILABLE_REASON_LABELS[evidence.unavailable_reason] || evidence.unavailable_reason}.</p>}
    {!supporting.length && !conflicting.length && !evidence.unavailable_reason && <p className="text-xs text-slate-500">No evidence spans are stored for this item.</p>}
  </div>;
}

function SbarAnchorRow({ anchor, evidence, sourceText }) {
  const meta = SBAR_STATE_META[anchor.evidence_state] || SBAR_STATE_META.unavailable;
  return <li className="rounded-lg border border-slate-200 p-3">
    <div className="flex flex-wrap items-start justify-between gap-2">
      <p className="min-w-0 flex-1 text-sm leading-6 text-slate-800">{anchor.statement || anchor.item_value || "Not documented"}</p>
      <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[11px] font-semibold ${meta.badge}`}>{meta.label}</span>
    </div>
    <p className="mt-1 text-[11px] text-slate-500">
      {readableField(anchor.field_key)}{anchor.item_index != null ? ` · item ${anchor.item_index + 1}` : ""}
      {anchor.unavailable_reason ? ` · ${UNAVAILABLE_REASON_LABELS[anchor.unavailable_reason] || anchor.unavailable_reason}` : ""}
    </p>
    {(anchor.evidence_state === "supported" || anchor.evidence_state === "conflicting" || anchor.evidence_state === "unavailable" || anchor.evidence_state === "unsupported") &&
      <details className="mt-2"><summary className="cursor-pointer text-xs font-medium text-[#2F6B4F]">View source evidence</summary>
        <SbarAnchorDetail evidence={evidence} sourceText={sourceText} />
      </details>}
  </li>;
}

function useSbarTextHash(text) {
  const [hash, setHash] = useState(null);
  useEffect(() => {
    let cancelled = false;
    if (!text || typeof crypto === "undefined" || !crypto.subtle) { setHash(null); return undefined; }
    crypto.subtle.digest("SHA-256", new TextEncoder().encode(text))
      .then((buffer) => {
        if (cancelled) return;
        setHash([...new Uint8Array(buffer)].map((byte) => byte.toString(16).padStart(2, "0")).join(""));
      })
      .catch(() => { if (!cancelled) setHash(null); });
    return () => { cancelled = true; };
  }, [text]);
  return hash;
}

function SbarEvidencePanel({ referral }) {
  const anchors = referral.sbar_evidence?.anchors || [];
  const sourceText = referral.evidence_source_text || "";
  const currentHash = useSbarTextHash(referral.sbar || "");
  const edited = currentHash != null && referral.sbar_evidence?.sbar_sha256 != null
    && currentHash !== referral.sbar_evidence.sbar_sha256;

  if (!referral.sbar_evidence) {
    return <Panel title="Source evidence for handover" eyebrow="Evidence anchoring">
      <p className="text-sm text-slate-600">This referral was created before evidence anchoring was available. Its handover statements have no stored source-evidence links — verify every value against the original referral.</p>
    </Panel>;
  }

  const bySection = ["patient", "situation", "background", "assessment", "recommendation"]
    .map((section) => ({ section, items: anchors.filter((anchor) => anchor.section === section) }))
    .filter((group) => group.items.length > 0);

  const counts = anchors.reduce((acc, anchor) => {
    acc[anchor.evidence_state] = (acc[anchor.evidence_state] || 0) + 1;
    return acc;
  }, {});

  return <Panel title="Source evidence for handover" eyebrow="Evidence anchoring · generated draft">
    {edited && <p className="mb-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-950"><strong>Handover edited:</strong> the SBAR text no longer matches the generated draft these anchors describe. Anchors reflect the original generated statements, not the edited wording.</p>}
    <p className="mb-3 rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-xs leading-5 text-slate-700">Source evidence shows where information appears in the referral. It does not independently verify clinical correctness — a source match is not a clinical verification.</p>
    <dl className="mb-4 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-500">
      {Object.entries(counts).map(([state, count]) => <div key={state} className="flex items-center gap-1.5"><span className={`inline-block h-2 w-2 rounded-full ${SBAR_STATE_META[state]?.dot || "bg-slate-300"}`} /><span>{SBAR_STATE_META[state]?.label || state}: {count}</span></div>)}
    </dl>
    <div className="space-y-4">
      {bySection.map((group) => <div key={group.section}>
        <h3 className="text-[11px] font-semibold uppercase tracking-wide text-[#1E4634]">{SBAR_SECTION_LABELS[group.section] || group.section}</h3>
        <ul className="mt-2 space-y-2">{group.items.map((anchor) => <SbarAnchorRow key={anchor.claim_id} anchor={anchor} evidence={resolveAnchorEvidence(referral.source_evidence, anchor)} sourceText={sourceText} />)}</ul>
      </div>)}
    </div>
    <p className="mt-4 text-[11px] leading-4 text-slate-500">Anchors were computed server-side from the same analysis that produced this referral. Excerpts are sanitized source slices with recorded offsets; manually entered and synthetic-demo values are labelled by origin, not by source match.</p>
  </Panel>;
}

function getInitialTab(searchParams) {
  const tab = searchParams.get("tab");
  return TABS.some((item) => item.id === tab) ? tab : "overview";
}

function Panel({ title, eyebrow, action, children, className = "" }) {
  return <section className={`rounded-xl border border-slate-200 bg-white ${className}`}>
    {(title || action) && <header className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 px-5 py-4">
      <div>{eyebrow && <p className="text-[11px] font-semibold uppercase tracking-[0.13em] text-[#2F6B4F]">{eyebrow}</p>}{title && <h2 className="mt-0.5 text-sm font-semibold text-slate-900">{title}</h2>}</div>
      {action}
    </header>}
    <div className="p-5">{children}</div>
  </section>;
}

function InformationRows({ rows, emptyLabel = "Not documented" }) {
  return <dl className="divide-y divide-slate-100">
    {rows.map(([label, value, key]) => {
      const text = valueText(value);
      return <div key={key || label} className="grid gap-1 py-3 first:pt-0 last:pb-0 sm:grid-cols-[minmax(8rem,0.8fr)_minmax(0,1.5fr)] sm:gap-4">
        <dt className="text-xs font-medium text-slate-500">{label}</dt>
        <dd className={`break-words text-sm ${text === "Not documented" ? "italic text-slate-400" : "text-slate-800"}`}>{text === "Not documented" ? emptyLabel : text}</dd>
      </div>;
    })}
  </dl>;
}

function LoadingState() {
  return <div className="space-y-5" role="status" aria-label="Loading referral workspace">
    <div className="h-7 w-52 animate-pulse rounded bg-slate-200" />
    <div className="h-28 animate-pulse rounded-xl border border-slate-200 bg-white" />
    <div className="h-12 animate-pulse rounded bg-slate-100" />
    <div className="grid gap-4 lg:grid-cols-2"><div className="h-56 animate-pulse rounded-xl bg-slate-100" /><div className="h-56 animate-pulse rounded-xl bg-slate-100" /></div>
    <span className="sr-only">Loading referral information…</span>
  </div>;
}

export default function ReferralWorkspacePage() {
  const { id } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const [activeTab, setActiveTab] = useState(() => getInitialTab(searchParams));
  const [rejectReason, setRejectReason] = useState("");
  const { user } = useAuth();
  const queryClient = useQueryClient();

  const referralQuery = useQuery({ queryKey: ["referral", id], queryFn: () => getReferral(id), refetchOnMount: "always" });
  const referral = referralQuery.data;
  const historyQuery = useQuery({ queryKey: ["referral-history", id], queryFn: () => getReferralHistory(id), enabled: Boolean(referral && ["overview", "activity"].includes(activeTab)) });
  const versionsQuery = useQuery({ queryKey: ["referral-versions", id], queryFn: () => getReferralVersions(id), enabled: Boolean(referral && activeTab === "versions") });
  const [selectedVersion, setSelectedVersion] = useState(null);
  const [assignModalOpen, setAssignModalOpen] = useState(false);
  const versionQuery = useQuery({ queryKey: ["referral-version", id, selectedVersion], queryFn: () => getReferralVersion(id, selectedVersion), enabled: Boolean(selectedVersion) });
  const patientQuery = useQuery({ queryKey: ["patient", referral?.patient_id], queryFn: () => getPatient(referral.patient_id), enabled: Boolean(referral?.patient_id) });
  const clinicQuery = useQuery({ queryKey: ["clinic", referral?.clinic_id], queryFn: () => getClinic(referral.clinic_id), enabled: Boolean(referral?.clinic_id) });
  const doctorQuery = useQuery({ queryKey: ["doctor", referral?.assigned_to], queryFn: () => getDoctor(referral.assigned_to), enabled: Boolean(referral?.assigned_to) });

  useEffect(() => {
    const requestedTab = getInitialTab(searchParams);
    setActiveTab((current) => current === requestedTab ? current : requestedTab);
  }, [searchParams]);
  useEffect(() => { setSelectedVersion(null); }, [id]);

  const refreshWorkspace = async (updated) => {
    queryClient.setQueryData(["referral", updated.referral_id], updated);
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["referral", id] }),
      queryClient.invalidateQueries({ queryKey: ["referral-history", id] }),
      queryClient.invalidateQueries({ queryKey: ["referral-versions", id] }),
      queryClient.invalidateQueries({ queryKey: ["referrals"] }),
    ]);
  };

  const transitionMutation = useMutation({
    mutationFn: (status) => updateReferralStatus(id, status),
    onSuccess: async (updated) => { await refreshWorkspace(updated); toast.success(`Referral status updated to ${STATUS_LABEL[updated.status] || updated.status}.`); },
    onError: (error) => toast.error(getErrorMessage(error, "The workflow update failed. The saved referral was not changed.")),
  });
  const rejectMutation = useMutation({
    mutationFn: () => rejectReferral(id, rejectReason),
    onSuccess: async (updated) => { setRejectReason(""); await refreshWorkspace(updated); toast.success("Referral rejection recorded."); },
    onError: (error) => toast.error(getErrorMessage(error, "Unable to reject this referral. The saved referral was not changed.")),
  });

  if (referralQuery.isLoading) return <LoadingState />;
  if (referralQuery.isError || !referral) return <UnavailableState error={referralQuery.error} onRetry={() => referralQuery.refetch()} />;

  const canOwn = user?.role === "admin" || (user?.role === "referring_clinician" && referral.created_by === user.username);
  const canCoordinate = user?.role === "admin" || user?.role === "coordinator";
  const canReceive = user?.role === "admin" || user?.role === "coordinator" || user?.role === "receiving_clinician";
  const canApprove = canOwn && ["created", "reviewed"].includes(referral.status);
  const hasActiveAction = canOwn || canCoordinate || canReceive;
  const nextAction = getNextAction(referral.status, user?.role, canOwn);

  const selectTab = (tab) => {
    setActiveTab(tab);
    const next = new URLSearchParams(searchParams);
    next.set("tab", tab);
    setSearchParams(next, { replace: false });
  };
  const confirmTransition = (status, message) => {
    if (window.confirm(message)) transitionMutation.mutate(status);
  };

  return <main className="mx-auto w-full max-w-[1440px] space-y-5 pb-10" data-testid="workspaceRoot">
    <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-xs text-slate-500">
      <Link to="/app" className="hover:text-slate-800">Workspace</Link><ChevronRight className="h-3 w-3" aria-hidden="true" />
      <Link to="/app/referrals" className="hover:text-slate-800">Referrals</Link><ChevronRight className="h-3 w-3" aria-hidden="true" />
      <span className="font-medium text-slate-800" aria-current="page">{referral.referral_id}</span>
    </nav>

    <section className="rounded-xl border border-slate-200 bg-white shadow-sm" data-testid="workspaceHeader">
      <div className="flex flex-col gap-5 p-5 sm:p-6 xl:flex-row xl:items-start xl:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Link to="/app/referrals" aria-label="Back to referrals" className="mr-1 inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-50"><ArrowLeft className="h-4 w-4" /></Link>
            <h1 className="font-mono text-xl font-semibold tracking-tight text-slate-950 sm:text-2xl">{referral.referral_id}</h1>
            <StatusBadge status={referral.status} />
            {referral.is_demo && <span className="rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-[11px] font-semibold text-amber-900">Synthetic demo</span>}
          </div>
          <div className="mt-3 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2 xl:grid-cols-4">
            <HeaderFact icon={UserRound} label="Patient" value={patientQuery.data?.name || (referral.patient_id ? `Record ${referral.patient_id}` : `${referral.extracted?.patient?.patient_age ?? "Age not documented"}${referral.extracted?.patient?.patient_sex ? ` · ${referral.extracted.patient.patient_sex}` : ""}`)} />
            <HeaderFact icon={Stethoscope} label="Associated facility" value={clinicQuery.data?.name || referral.clinic_id || "Not available"} />
            <HeaderFact icon={ArrowRight} label="Destination" value={referral.extracted?.recommendation?.referred_to || "Not documented"} />
            <HeaderFact icon={UserRound} label="Assigned clinician" value={doctorQuery.data?.name || referral.assigned_to || "Unassigned"} />
            <HeaderFact icon={Clock3} label="Created" value={formatDate(referral.created_at)} />
            <HeaderFact icon={UserRound} label="Created by" value={referral.created_by || "Not available"} />
          </div>
        </div>
        <div className="flex flex-col gap-2 shrink-0">
          {hasActiveAction && <WorkflowActions
            referral={referral} role={user?.role} canOwn={canOwn} canCoordinate={canCoordinate} canReceive={canReceive}
            canApprove={canApprove} nextAction={nextAction} pending={transitionMutation.isPending || rejectMutation.isPending}
            onTransition={confirmTransition} rejectReason={rejectReason} setRejectReason={setRejectReason}
            onReject={() => rejectMutation.mutate()} />}
          {canAssignReferral(referral, user) && (
            <button
              type="button"
              onClick={() => setAssignModalOpen(true)}
              className="cb-button cb-button--secondary !min-h-[2.1rem] !px-3 !py-1.5 !text-xs"
              data-testid="workspace-assign-btn"
            >
              {referral.assigned_to ? "Reassign clinician" : "Assign clinician"}
            </button>
          )}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-slate-100 bg-slate-50/70 px-5 py-3 text-xs text-slate-600 sm:px-6">
        <span className="inline-flex items-center gap-1.5"><span className="h-1.5 w-1.5 rounded-full bg-[#2F6B4F]" /> Current state <strong className="font-semibold text-slate-900">{STATUS_LABEL[referral.status] || referral.status}</strong></span>
        {nextAction && <span>Next available action: <strong className="font-semibold text-slate-900">{nextAction}</strong></span>}
        {referral.status === "sent" && <span className="font-medium text-sky-800">Sent is an internal workflow marker; no external transmission is recorded.</span>}
      </div>
    </section>

    <nav aria-label="Referral sections" className="-mx-1 overflow-x-auto px-1">
      <div className="flex min-w-max border-b border-slate-200">
        {TABS.map(({ id: tabId, label, icon: Icon }) => <Link key={tabId} to={`?tab=${tabId}`} onClick={(event) => { event.preventDefault(); selectTab(tabId); }} aria-current={activeTab === tabId ? "page" : undefined} className={`inline-flex min-h-11 items-center gap-2 border-b-2 px-3 text-xs font-semibold whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#2F6B4F] sm:px-4 sm:text-sm ${activeTab === tabId ? "border-[#2F6B4F] text-[#1E4634]" : "border-transparent text-slate-500 hover:text-slate-800"}`}><Icon className="h-4 w-4" aria-hidden="true" />{label}</Link>)}
      </div>
    </nav>

    {activeTab === "overview" && <OverviewTab referral={referral} eventsQuery={historyQuery} nextAction={nextAction} onOpenTab={selectTab} />}
    {activeTab === "clinical" && <ClinicalTab referral={referral} patient={patientQuery.data} />}
    {activeTab === "intelligence" && <IntelligenceTab referral={referral} />}
    {activeTab === "sbar" && <SbarTab referral={referral} user={user} canApprove={canApprove} onRefresh={refreshWorkspace} />}
    {activeTab === "activity" && <ActivityTab query={historyQuery} />}
    {activeTab === "versions" && <VersionsTab query={versionsQuery} selectedVersion={selectedVersion} setSelectedVersion={setSelectedVersion} versionQuery={versionQuery} />}
    <AssignmentModal
      referral={referral}
      open={assignModalOpen}
      onClose={() => setAssignModalOpen(false)}
    />
  </main>;
}

function HeaderFact({ icon: Icon, label, value }) {
  return <div className="flex min-w-0 items-start gap-2"><Icon className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" /><div className="min-w-0"><dt className="text-[11px] text-slate-500">{label}</dt><dd className="truncate text-xs font-medium text-slate-800" title={value}>{value}</dd></div></div>;
}

function getNextAction(status, role, canOwn) {
  if (status === "created" && (canOwn || role === "coordinator")) return role === "coordinator" ? "Coordinate review" : "Review and verify";
  if ((status === "created" || status === "reviewed") && canOwn) return "Review and approve the SBAR";
  if (status === "approved" && (canOwn || role === "coordinator")) return "Mark sent internally";
  if (status === "sent" && (role === "admin" || role === "coordinator" || role === "receiving_clinician")) return "Acknowledge receipt";
  if (status === "acknowledged" && (role === "admin" || role === "coordinator" || role === "receiving_clinician")) return "Close handover";
  if (status === "rejected" && (canOwn || role === "coordinator")) return "Reopen for revision";
  return null;
}

function UnavailableState({ error, onRetry }) {
  const code = error?.response?.status;
  return <section className="mx-auto max-w-xl rounded-xl border border-slate-200 bg-white p-8 text-center" role="alert">
    <LockKeyhole className="mx-auto h-8 w-8 text-slate-400" aria-hidden="true" />
    <h1 className="mt-3 text-lg font-semibold text-slate-900">Referral unavailable</h1>
    <p className="mt-2 text-sm text-slate-600">{code === 403 || code === 404 ? "This referral could not be found or is not available to your account." : getErrorMessage(error, "The referral service could not be reached.")}</p>
    {code !== 403 && code !== 404 && <button type="button" onClick={onRetry} className="mt-5 rounded-lg bg-[#2F6B4F] px-4 py-2 text-sm font-semibold text-white hover:bg-[#1E4634]">Try again</button>}
    <Link to="/app/referrals" className="mt-5 inline-flex items-center gap-1 text-sm font-medium text-[#1E4634]"><ArrowLeft className="h-4 w-4" />Return to referrals</Link>
  </section>;
}

function WorkflowActions({ referral, role, canOwn, canCoordinate, canReceive, canApprove, nextAction, pending, onTransition, rejectReason, setRejectReason, onReject }) {
  const canReject = ["created", "reviewed", "approved"].includes(referral.status) && (canOwn || canCoordinate || role === "receiving_clinician");
  const canReview = referral.status === "created" && (canOwn || canCoordinate);
  const canSend = referral.status === "approved" && (canOwn || canCoordinate);
  const canAcknowledge = referral.status === "sent" && canReceive;
  const canClose = referral.status === "acknowledged" && canReceive;
  const canReopen = referral.status === "rejected" && (canOwn || canCoordinate);
  const anyAction = canReview || canSend || canAcknowledge || canClose || canReopen || canReject;
  const [showReject, setShowReject] = useState(false);
  if (!anyAction) return null;
  return <div className="w-full rounded-lg bg-slate-50 p-3 xl:w-[250px]">
    <p className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Available actions</p>
    <div className="grid gap-2">
      {canReview && <button type="button" disabled={pending} onClick={() => onTransition("reviewed", "Mark this referral as reviewed? This records an internal workflow event.")} className="rounded-md border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-100 disabled:opacity-50">Mark reviewed</button>}
      {canApprove && <p className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-900">Approval is available in the SBAR handover tab after review.</p>}
      {canSend && <button type="button" disabled={pending} onClick={() => onTransition("sent", "Mark this referral as sent within ClinBridge? This records internal workflow state only; it does not transmit to a hospital.")} className="rounded-md bg-[#2F6B4F] px-3 py-2 text-xs font-semibold text-white hover:bg-[#1E4634] disabled:opacity-50">Mark sent internally</button>}
      {canAcknowledge && <button type="button" disabled={pending} onClick={() => onTransition("acknowledged", "Record acknowledgement of this referral in ClinBridge?")} className="rounded-md bg-[#2F6B4F] px-3 py-2 text-xs font-semibold text-white hover:bg-[#1E4634] disabled:opacity-50">Acknowledge receipt</button>}
      {canClose && <button type="button" disabled={pending} onClick={() => onTransition("closed", "Close this referral handover?")} className="rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-100 disabled:opacity-50">Close handover</button>}
      {canReopen && <button type="button" disabled={pending} onClick={() => onTransition("created", "Reopen this referral for revision?")} className="rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-100 disabled:opacity-50">Reopen for revision</button>}
      {canReject && !showReject && <button type="button" disabled={pending} onClick={() => setShowReject(true)} className="rounded-md border border-rose-200 bg-white px-3 py-2 text-xs font-semibold text-rose-800 hover:bg-rose-50 disabled:opacity-50">Reject referral</button>}
      {canReject && showReject && <div className="space-y-2 rounded-md border border-rose-200 bg-white p-2"><label htmlFor="reject-reason" className="text-xs font-medium text-slate-700">Reason for rejection</label><textarea id="reject-reason" value={rejectReason} onChange={(event) => setRejectReason(event.target.value)} rows={3} maxLength={1000} className="w-full rounded-md border border-slate-300 p-2 text-xs focus:outline-none focus:ring-2 focus:ring-[#2F6B4F]" /><button type="button" disabled={pending || !rejectReason.trim()} onClick={() => { if (window.confirm("Submit this rejection reason to the referral record?")) { onReject(); setShowReject(false); } }} className="w-full rounded-md bg-rose-700 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50">Confirm rejection</button><button type="button" onClick={() => setShowReject(false)} className="w-full rounded-md px-3 py-1.5 text-xs text-slate-600 hover:bg-slate-50">Cancel</button></div>}
    </div>
    {nextAction && <p className="mt-2 text-[10px] leading-4 text-slate-500">{nextAction}</p>}
  </div>;
}

function OverviewTab({ referral, eventsQuery, nextAction, onOpenTab }) {
  const validation = referral.validation || {};
  const events = eventsQuery.data || [];
  const attentionCount = (validation.missing_fields || []).length + (validation.potential_conflicts || []).length;
  return <div className="grid gap-4 xl:grid-cols-[minmax(0,1.7fr)_minmax(17rem,0.8fr)]">
    <div className="space-y-4">
      <Panel title="Referral summary" eyebrow="Persisted record">
        <p className="text-sm leading-6 text-slate-700">{referral.extracted?.situation?.reason_for_referral || "The referral reason is not documented in this record."}</p>
        <div className="mt-5 grid gap-4 border-t border-slate-100 pt-4 sm:grid-cols-3">
          <SummaryFact label="Patient context" value={`${referral.extracted?.patient?.patient_age ?? "Age not documented"}${referral.extracted?.patient?.patient_sex ? ` · ${referral.extracted.patient.patient_sex}` : ""}`} />
          <SummaryFact label="Destination" value={referral.extracted?.recommendation?.referred_to || "Not documented"} />
          <SummaryFact label="Assigned clinician" value={referral.assigned_to || "Unassigned"} />
        </div>
      </Panel>
      <Panel title="Outstanding documentation" eyebrow="For review" action={<button type="button" onClick={() => onOpenTab("intelligence")} className="text-xs font-semibold text-[#1E4634] hover:underline">Open intelligence review</button>}>
        {attentionCount === 0 ? <p className="text-sm text-slate-600">No missing fields or potential conflicts are recorded by the validator.</p> : <ul className="space-y-2">
          {(validation.missing_fields || []).slice(0, 5).map((field) => <li key={`missing-${field}`} className="flex gap-2 text-sm text-slate-700"><Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" /><span><strong>{readableField(field)}</strong> — not documented</span></li>)}
          {(validation.potential_conflicts || []).slice(0, 3).map((finding, index) => <li key={`conflict-${index}`} className="flex gap-2 text-sm text-slate-700"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-700" /><span>{finding}</span></li>)}
        </ul>}
        <p className="mt-3 text-xs text-slate-500">These are documentation checks for clinician verification, not clinical decisions.</p>
      </Panel>
      <Panel title="Recent referral activity" action={<button type="button" onClick={() => onOpenTab("activity")} className="text-xs font-semibold text-[#1E4634] hover:underline">View activity</button>}>
        {eventsQuery.isLoading ? <InlineLoading label="Loading referral activity…" /> : eventsQuery.isError ? <InlineError error={eventsQuery.error} label="Referral activity could not be loaded." /> : events.length === 0 ? <p className="text-sm text-slate-500">No activity events are available.</p> : <div className="space-y-3">{events.slice(-3).reverse().map((event) => <ActivitySummary key={event.id} event={event} />)}</div>}
      </Panel>
    </div>
    <aside className="space-y-4">
      <ScorePanel validation={validation} compact />
      <Panel title="Workflow status">
        <ol className="space-y-3">{STATUS_FLOW.map((status, index) => {
          const currentIndex = STATUS_FLOW.indexOf(referral.status);
          const done = currentIndex >= 0 && index < currentIndex;
          const current = status === referral.status;
          return <li key={status} className="flex items-center gap-3"><span className={`grid h-6 w-6 shrink-0 place-items-center rounded-full text-[10px] font-bold ${done ? "bg-[#2F6B4F] text-white" : current ? "border-2 border-[#2F6B4F] bg-white text-[#1E4634]" : "bg-slate-100 text-slate-500"}`}>{done ? <CheckCircle2 className="h-3.5 w-3.5" /> : index + 1}</span><span className={`text-xs ${current ? "font-semibold text-slate-900" : "text-slate-600"}`}>{STATUS_LABEL[status]}</span>{current && <span className="ml-auto text-[10px] font-semibold text-[#2F6B4F]">Current</span>}</li>;
        })}</ol>
        {referral.status === "rejected" && <div className="mt-3 rounded-md border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900">Rejected{referral.rejection_reason ? `: ${referral.rejection_reason}` : ""}</div>}
        <p className="mt-4 text-[11px] leading-4 text-slate-500">Sent and acknowledged describe ClinBridge workflow state. No external hospital delivery is recorded.</p>
        {nextAction && <div className="mt-4 rounded-md bg-[#F1F7F2] p-3 text-xs text-[#1E4634]">Next available action: <strong>{nextAction}</strong></div>}
      </Panel>
      <Panel title="Record details"><InformationRows rows={[["Created", formatDate(referral.created_at)], ["Created by", referral.created_by || null], ["Intake source", intakeLabel(referral.intake_source)], ["Extraction status", extractionLabel(referral.ai_extraction_status)]]} /></Panel>
    </aside>
  </div>;
}

function SummaryFact({ label, value }) { return <div><dt className="text-[11px] font-medium uppercase tracking-wide text-slate-500">{label}</dt><dd className="mt-1 break-words text-sm font-medium text-slate-800">{value}</dd></div>; }

function ClinicalTab({ referral, patient }) {
  const extracted = referral.extracted || {};
  const patientDetails = patient ? [["Patient record", patient.id], ["Name", patient.name], ["Age", patient.age], ["Sex", patient.sex]] : [["Patient record", referral.patient_id], ["Age", extracted.patient?.patient_age], ["Sex", extracted.patient?.patient_sex]];
  return <div className="space-y-4" data-testid="clinicalData">
    <div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="text-lg font-semibold text-slate-950">Clinical information</h2><p className="mt-1 text-sm text-slate-600">Persisted structured fields from this referral record. Absence is shown as not documented.</p></div><span className="text-xs text-slate-500">Referral {referral.referral_id}</span></div>
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Patient information"><InformationRows rows={patientDetails.map((row) => [row[0], row[1]])} /></Panel>
      <Panel title="Referral and routing"><InformationRows rows={[["Referral reason", extracted.situation?.reason_for_referral], ["Documented urgency", extracted.situation?.urgency_documented], ["Destination", extracted.recommendation?.referred_to], ["Associated facility", referral.clinic_id], ["Referring clinician contact", extracted.recommendation?.referring_physician_contact]]} /></Panel>
      <Panel title="Clinical background"><InformationRows rows={[["Relevant history", extracted.background?.history], ["Medications", extracted.background?.medications], ["Allergies", extracted.background?.allergies]]} /></Panel>
      <Panel title="Assessment and investigations"><InformationRows rows={[["Blood pressure", extracted.assessment?.vitals?.blood_pressure], ["Heart rate", extracted.assessment?.vitals?.heart_rate], ["Oxygen saturation", extracted.assessment?.vitals?.spo2], ["Temperature", extracted.assessment?.vitals?.temperature], ["Investigations", extracted.assessment?.investigations], ["Documented diagnosis", extracted.assessment?.diagnosis_documented], ["Imaging", extracted.assessment?.imaging], ["Documented treatment", extracted.recommendation?.treatment_documented]]} /></Panel>
    </div>
    <p className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-xs leading-5 text-slate-600">Blank fields mean the information is not documented in this referral. They do not mean a negative clinical finding. No units or values have been inferred.</p>
  </div>;
}

function IntelligenceTab({ referral }) {
  const fields = useMemo(() => flattenFields(referral.extracted || {}), [referral.extracted]);
  const firstEvidenceField = fields.find((field) => hasAnyEvidence(referral.source_evidence?.[field.key]))?.key;
  const [selectedField, setSelectedField] = useState(firstEvidenceField || fields[0]?.key || "");
  const selected = fields.find((field) => field.key === selectedField) || fields[0];
  const evidence = referral.source_evidence?.[selected?.key];
  const evidenceIsV2 = isV2Evidence(evidence);
  const evidenceSourceText = referral.evidence_source_text || null;
  const validation = referral.validation || {};
  const groups = ["patient", "situation", "background", "assessment", "recommendation"];
  const aiBacked = referral.intake_source === "ai";
  return <div className="space-y-4" data-testid="intelligenceTab">
    <header><p className="text-xs font-semibold uppercase tracking-[0.13em] text-[#2F6B4F]">Information review</p><h2 className="mt-1 text-lg font-semibold text-slate-950">Original referral and structured information</h2><p className="mt-1 text-sm text-slate-600">Select a field to inspect any source excerpt stored with the persisted record.</p></header>
    {aiBacked && <div className="flex gap-3 rounded-lg border border-sky-200 bg-sky-50 p-4 text-sm text-sky-950"><Info className="mt-0.5 h-4 w-4 shrink-0" /><p><strong>Persisted extraction is authoritative.</strong> The preview is not stored as a referral. Re-review the structured result and source text here before approving; extraction may be run again during final submission.</p></div>}
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
      <Panel title="Original referral source" eyebrow={aiBacked ? "Provider-backed intake" : referral.is_demo ? "Synthetic scenario" : "Persisted source"}>
        <pre className="max-h-[34rem] overflow-auto whitespace-pre-wrap break-words rounded-lg border border-slate-200 bg-slate-50 p-4 font-mono text-xs leading-6 text-slate-700">{referral.raw_text || "No source text is stored on this referral."}</pre>
      </Panel>
      <div className="space-y-4">
        <Panel title="Structured information" eyebrow="Persisted values">
          <div className="space-y-5">{groups.map((group) => {
            const groupFields = fields.filter((field) => field.key.startsWith(`${group}.`));
            if (!groupFields.length) return null;
            return <section key={group}><h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">{group === "patient" ? "Patient" : group === "situation" ? "Referral situation" : group}</h3><div className="grid gap-2 sm:grid-cols-2">{groupFields.map((field) => {
              const text = valueText(field.value);
              return <button key={field.key} type="button" onClick={() => setSelectedField(field.key)} aria-pressed={selected?.key === field.key} className={`min-w-0 rounded-lg border p-3 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2F6B4F] ${selected?.key === field.key ? "border-[#2F6B4F] bg-[#F5F9F5]" : "border-slate-200 bg-white hover:bg-slate-50"}`}><span className="block text-[11px] font-medium text-slate-500">{readableField(field.key)}</span><span className={`mt-1 block break-words text-sm ${text === "Not documented" ? "italic text-slate-400" : "text-slate-900"}`}>{text}</span><span className="mt-2 inline-flex items-center gap-1 text-[10px] text-slate-500">{text === "Not documented" ? <Info className="h-3 w-3" /> : <CheckCircle2 className="h-3 w-3" />}{text === "Not documented" ? "Not documented" : "Structured value stored"}</span></button>;
            })}</div></section>;
          })}</div>
        </Panel>
        <Panel title={selected ? readableField(selected.key) : "Field evidence"} eyebrow="Evidence review">
          {evidenceIsV2 ? <EvidenceV2Panel evidence={evidence} sourceText={evidenceSourceText} /> : evidence?.source ? <div className="rounded-lg border border-amber-200 bg-amber-50 p-4"><p className="text-[11px] font-semibold uppercase tracking-wide text-amber-900">Heuristic source excerpt — not verified source location</p><blockquote className="mt-2 border-l-2 border-amber-400 pl-3 text-sm leading-6 text-amber-950">{evidence.source}</blockquote><p className="mt-2 text-xs text-amber-900">This excerpt is a local text match. It is not proof of clinical correctness and has no verified source offsets.</p></div> : <p className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm text-slate-600">No source excerpt is available for this field. Verify the value against the original referral.</p>}
          {selected && <div className="mt-3 grid gap-2 text-xs sm:grid-cols-2"><div><span className="text-slate-500">Persisted value</span><p className="mt-1 font-medium text-slate-800">{valueText(selected.value)}</p></div><div><span className="text-slate-500">Evidence status</span><p className="mt-1 font-medium text-slate-800">{evidenceIsV2 ? `${(evidence.supporting?.length || 0) + (evidence.conflicting?.length || 0)} span(s) · ${(evidence.items || []).length} item record(s)` : evidence?.source ? "Heuristic excerpt available" : "No excerpt returned"}</p></div></div>}
        </Panel>
      </div>
    </div>
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(18rem,0.8fr)]">
      <Panel title="Validation findings" eyebrow="Deterministic documentation checks">
        <Findings validation={validation} />
        <p className="mt-4 text-xs text-slate-500">Potential medication–allergy conflicts and other checks require clinician verification. They are not clinical decisions.</p>
      </Panel>
      <ScorePanel validation={validation} />
    </div>
  </div>;
}

function Findings({ validation }) {
  const missing = validation.missing_fields || [];
  const conflicts = validation.potential_conflicts || [];
  const duplicates = validation.possible_duplicates || [];
  if (!missing.length && !conflicts.length && !duplicates.length) return <p className="text-sm text-slate-600">No missing fields, potential conflicts, or possible duplicates were returned by the validator.</p>;
  return <ul className="space-y-3">{missing.map((field) => <li key={`missing-${field}`} className="flex gap-2 text-sm"><Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" /><span><strong>{readableField(field)}</strong><span className="block text-xs leading-5 text-slate-600">Not documented in the persisted referral. Verify with the source if this information is needed for handover.</span></span></li>)}{conflicts.map((finding, index) => <li key={`conflict-${index}`} className="flex gap-2 text-sm"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-700" /><span>{finding}<span className="mt-1 block text-xs leading-5 text-slate-600">Potential inconsistency detected by deterministic validation; clinician verification is required.</span></span></li>)}{duplicates.map((id) => <li key={`duplicate-${id}`} className="flex gap-2 text-sm"><Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-700" /><span>Possible similar referral: <strong>{id}</strong><span className="block text-xs leading-5 text-slate-600">This is a review-required match, not a confirmed duplicate.</span></span></li>)}</ul>;
}

function ScorePanel({ validation = {}, compact = false }) {
  return <Panel title="Documentation Quality Score" eyebrow="Completeness measure">
    <div className="flex items-end gap-2"><strong className="text-4xl font-semibold tracking-tight text-slate-950">{validation.quality_score ?? "—"}</strong><span className="pb-1 text-sm text-slate-500">/ 100</span></div>
    <p className="mt-1 text-xs font-semibold text-amber-800">Not a Clinical Risk Score</p>
    {!compact && <div className="mt-4 space-y-2 rounded-lg bg-slate-50 p-3 text-xs text-slate-700">
      <ScoreLine label="Base score" value={validation.base_score ?? 100} />
      <ScoreLine label="Missing critical fields" value={`${validation.missing_critical_count ?? 0} × 10 = −${(validation.missing_critical_count ?? 0) * 10}`} />
      <ScoreLine label="Potential conflicts" value={`${validation.conflict_count ?? 0} × 15 = −${(validation.conflict_count ?? 0) * 15}`} />
      <ScoreLine label="Missing optional fields" value={`${validation.missing_optional_count ?? 0} × 5 = −${(validation.missing_optional_count ?? 0) * 5}`} />
      <ScoreLine label="Persisted result" value={validation.quality_score ?? "—"} strong />
    </div>}
    {compact && <p className="mt-2 text-xs text-slate-500">Based on returned missing-field and potential-conflict counts. See Intelligence for the calculation breakdown.</p>}
    <p className="mt-3 text-[11px] leading-4 text-slate-500">This prototype score summarizes documentation completeness and validator findings. It does not predict patient outcomes or clinical risk.</p>
  </Panel>;
}
function ScoreLine({ label, value, strong }) { return <div className={`flex justify-between gap-3 ${strong ? "border-t border-slate-200 pt-2 font-semibold text-slate-900" : ""}`}><span>{label}</span><span className="text-right">{value}</span></div>; }

function SbarTab({ referral, user, canApprove, onRefresh }) {
  const [draft, setDraft] = useState(referral.sbar || "");
  const [savedEdit, setSavedEdit] = useState(false);
  const queryClient = useQueryClient();
  const isDirty = draft !== (referral.sbar || "");
  const approved = FINAL_STATUSES.has(referral.status);
  const approve = useMutation({
    mutationFn: () => approveReferral(referral.referral_id, isDirty ? draft : null),
    onSuccess: async (updated) => { await onRefresh(updated); setDraft(updated.sbar || ""); setSavedEdit(isDirty); toast.success("SBAR approved and saved by the backend."); },
    onError: (error) => toast.error(getErrorMessage(error, "Approval failed. Persisted SBAR and status were not changed.")),
  });
  const canEdit = canApprove && !approved;
  const sections = parseSbar(referral.sbar || "");

  return <div className="space-y-4" data-testid="sbarTab">
    <header><p className="text-xs font-semibold uppercase tracking-[0.13em] text-[#2F6B4F]">Clinician review</p><h2 className="mt-1 text-lg font-semibold text-slate-950">SBAR handover</h2><p className="mt-1 text-sm text-slate-600">Review the persisted handover draft. Approval is a clinician action recorded by the backend.</p></header>
    {referral.intake_source === "ai" && <div role="note" className="rounded-lg border border-sky-200 bg-sky-50 p-3 text-sm text-sky-950"><strong>Re-review required:</strong> the persisted extraction and SBAR are authoritative. They can differ from the earlier preview because extraction is re-run at creation.</div>}
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(17rem,0.7fr)]">
      <div className="space-y-4">
        <Panel title="Persisted SBAR draft" eyebrow={approved ? "Approved handover" : "Generated draft · clinician review required"}>
          {approved && <div className="mb-4 flex items-center gap-2 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm font-medium text-emerald-900"><CheckCircle2 className="h-4 w-4" /> Backend status confirms {STATUS_LABEL[referral.status].toLowerCase()}.</div>}
          {!approved && <div className="mb-4 flex items-center gap-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-950"><Info className="h-4 w-4 shrink-0" />This handover is a draft and has not been approved.</div>}
          <div className="grid gap-3 sm:grid-cols-2">
            {sections.length ? sections.map((section) => <section key={section.title} className="rounded-lg border border-slate-200 p-4"><h3 className="text-xs font-semibold uppercase tracking-wide text-[#1E4634]">{section.title}</h3><p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-700">{section.content || "Not documented"}</p></section>) : <p className="text-sm text-slate-500">No SBAR handover is stored.</p>}
          </div>
        </Panel>
        <SbarEvidencePanel referral={referral} />
        {canEdit && <Panel title="Edit handover before approval" eyebrow="Clinician-controlled">
          <label htmlFor="sbar-editor" className="mb-2 block text-xs font-medium text-slate-700">SBAR text</label>
          <textarea id="sbar-editor" value={draft} onChange={(event) => { setDraft(event.target.value); setSavedEdit(false); }} maxLength={10000} rows={16} className="w-full rounded-lg border border-slate-300 bg-white p-4 font-mono text-xs leading-5 text-slate-800 focus:outline-none focus:ring-2 focus:ring-[#2F6B4F]" />
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs"><span className="text-slate-500">{draft.length}/10,000 characters · edits are saved only when approved.</span>{isDirty && <span className="font-medium text-amber-800">Unsaved edit</span>}{savedEdit && !isDirty && <span className="font-medium text-emerald-800">Saved by backend</span>}</div>
          <button type="button" disabled={approve.isPending || !draft.trim() || !canApprove} onClick={() => { if (window.confirm("Approve this handover and save any edits? The backend will record the approval.")) approve.mutate(); }} className="mt-4 inline-flex items-center justify-center gap-2 rounded-lg bg-[#2F6B4F] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#1E4634] disabled:cursor-not-allowed disabled:opacity-50">{approve.isPending ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}{approve.isPending ? "Saving approval…" : isDirty ? "Save edits and approve" : "Approve handover"}</button>
        </Panel>}
        <details className="rounded-lg border border-slate-200 bg-white"><summary className="cursor-pointer px-4 py-3 text-xs font-semibold text-slate-700">View full persisted SBAR text</summary><pre className="whitespace-pre-wrap border-t border-slate-100 p-4 font-mono text-xs leading-5 text-slate-700">{referral.sbar || "No SBAR text stored."}</pre></details>
      </div>
      <aside className="space-y-4">
        <Panel title="Approval status"><div className="flex items-center gap-3"><span className={`grid h-9 w-9 place-items-center rounded-full ${approved ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-900"}`}>{approved ? <CheckCircle2 className="h-5 w-5" /> : <Clock3 className="h-5 w-5" />}</span><div><p className="text-sm font-semibold text-slate-900">{approved ? "Backend status is approved" : "Awaiting clinician approval"}</p><p className="text-xs text-slate-500">Current referral state: {STATUS_LABEL[referral.status]}</p></div></div>{!canApprove && !approved && <p className="mt-3 rounded-md bg-slate-50 p-3 text-xs leading-5 text-slate-600">Your role or referral ownership does not allow SBAR approval. Receiving clinicians cannot approve this referral.</p>}{!canApprove && user?.role === "receiving_clinician" && <p className="mt-2 text-xs text-slate-500">You can review the handover and use authorized receiving workflow actions.</p>}</Panel>
        <Panel title="Clinical safety"><ul className="space-y-2 text-xs leading-5 text-slate-600"><li>Generated content organizes documented information; it does not diagnose or prescribe.</li><li>Verify values against the original referral before approval.</li><li>Missing fields remain “Not documented.”</li></ul></Panel>
      </aside>
    </div>
  </div>;
}

function parseSbar(text) {
  const lines = text.split("\n");
  const headings = [
    ["S — SITUATION", "Situation"], ["B — BACKGROUND", "Background"], ["A — ASSESSMENT", "Assessment"], ["R — RECOMMENDATION / REQUEST", "Recommendation"],
  ];
  const sections = [];
  headings.forEach(([heading, title]) => {
    const start = lines.findIndex((line) => line.trim().toUpperCase() === heading);
    if (start < 0) return;
    const next = headings.map(([nextHeading]) => lines.findIndex((line) => line.trim().toUpperCase() === nextHeading)).filter((index) => index > start).sort((a, b) => a - b)[0];
    const end = next ?? lines.length;
    const content = lines.slice(start + 1, end).filter((line) => !line.startsWith("--- Referral Quality Score") && !line.startsWith("Prototype heuristic") && !line.startsWith("Score calculation:") && !line.startsWith("  Base:") && !line.startsWith("  Missing") && !line.startsWith("  Potential") && !line.startsWith("  Missing optional") && !line.startsWith("Missing information:")).join("\n").trim();
    sections.push({ title, content });
  });
  return sections;
}

function ActivityTab({ query }) {
  if (query.isLoading) return <InlineLoading label="Loading referral activity…" />;
  if (query.isError) return <InlineError error={query.error} label="Referral activity could not be loaded." />;
  const events = query.data || [];
  return <div className="max-w-4xl space-y-4" data-testid="activityTab"><header><h2 className="text-lg font-semibold text-slate-950">Referral activity</h2><p className="mt-1 text-sm text-slate-600">Persisted referral events in recorded order. The current audit store is application history, not a tamper-proof ledger.</p></header>{events.length === 0 ? <Panel title="No activity recorded"><p className="text-sm text-slate-500">No events are available for this referral.</p></Panel> : <ol className="relative space-y-4 border-l border-slate-200 pl-5">{events.map((event, index) => <li key={event.id || `${event.event_type}-${index}`} className="relative"><span className="absolute -left-[25px] top-1 grid h-3 w-3 place-items-center rounded-full border-2 border-white bg-[#2F6B4F] ring-1 ring-slate-200" /><ActivitySummary event={event} detailed /></li>)}</ol>}</div>;
}

function ActivitySummary({ event, detailed = false }) {
  const label = (event.event_type || "Activity").replace(/_/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
  return <article className={`rounded-lg border border-slate-200 bg-white p-4 ${detailed ? "" : "bg-slate-50/70"}`}><div className="flex flex-wrap items-start justify-between gap-2"><h3 className="text-sm font-semibold text-slate-900">{label}</h3><time className="text-xs text-slate-500">{formatDate(event.created_at)}</time></div><p className="mt-1 text-xs text-slate-600">{event.change_summary || "No additional event summary was stored."}</p><div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-500"><span>Actor: {event.actor_username || "System"}</span>{event.actor_role && <span>Role: {event.actor_role.replace(/_/g, " ")}</span>}{(event.old_status || event.new_status) && <span>State: {event.old_status || "—"} <ArrowRight className="inline h-3 w-3" /> {event.new_status || "—"}</span>}</div></article>;
}

function VersionsTab({ query, selectedVersion, setSelectedVersion, versionQuery }) {
  if (query.isLoading) return <InlineLoading label="Loading referral versions…" />;
  if (query.isError) return <InlineError error={query.error} label="Referral versions could not be loaded." />;
  const versions = query.data || [];
  return <div className="space-y-4" data-testid="versionsTab"><header><h2 className="text-lg font-semibold text-slate-950">Version history</h2><p className="mt-1 text-sm text-slate-600">Stored referral snapshots and their recorded change summaries. Historical snapshots are displayed as stored; field-level diffs are not inferred.</p></header>{versions.length === 0 ? <Panel title="No version snapshots"><p className="text-sm text-slate-500">No version history is available for this referral.</p></Panel> : <div className="grid gap-4 lg:grid-cols-[minmax(16rem,0.75fr)_minmax(0,1.25fr)]"><Panel title="Stored versions"><ol className="space-y-2">{versions.map((version) => <li key={version.version_number}><button type="button" onClick={() => setSelectedVersion(version.version_number)} aria-pressed={selectedVersion === version.version_number} className={`w-full rounded-lg border p-3 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2F6B4F] ${selectedVersion === version.version_number ? "border-[#2F6B4F] bg-[#F5F9F5]" : "border-slate-200 hover:bg-slate-50"}`}><span className="flex items-center justify-between gap-2"><strong className="text-sm text-slate-900">Version {version.version_number}</strong><time className="text-[11px] text-slate-500">{formatDate(version.created_at)}</time></span><span className="mt-1 block text-xs text-slate-600">{version.change_summary || "No change summary stored."}</span><span className="mt-1 block text-[11px] text-slate-500">Actor: {version.actor_username || "System"}</span></button></li>)}</ol></Panel><Panel title={selectedVersion ? `Version ${selectedVersion} snapshot` : "Select a stored version"}>
    {!selectedVersion ? <p className="text-sm text-slate-500">Choose a version to inspect its stored content.</p> : versionQuery.isLoading ? <InlineLoading label="Loading selected version…" /> : versionQuery.isError ? <InlineError error={versionQuery.error} label="The selected version could not be loaded." /> : versionQuery.data ? <VersionSnapshot record={versionQuery.data.data} /> : <p className="text-sm text-slate-500">No snapshot content was returned.</p>}
  </Panel></div>}</div>;
}

function VersionSnapshot({ record }) {
  if (!record) return <p className="text-sm text-slate-500">No snapshot data is stored.</p>;
  return <div className="space-y-3"><InformationRows rows={[["Referral ID", record.referral_id], ["Status", record.status], ["SBAR", record.sbar], ["Referral reason", record.extracted?.situation?.reason_for_referral], ["Destination", record.extracted?.recommendation?.referred_to]]} /><details className="rounded-md border border-slate-200"><summary className="cursor-pointer px-3 py-2 text-xs font-semibold text-slate-700">View complete stored snapshot</summary><pre className="max-h-[28rem] overflow-auto whitespace-pre-wrap border-t border-slate-100 p-3 font-mono text-[11px] leading-5 text-slate-700">{JSON.stringify(record, null, 2)}</pre></details></div>;
}

function InlineLoading({ label }) { return <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-600" role="status"><LoaderCircle className="h-4 w-4 animate-spin" />{label}</div>; }
function InlineError({ error, label }) { return <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900">{label} {getErrorMessage(error, "Please retry.")}</div>; }
function intakeLabel(source) { return ({ manual: "Manual entry", ai: "AI-assisted extraction", ai_fallback: "AI fallback", demo: "Synthetic deterministic demo" })[source] || source || "Not available"; }
function extractionLabel(status) { return ({ success: "Provider extraction completed", failed: "Extraction failed", unavailable: "Provider unavailable", malformed: "Provider output rejected", not_used: "Not used" })[status] || "Not available"; }

