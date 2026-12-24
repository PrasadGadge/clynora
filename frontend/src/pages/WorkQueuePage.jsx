import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  ArrowRight,
  Building2,
  FilePlus2,
  Info,
  ListTodo,
  RefreshCw,
  Route as RouteIcon,
  UserCheck,
} from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import { ROLE_LABEL } from "../constants/roles";
import { TEST_IDS } from "../constants/testIds/clinbridge";
import { StatusBadge } from "../components/StatusBadges";
import AssignmentModal from "../components/AssignmentModal";
import WorkflowActionControls from "../components/WorkflowActionControls";
import { getErrorMessage, listReferrals } from "../lib/api";
import {
  canAssignReferral,
  canCreateReferrals,
  formatReferralDate,
  getRoleWorkQueues,
} from "./referralOperations";

const EMPTY_REFERRALS = [];

const ROLE_DESCRIPTION = {
  admin: "System-wide prototype oversight across all authorized referrals, approvals, assignments, and closures.",
  coordinator: "Coordinate referral routing, clinician assignments, internal handovers, and acknowledgement follow-up.",
  referring_clinician: "Review your authored referrals, approve SBAR handovers, and mark approved handovers as sent internally.",
  receiving_clinician: "Review assigned incoming or unassigned facility-scoped referrals, acknowledge receipt, and close completed handovers.",
};

function PatientSummary({ referral }) {
  if (referral.patient_id) return <span className="font-mono">{referral.patient_id}</span>;
  const demographics = referral.extracted?.patient;
  const parts = [
    demographics?.patient_age ? `${demographics.patient_age} yrs` : null,
    demographics?.patient_sex,
  ].filter(Boolean);
  return parts.length ? <span>{parts.join(" · ")}</span> : <span className="text-slate-400">Not documented</span>;
}

export default function WorkQueuePage() {
  const { user } = useAuth();
  const [activeBucketKey, setActiveBucketKey] = useState("all");
  const [assignModalReferral, setAssignModalReferral] = useState(null);

  const { data, isLoading, isFetching, error, refetch } = useQuery({
    queryKey: ["referrals"],
    queryFn: listReferrals,
    refetchOnMount: "always",
  });

  const referrals = data || EMPTY_REFERRALS;
  const queues = useMemo(() => getRoleWorkQueues(referrals, user), [referrals, user]);
  const visibleQueues = useMemo(() => {
    if (activeBucketKey === "all") return queues.filter((q) => q.items.length > 0);
    return queues.filter((q) => q.key === activeBucketKey);
  }, [queues, activeBucketKey]);

  const canCreate = canCreateReferrals(user?.role);
  const roleLabel = ROLE_LABEL[user?.role] || user?.role;

  return (
    <div className="ops-register space-y-5" data-testid="work-queue-root">
      <header className="ops-page-heading">
        <div>
          <p className="ops-eyebrow">COORDINATION / MY WORK QUEUE</p>
          <h1>{roleLabel} Work Queue</h1>
          <p className="ops-page-heading__description">
            {ROLE_DESCRIPTION[user?.role] || "Actionable referrals scoped to your role and authorization."}
          </p>
          <p className="ops-scope-note">
            Signed in as <strong>{user?.fullName || user?.username}</strong> · {referrals.length} authorized referral{referrals.length === 1 ? "" : "s"}
            {isFetching && !isLoading ? " · Updating" : ""}
          </p>
        </div>
        <div className="ops-page-heading__actions">
          <Link className="cb-button cb-button--secondary" to="/app/tracking">
            <RouteIcon aria-hidden="true" /> Handover Tracking
          </Link>
          {canCreate && (
            <Link className="cb-button cb-button--primary" to="/app/new">
              <FilePlus2 aria-hidden="true" /> New referral
            </Link>
          )}
        </div>
      </header>

      <div className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-2.5 text-xs text-slate-700 flex items-start gap-2.5" role="note">
        <Info className="h-4 w-4 text-[#2F6B4F] shrink-0 mt-0.5" aria-hidden="true" />
        <span>
          Queue items reflect actual persisted referral states and server-enforced role permissions. “Sent” marks internal ClinBridge workflow state only.
        </span>
      </div>

      {/* Queue Selector Pills */}
      {!isLoading && !error && (
        <section aria-label="Work queue categories" className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setActiveBucketKey("all")}
            aria-pressed={activeBucketKey === "all"}
            className={`px-3 py-1.5 rounded-full text-xs font-semibold border transition-colors ${
              activeBucketKey === "all"
                ? "bg-[#2F6B4F] text-white border-[#2F6B4F]"
                : "bg-white text-slate-700 border-slate-200 hover:border-slate-300"
            }`}
          >
            All active queues ({referrals.length})
          </button>
          {queues.map((bucket) => {
            const active = activeBucketKey === bucket.key;
            return (
              <button
                key={bucket.key}
                type="button"
                onClick={() => setActiveBucketKey(bucket.key)}
                aria-pressed={active}
                data-testid={`queue-tab-${bucket.key}`}
                className={`px-3 py-1.5 rounded-full text-xs font-semibold border transition-colors ${
                  active
                    ? "bg-[#2F6B4F] text-white border-[#2F6B4F]"
                    : "bg-white text-slate-700 border-slate-200 hover:border-slate-300"
                }`}
              >
                {bucket.label} ({bucket.items.length})
              </button>
            );
          })}
        </section>
      )}

      {isLoading && !data && (
        <div className="ops-register-loading" aria-busy="true" role="status">
          <span>Loading your role work queue…</span>
          <div className="ops-register-loading__row" />
          <div className="ops-register-loading__row" />
        </div>
      )}

      {error && !data && (
        <section className="ops-error" role="alert" data-testid={TEST_IDS.errorState}>
          <AlertCircle aria-hidden="true" />
          <div>
            <strong>Unable to load work queue</strong>
            <p>{getErrorMessage(error, "Check the server connection and try again.")}</p>
            <button type="button" onClick={() => refetch()}>
              <RefreshCw aria-hidden="true" /> Try again
            </button>
          </div>
        </section>
      )}

      {!isLoading && !error && visibleQueues.length === 0 && (
        <section className="ops-register-empty" data-testid={TEST_IDS.emptyState}>
          <ListTodo aria-hidden="true" />
          <h2>No referrals in this queue</h2>
          <p>
            {referrals.length === 0
              ? "There are currently no referrals within your authorized account scope."
              : "No referrals currently match this queue category."}
          </p>
          {activeBucketKey !== "all" && (
            <button type="button" onClick={() => setActiveBucketKey("all")}>
              Show all queues
            </button>
          )}
        </section>
      )}

      {!isLoading && !error && visibleQueues.length > 0 && (
        <div className="space-y-6">
          {visibleQueues.map((bucket) => (
            <section
              key={bucket.key}
              aria-labelledby={`queue-heading-${bucket.key}`}
              className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden"
              data-testid={`queue-section-${bucket.key}`}
            >
              <div className="px-5 py-3.5 border-b border-slate-100 bg-slate-50/70 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 id={`queue-heading-${bucket.key}`} className="text-sm font-bold text-slate-900">
                    {bucket.label}
                  </h2>
                  <p className="text-xs text-slate-500">{bucket.description}</p>
                </div>
                <span className="font-mono text-xs font-semibold text-slate-600 bg-white border border-slate-200 px-2.5 py-0.5 rounded-full">
                  {bucket.items.length}
                </span>
              </div>

              {bucket.items.length === 0 ? (
                <div className="p-6 text-center text-xs text-slate-500">
                  No referrals in this queue.
                </div>
              ) : (
                <div className="divide-y divide-slate-100">
                  {bucket.items.map((referral) => {
                    const allowAssign = canAssignReferral(referral, user);
                    return (
                      <article
                        key={`${bucket.key}-${referral.referral_id}`}
                        className="p-4 sm:px-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4 hover:bg-slate-50/50 transition-colors"
                        data-testid={`queue-item-${referral.referral_id}`}
                      >
                        <div className="space-y-1.5 min-w-0">
                          <div className="flex items-center gap-2.5 flex-wrap">
                            <Link
                              to={`/app/referrals/${encodeURIComponent(referral.referral_id)}`}
                              className="font-mono text-sm font-bold text-[#2F6B4F] hover:underline"
                            >
                              {referral.referral_id}
                            </Link>
                            <StatusBadge status={referral.status} />
                            <span className="text-xs text-slate-500">
                              Created {formatReferralDate(referral.created_at)}
                            </span>
                          </div>

                          <p className="text-sm font-medium text-slate-900">
                            {referral.extracted?.situation?.reason_for_referral || "Reason for referral not documented"}
                          </p>

                          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-600">
                            <span>
                              Patient: <PatientSummary referral={referral} />
                            </span>
                            <span className="inline-flex items-center gap-1">
                              <Building2 className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                              {referral.extracted?.recommendation?.referred_to || "Destination not documented"}
                              {referral.clinic_id ? ` (${referral.clinic_id})` : ""}
                            </span>
                            <span className="inline-flex items-center gap-1">
                              <UserCheck className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                              {referral.assigned_to ? (
                                <span className="font-mono text-slate-800">{referral.assigned_to}</span>
                              ) : (
                                <span className="text-amber-700 font-medium">Unassigned</span>
                              )}
                            </span>
                            {referral.created_by && <span>Origin: {referral.created_by}</span>}
                          </div>
                        </div>

                        <div className="flex flex-col sm:flex-row lg:flex-col items-start sm:items-center lg:items-end gap-2 shrink-0">
                          <WorkflowActionControls referral={referral} user={user} compact />
                          <div className="flex items-center gap-2 flex-wrap">
                            {allowAssign && (
                              <button
                                type="button"
                                onClick={() => setAssignModalReferral(referral)}
                                className="cb-button cb-button--secondary !min-h-[2rem] !px-2.5 !py-1 !text-xs"
                                data-testid={`queue-assign-${referral.referral_id}`}
                              >
                                {referral.assigned_to ? "Reassign" : "Assign"}
                              </button>
                            )}
                            <Link
                              to={`/app/referrals/${encodeURIComponent(referral.referral_id)}`}
                              className="inline-flex items-center gap-1 text-xs font-semibold text-[#2F6B4F] hover:underline px-1.5 py-1"
                            >
                              Open workspace <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                            </Link>
                          </div>
                        </div>
                      </article>
                    );
                  })}
                </div>
              )}
            </section>
          ))}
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
