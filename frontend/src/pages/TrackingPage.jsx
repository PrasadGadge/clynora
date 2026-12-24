import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  ArrowRight,
  CalendarDays,
  CheckCircle2,
  Clock,
  FilePlus2,
  FilterX,
  Info,
  ListTodo,
  RefreshCw,
  RotateCcw,
  Search,
  UserCheck,
  X,
  XCircle,
} from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import { ROLE_LABEL } from "../constants/roles";
import { TEST_IDS } from "../constants/testIds/clinbridge";
import { StatusBadge } from "../components/StatusBadges";
import AssignmentModal from "../components/AssignmentModal";
import WorkflowActionControls from "../components/WorkflowActionControls";
import {
  getErrorMessage,
  getReferralHistory,
  listReferrals,
  STATUS_LABEL,
  STATUS_VALUES,
} from "../lib/api";
import {
  canAssignReferral,
  canCreateReferrals,
  filterReferrals,
  formatReferralDate,
  formatReferralDateTime,
  getAvailableWorkflowActions,
  getLastWorkflowDate,
  getStatusCounts,
  STATUS_GROUPS,
} from "./referralOperations";

const EMPTY_REFERRALS = [];

const LIFECYCLE_STEPS = [
  { key: "created", label: "Created", detail: "Intake recorded" },
  { key: "reviewed", label: "Reviewed", detail: "Initial review" },
  { key: "approved", label: "Approved", detail: "SBAR approved" },
  { key: "sent", label: "Sent", detail: "Marked as sent in ClinBridge" },
  { key: "acknowledged", label: "Acknowledged", detail: "Internal receipt recorded" },
  { key: "closed", label: "Closed", detail: "Handover completed" },
];

const LINEAR_ORDER = ["created", "reviewed", "approved", "sent", "acknowledged", "closed"];

function PatientContext({ referral }) {
  if (referral.patient_id) return <span className="font-mono text-xs text-slate-800">{referral.patient_id}</span>;
  const demographics = referral.extracted?.patient;
  const parts = [
    demographics?.patient_age ? `${demographics.patient_age} yrs` : null,
    demographics?.patient_sex,
  ].filter(Boolean);
  return parts.length ? <span className="text-xs text-slate-700">{parts.join(" · ")}</span> : <span className="text-xs text-slate-400">Not documented</span>;
}

function WorkflowStepper({ status, rejectionReason }) {
  const isRejected = status === "rejected";
  const currentIndex = LINEAR_ORDER.indexOf(status);

  return (
    <div className="space-y-2.5" data-testid="tracking-workflow-stepper">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold text-slate-700">Persisted workflow lifecycle</span>
        <span className="text-[11px] text-slate-500">
          Current: <strong>{STATUS_LABEL[status] || status}</strong>
        </span>
      </div>

      {isRejected && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900 flex items-start gap-2">
          <XCircle className="h-4 w-4 text-rose-600 shrink-0 mt-0.5" aria-hidden="true" />
          <div>
            <div className="font-semibold">Rejected — returned for revision or coordination</div>
            {rejectionReason && <div className="mt-0.5 text-rose-800">Reason: {rejectionReason}</div>}
            <div className="mt-1 text-[11px] text-rose-700 flex items-center gap-1">
              <RotateCcw className="h-3 w-3" aria-hidden="true" /> Authorized roles may reopen this referral back to Created.
            </div>
          </div>
        </div>
      )}

      <ol className="grid grid-cols-2 sm:grid-cols-3 gap-2" aria-label="Referral workflow stages">
        {LIFECYCLE_STEPS.map((step, index) => {
          const isCurrent = !isRejected && step.key === status;
          const isCompleted = !isRejected && currentIndex > index;
          const stateText = isCurrent ? "Current stage" : isCompleted ? "Completed" : isRejected ? "Paused (rejected)" : "Pending";

          return (
            <li
              key={step.key}
              className={`rounded-lg border px-2.5 py-2 text-xs transition-colors ${
                isCurrent
                  ? "border-[#2F6B4F] bg-emerald-50/80 text-emerald-950"
                  : isCompleted
                    ? "border-emerald-200 bg-white text-slate-800"
                    : "border-slate-200 bg-slate-50/70 text-slate-500"
              }`}
            >
              <div className="flex items-center justify-between gap-1">
                <span className="font-semibold">{step.label}</span>
                {isCompleted ? (
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 shrink-0" aria-hidden="true" />
                ) : isCurrent ? (
                  <Clock className="h-3.5 w-3.5 text-[#2F6B4F] shrink-0" aria-hidden="true" />
                ) : null}
              </div>
              <div className="text-[11px] mt-0.5 opacity-85">{step.detail}</div>
              <span className="sr-only"> ({stateText})</span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function TrackingDetailPanel({ referral, user, onClose, onOpenAssign }) {
  const {
    data: history = [],
    isLoading: loadingHistory,
    error: historyError,
  } = useQuery({
    queryKey: ["referral-history", referral.referral_id],
    queryFn: () => getReferralHistory(referral.referral_id),
    enabled: Boolean(referral?.referral_id),
  });

  const sbarApproved = ["approved", "sent", "acknowledged", "closed"].includes(referral.status);
  const canAssign = canAssignReferral(referral, user);

  return (
    <aside
      className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-5"
      aria-label={`Tracking details for ${referral.referral_id}`}
      data-testid="tracking-detail-panel"
    >
      <div className="flex items-start justify-between gap-3 border-b border-slate-100 pb-4">
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-mono text-sm font-bold text-slate-900">{referral.referral_id}</span>
            <StatusBadge status={referral.status} />
            {referral.is_demo && (
              <span className="text-[10px] font-semibold uppercase tracking-wide px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200">
                Synthetic demo
              </span>
            )}
          </div>
          <p className="text-xs text-slate-600 mt-1">
            {referral.extracted?.situation?.reason_for_referral || "Reason for referral not documented"}
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close tracking detail panel"
          className="p-1.5 rounded-md text-slate-400 hover:text-slate-700 hover:bg-slate-100"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {referral.status === "sent" && (
        <div className="rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900 flex items-start gap-2">
          <Info className="h-4 w-4 shrink-0 mt-0.5 text-sky-700" aria-hidden="true" />
          <span>
            <strong>Marked as sent in ClinBridge:</strong> This status records an internal workflow milestone only. External hospital delivery is not connected.
          </span>
        </div>
      )}

      <dl className="grid grid-cols-2 gap-3 text-xs bg-slate-50/80 border border-slate-200/70 rounded-lg p-3">
        <div>
          <dt className="text-slate-500">Origin / Author</dt>
          <dd className="font-medium text-slate-900 mt-0.5">{referral.created_by || "Not recorded"}</dd>
        </div>
        <div>
          <dt className="text-slate-500">Destination</dt>
          <dd className="font-medium text-slate-900 mt-0.5">
            {referral.extracted?.recommendation?.referred_to || "Not documented"}
          </dd>
        </div>
        <div>
          <dt className="text-slate-500">Facility ID</dt>
          <dd className="font-mono text-slate-900 mt-0.5">{referral.clinic_id || "Not assigned"}</dd>
        </div>
        <div>
          <dt className="text-slate-500">Assigned clinician</dt>
          <dd className="font-medium text-slate-900 mt-0.5 flex items-center justify-between gap-2">
            <span>{referral.assigned_to || "Unassigned"}</span>
            {canAssign && (
              <button
                type="button"
                onClick={() => onOpenAssign(referral)}
                className="text-[11px] font-semibold text-[#2F6B4F] hover:underline"
                data-testid="detail-assign-btn"
              >
                {referral.assigned_to ? "Reassign" : "Assign"}
              </button>
            )}
          </dd>
        </div>
        <div>
          <dt className="text-slate-500">Patient context</dt>
          <dd className="mt-0.5"><PatientContext referral={referral} /></dd>
        </div>
        <div>
          <dt className="text-slate-500">SBAR review state</dt>
          <dd className="font-medium text-slate-900 mt-0.5">
            {sbarApproved ? "Approved handover" : referral.sbar ? "Draft — pending approval" : "Not generated"}
          </dd>
        </div>
      </dl>

      <WorkflowStepper status={referral.status} rejectionReason={referral.rejection_reason} />

      <div className="space-y-2 border-t border-slate-100 pt-4">
        <div className="text-xs font-semibold text-slate-700">Available workflow actions</div>
        <WorkflowActionControls referral={referral} user={user} compact />
        {getAvailableWorkflowActions(referral, user).length === 0 && (
          <p className="text-xs text-slate-500">
            No workflow transition is available for your role in the current state.
          </p>
        )}
      </div>

      <div className="space-y-2 border-t border-slate-100 pt-4">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold text-slate-700">Persisted event timeline</span>
          <span className="text-[11px] text-slate-500">{history.length} events</span>
        </div>
        {loadingHistory && <p className="text-xs text-slate-500">Loading event timeline…</p>}
        {historyError && (
          <p className="text-xs text-rose-700">
            {getErrorMessage(historyError, "Unable to load referral history.")}
          </p>
        )}
        {!loadingHistory && !historyError && history.length === 0 && (
          <p className="text-xs text-slate-500">No persisted events recorded for this referral.</p>
        )}
        {!loadingHistory && !historyError && history.length > 0 && (
          <ol className="space-y-2 max-h-56 overflow-y-auto pr-1">
            {[...history].reverse().map((event) => (
              <li
                key={event.id}
                className="rounded-lg border border-slate-200/80 bg-slate-50/70 px-3 py-2 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900">
                    {event.event_type?.replace(/_/g, " ") || "Workflow event"}
                  </span>
                  <span className="text-[11px] text-slate-500">
                    {formatReferralDateTime(event.created_at)}
                  </span>
                </div>
                {event.old_status && event.new_status && (
                  <div className="text-[11px] text-slate-600 mt-0.5">
                    {STATUS_LABEL[event.old_status] || event.old_status} → {STATUS_LABEL[event.new_status] || event.new_status}
                  </div>
                )}
                {event.change_summary && (
                  <div className="text-[11px] text-slate-700 mt-0.5">{event.change_summary}</div>
                )}
                <div className="text-[10px] text-slate-500 mt-1">
                  Actor: {event.actor_username || "system"} ({event.actor_role || "unknown"})
                </div>
              </li>
            ))}
          </ol>
        )}
      </div>

      <div className="pt-2 border-t border-slate-100 flex items-center justify-between gap-2">
        <Link
          to={`/app/referrals/${encodeURIComponent(referral.referral_id)}`}
          className="cb-button cb-button--primary w-full justify-center"
        >
          Open 6-tab Referral Workspace <ArrowRight aria-hidden="true" />
        </Link>
      </div>
    </aside>
  );
}

export default function TrackingPage() {
  const { user } = useAuth();
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [destination, setDestination] = useState("");
  const [assignedTo, setAssignedTo] = useState("");
  const [createdFrom, setCreatedFrom] = useState("");
  const [createdTo, setCreatedTo] = useState("");
  const [selectedReferralId, setSelectedReferralId] = useState(null);
  const [assignModalReferral, setAssignModalReferral] = useState(null);

  const { data, isLoading, isFetching, error, refetch } = useQuery({
    queryKey: ["referrals"],
    queryFn: listReferrals,
    refetchOnMount: "always",
  });

  const referrals = data || EMPTY_REFERRALS;
  const { counts } = useMemo(() => getStatusCounts(referrals), [referrals]);
  const filtered = useMemo(
    () =>
      filterReferrals(referrals, {
        query,
        status: statusFilter,
        destination,
        assignedTo,
        createdFrom,
        createdTo,
      }),
    [referrals, query, statusFilter, destination, assignedTo, createdFrom, createdTo]
  );

  const assignees = useMemo(
    () => [...new Set(referrals.map((r) => r.assigned_to).filter(Boolean))].sort((a, b) => a.localeCompare(b)),
    [referrals]
  );

  const selectedReferral = useMemo(
    () => referrals.find((r) => r.referral_id === selectedReferralId) || null,
    [referrals, selectedReferralId]
  );

  const canCreate = canCreateReferrals(user?.role);

  const activeFilters = [
    ...(query.trim() ? [{ label: `Search: ${query.trim()}`, clear: () => setQuery("") }] : []),
    ...(statusFilter !== "all" ? [{ label: `Status: ${STATUS_LABEL[statusFilter]}`, clear: () => setStatusFilter("all") }] : []),
    ...(destination ? [{ label: `Destination: ${destination}`, clear: () => setDestination("") }] : []),
    ...(assignedTo ? [{ label: `Assigned: ${assignedTo}`, clear: () => setAssignedTo("") }] : []),
    ...(createdFrom ? [{ label: `From: ${createdFrom}`, clear: () => setCreatedFrom("") }] : []),
    ...(createdTo ? [{ label: `Through: ${createdTo}`, clear: () => setCreatedTo("") }] : []),
  ];

  const clearFilters = () => {
    setQuery("");
    setStatusFilter("all");
    setDestination("");
    setAssignedTo("");
    setCreatedFrom("");
    setCreatedTo("");
  };

  return (
    <div data-testid={TEST_IDS.trackingRoot} className="ops-register space-y-5">
      <header className="ops-page-heading">
        <div>
          <p className="ops-eyebrow">COORDINATION / HANDOVER TRACKING</p>
          <h1>Handover Tracking</h1>
          <p className="ops-page-heading__description">
            Track referral lifecycle progress, internal handover status, assignments, and event history across records visible to{" "}
            <strong>{user?.fullName || user?.username}</strong> ({ROLE_LABEL[user?.role] || user?.role}).
          </p>
          <p className="ops-scope-note">
            Account-visible scope · {referrals.length} authorized referral{referrals.length === 1 ? "" : "s"}
          </p>
        </div>
        <div className="ops-page-heading__actions">
          <Link className="cb-button cb-button--secondary" to="/app/work-queue">
            <ListTodo aria-hidden="true" /> My Work Queue
          </Link>
          {canCreate && (
            <Link className="cb-button cb-button--primary" to="/app/new">
              <FilePlus2 aria-hidden="true" /> New referral
            </Link>
          )}
        </div>
      </header>

      <div
        className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-2.5 text-xs text-slate-700 flex items-start gap-2.5"
        role="note"
        data-testid="external-delivery-notice"
      >
        <Info className="h-4 w-4 text-[#2F6B4F] shrink-0 mt-0.5" aria-hidden="true" />
        <span>
          <strong>Internal workflow tracking:</strong> “Marked as sent in ClinBridge” and internal acknowledgements track coordination inside this prototype only. No external hospital delivery connector or verified transmission receipt exists.
        </span>
      </div>

      {/* Status Summary Strip */}
      <section aria-label="Authorized referral counts by status" className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5">
        {STATUS_GROUPS.map((group) => {
          const active = statusFilter === group.status;
          return (
            <button
              key={group.status}
              type="button"
              onClick={() => setStatusFilter(active ? "all" : group.status)}
              aria-pressed={active}
              data-testid={`tracking-summary-${group.status}`}
              className={`text-left rounded-lg border p-3 transition-colors ${
                active
                  ? "border-[#2F6B4F] bg-emerald-50/80 ring-1 ring-[#2F6B4F]/30"
                  : "border-slate-200 bg-white hover:border-slate-300"
              }`}
            >
              <div className="text-[11px] font-semibold text-slate-600">{group.label}</div>
              <div className="text-xl font-bold text-slate-900 mt-1 font-mono">{counts[group.status]}</div>
            </button>
          );
        })}
      </section>

      {/* Filters */}
      <section className="ops-filter-panel" aria-label="Handover tracking filters">
        <div className="ops-filter-panel__search">
          <Search aria-hidden="true" />
          <label className="sr-only" htmlFor="tracking-search">Search referrals</label>
          <input
            id="tracking-search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search referral ID, patient ID, destination, clinician, or reason"
          />
          {query && (
            <button type="button" onClick={() => setQuery("")} aria-label="Clear search">
              <X aria-hidden="true" />
            </button>
          )}
        </div>
        <div className="ops-filter-panel__controls">
          <label>
            Status
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="all">All statuses</option>
              {STATUS_VALUES.map((val) => (
                <option key={val} value={val}>{STATUS_LABEL[val]}</option>
              ))}
            </select>
          </label>
          <label>
            Destination
            <input
              value={destination}
              onChange={(e) => setDestination(e.target.value)}
              placeholder="Any destination"
            />
          </label>
          <label>
            Assigned clinician
            <select value={assignedTo} onChange={(e) => setAssignedTo(e.target.value)}>
              <option value="">All assignments</option>
              {assignees.map((assignee) => (
                <option key={assignee} value={assignee}>{assignee}</option>
              ))}
            </select>
          </label>
          <label>
            <span><CalendarDays aria-hidden="true" /> Created from</span>
            <input
              type="date"
              value={createdFrom}
              max={createdTo || undefined}
              onChange={(e) => setCreatedFrom(e.target.value)}
            />
          </label>
          <label>
            <span><CalendarDays aria-hidden="true" /> Created through</span>
            <input
              type="date"
              value={createdTo}
              min={createdFrom || undefined}
              onChange={(e) => setCreatedTo(e.target.value)}
            />
          </label>
        </div>
        <div className="ops-filter-panel__footer">
          <span>
            {isLoading
              ? "Loading authorized tracking records…"
              : `${filtered.length} of ${referrals.length} visible referral${referrals.length === 1 ? "" : "s"}`}
            {isFetching && !isLoading ? " · Updating" : ""}
          </span>
          {activeFilters.length > 0 && (
            <button className="ops-clear-filters" type="button" onClick={clearFilters}>
              <FilterX aria-hidden="true" /> Clear all
            </button>
          )}
        </div>
        {activeFilters.length > 0 && (
          <ul className="ops-filter-chips" aria-label="Active filters">
            {activeFilters.map((f) => (
              <li key={f.label}>
                <span>{f.label}</span>
                <button type="button" onClick={f.clear} aria-label={`Remove ${f.label} filter`}>
                  <X aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {isLoading && !data && (
        <div className="ops-register-loading" aria-busy="true" role="status">
          <span>Loading handover tracking records…</span>
          <div className="ops-register-loading__row" />
          <div className="ops-register-loading__row" />
        </div>
      )}

      {error && !data && (
        <section className="ops-error" role="alert" data-testid={TEST_IDS.errorState}>
          <AlertCircle aria-hidden="true" />
          <div>
            <strong>Unable to load handover tracking</strong>
            <p>{getErrorMessage(error, "Check the server connection and try again.")}</p>
            <button type="button" onClick={() => refetch()}>
              <RefreshCw aria-hidden="true" /> Try again
            </button>
          </div>
        </section>
      )}

      {!isLoading && !error && filtered.length === 0 && (
        <section className="ops-register-empty" data-testid={TEST_IDS.emptyState}>
          <Search aria-hidden="true" />
          <h2>{referrals.length ? "No matching referrals" : "No referrals to track yet"}</h2>
          <p>
            {referrals.length
              ? "Adjust or clear the selected filters to view other authorized referrals."
              : "Referrals visible to your account will appear here once created or assigned."}
          </p>
          {activeFilters.length > 0 && (
            <button type="button" onClick={clearFilters}>Clear filters</button>
          )}
        </section>
      )}

      {!isLoading && !error && filtered.length > 0 && (
        <div className={`grid gap-5 ${selectedReferral ? "lg:grid-cols-12 items-start" : "grid-cols-1"}`}>
          <div className={selectedReferral ? "lg:col-span-7 space-y-3" : "space-y-3"}>
            {/* Desktop Table */}
            <div className="ops-register-table-wrap">
              <table className="ops-register-table">
                <caption className="sr-only">Handover tracking list of authorized referrals</caption>
                <thead>
                  <tr>
                    <th scope="col">Referral</th>
                    <th scope="col">Patient</th>
                    <th scope="col">Destination</th>
                    <th scope="col">Status</th>
                    <th scope="col">Assigned</th>
                    <th scope="col">Latest milestone</th>
                    <th scope="col">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((referral) => {
                    const isSelected = selectedReferralId === referral.referral_id;
                    const nextActions = getAvailableWorkflowActions(referral, user);
                    const lastDate = getLastWorkflowDate(referral);
                    return (
                      <tr
                        key={referral.referral_id}
                        data-testid={`tracking-row-${referral.referral_id}`}
                        className={isSelected ? "bg-emerald-50/50" : undefined}
                      >
                        <td>
                          <button
                            type="button"
                            onClick={() => setSelectedReferralId(isSelected ? null : referral.referral_id)}
                            className="font-mono text-xs font-semibold text-[#2F6B4F] hover:underline text-left"
                          >
                            {referral.referral_id}
                          </button>
                          <div className="text-[11px] text-slate-500">
                            Created {formatReferralDate(referral.created_at)}
                          </div>
                        </td>
                        <td><PatientContext referral={referral} /></td>
                        <td className="text-xs text-slate-700">
                          {referral.extracted?.recommendation?.referred_to || <span className="text-slate-400">Not documented</span>}
                        </td>
                        <td><StatusBadge status={referral.status} /></td>
                        <td className="text-xs text-slate-700">
                          <span className="inline-flex items-center gap-1">
                            {referral.assigned_to ? (
                              <>
                                <UserCheck className="h-3.5 w-3.5 text-[#2F6B4F]" aria-hidden="true" />
                                <span className="font-mono">{referral.assigned_to}</span>
                              </>
                            ) : (
                              <span className="text-slate-400">Unassigned</span>
                            )}
                          </span>
                        </td>
                        <td className="text-xs text-slate-600">{formatReferralDate(lastDate)}</td>
                        <td>
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => setSelectedReferralId(isSelected ? null : referral.referral_id)}
                              className="text-xs font-semibold text-[#2F6B4F] hover:underline whitespace-nowrap"
                            >
                              {isSelected ? "Hide details" : nextActions.length > 0 ? nextActions[0].label : "Inspect"}
                            </button>
                            <Link
                              to={`/app/referrals/${encodeURIComponent(referral.referral_id)}`}
                              className="text-xs text-slate-500 hover:text-slate-900 whitespace-nowrap"
                              aria-label={`Open workspace for ${referral.referral_id}`}
                            >
                              Workspace →
                            </Link>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Mobile Cards */}
            <div className="ops-register-cards">
              {filtered.map((referral) => {
                const isSelected = selectedReferralId === referral.referral_id;
                return (
                  <article key={referral.referral_id} className="ops-referral-card">
                    <div className="ops-referral-card__top">
                      <button
                        type="button"
                        onClick={() => setSelectedReferralId(isSelected ? null : referral.referral_id)}
                        className="ops-mono font-semibold text-[#2F6B4F]"
                      >
                        {referral.referral_id}
                      </button>
                      <StatusBadge status={referral.status} />
                    </div>
                    <dl className="ops-referral-card__details">
                      <div><dt>Patient</dt><dd><PatientContext referral={referral} /></dd></div>
                      <div><dt>Destination</dt><dd>{referral.extracted?.recommendation?.referred_to || "Not documented"}</dd></div>
                      <div><dt>Assigned</dt><dd>{referral.assigned_to || "Unassigned"}</dd></div>
                      <div><dt>Created</dt><dd>{formatReferralDate(referral.created_at)}</dd></div>
                    </dl>
                    <div className="flex items-center justify-between gap-3 pt-2 border-t border-slate-100">
                      <button
                        type="button"
                        onClick={() => setSelectedReferralId(isSelected ? null : referral.referral_id)}
                        className="text-xs font-semibold text-[#2F6B4F]"
                      >
                        {isSelected ? "Hide tracking details" : "Inspect tracking"}
                      </button>
                      <Link
                        className="text-xs font-medium text-slate-700"
                        to={`/app/referrals/${encodeURIComponent(referral.referral_id)}`}
                      >
                        Open workspace →
                      </Link>
                    </div>
                  </article>
                );
              })}
            </div>

            <p className="ops-register-note">
              Showing all records returned by the authorized referral endpoint. This list is currently unpaginated; detailed event history loads only when a referral is selected.
            </p>
          </div>

          {selectedReferral && (
            <div className="lg:col-span-5">
              <TrackingDetailPanel
                referral={selectedReferral}
                user={user}
                onClose={() => setSelectedReferralId(null)}
                onOpenAssign={(ref) => setAssignModalReferral(ref)}
              />
            </div>
          )}
        </div>
      )}

      <AssignmentModal
        referral={assignModalReferral}
        open={Boolean(assignModalReferral)}
        onClose={() => setAssignModalReferral(null)}
      />
    </div>
  );
}
