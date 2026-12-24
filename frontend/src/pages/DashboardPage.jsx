import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { AlertCircle, ArrowRight, CheckCircle2, Clock3, FilePlus2, Files, RefreshCw, Send, XCircle } from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import { listReferrals, STATUS_LABEL } from "../lib/api";
import { TEST_IDS } from "../constants/testIds/clinbridge";
import { StatusBadge } from "../components/StatusBadges";
import { canCreateReferrals, formatReferralDate, getAttentionItems, getStatusCounts } from "./referralOperations";

function DashboardSkeleton() {
  return (
    <div className="ops-dashboard" aria-label="Loading dashboard" aria-busy="true" data-testid="dashboard-loading">
      <div className="ops-skeleton ops-skeleton--heading" />
      <div className="ops-kpi-grid">{Array.from({ length: 5 }, (_, index) => <div className="ops-skeleton ops-skeleton--kpi" key={index} />)}</div>
      <div className="ops-skeleton ops-skeleton--panel" />
      <span className="sr-only">Loading referrals available to your account…</span>
    </div>
  );
}

function KpiCard({ label, count, Icon, status }) {
  return (
    <Link className="ops-kpi" to={status ? `/app/referrals?status=${status}` : "/app/referrals"}>
      <span className="ops-kpi__icon"><Icon aria-hidden="true" /></span>
      <span className="ops-kpi__value">{count}</span>
      <span className="ops-kpi__label">{label}</span>
    </Link>
  );
}

function StatusDistribution({ referrals }) {
  const { counts, unrecognized, total } = getStatusCounts(referrals);
  return (
    <section className="ops-panel" aria-labelledby="status-distribution-title">
      <div className="ops-panel__header">
        <div><p className="ops-eyebrow">WORKFLOW SNAPSHOT</p><h2 id="status-distribution-title">Referral status</h2></div>
        <span className="ops-panel__meta">{total} visible</span>
      </div>
      {total === 0 ? <p className="ops-empty-inline">Status counts will appear when referrals are available.</p> : (
        <>
          <div className="ops-status-bar" role="img" aria-label={Object.entries(counts).map(([status, count]) => `${STATUS_LABEL[status]}: ${count}`).join(", ") + (unrecognized ? `, Unrecognized: ${unrecognized}` : "")}>
            {Object.entries(counts).filter(([, count]) => count > 0).map(([status, count]) => (
              <span key={status} className={`ops-status-bar__segment ops-status-bar__segment--${status}`} style={{ flexGrow: count }} />
            ))}
            {unrecognized > 0 && <span className="ops-status-bar__segment ops-status-bar__segment--other" style={{ flexGrow: unrecognized }} />}
          </div>
          <ul className="ops-status-legend">
            {Object.entries(counts).map(([status, count]) => (
              <li key={status}><span className={`ops-status-legend__dot ops-status-legend__dot--${status}`} /><span>{STATUS_LABEL[status]}</span><strong>{count}</strong></li>
            ))}
            {unrecognized > 0 && <li><span className="ops-status-legend__dot ops-status-legend__dot--other" /><span>Unrecognized status</span><strong>{unrecognized}</strong></li>}
          </ul>
        </>
      )}
    </section>
  );
}

function AttentionPanel({ referrals, role }) {
  const items = getAttentionItems(referrals, role);
  return (
    <section className="ops-panel" aria-labelledby="attention-title">
      <div className="ops-panel__header"><div><p className="ops-eyebrow">ROLE-RELEVANT STATES</p><h2 id="attention-title">Workflow attention</h2></div></div>
      <p className="ops-panel__description">Counts reflect visible referral states. Open a filtered register to review available records.</p>
      {items.length === 0 ? <div className="ops-empty-inline">No referrals are currently in a workflow state relevant to your role.</div> : (
        <ul className="ops-attention-list">
          {items.map((item) => (
            <li key={item.label}>
              <span className="ops-attention-list__icon"><Clock3 aria-hidden="true" /></span>
              <span className="ops-attention-list__copy"><strong>{item.label}</strong><small>{item.detail}</small></span>
              <strong className="ops-attention-list__count">{item.count}</strong>
              <Link className="ops-attention-list__link" to={`/app/referrals?status=${item.filterStatus}`}>Review<span className="sr-only"> {item.label.toLowerCase()}</span><ArrowRight aria-hidden="true" /></Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function RecentReferrals({ referrals }) {
  const recent = [...referrals].sort((a, b) => (b.created_at || "").localeCompare(a.created_at || "")).slice(0, 6);
  return (
    <section className="ops-panel ops-recent" aria-labelledby="recent-referrals-title">
      <div className="ops-panel__header"><div><p className="ops-eyebrow">LATEST INTAKE</p><h2 id="recent-referrals-title">Recently created</h2></div><Link className="ops-text-link" to="/app/referrals">View register <ArrowRight aria-hidden="true" /></Link></div>
      {!recent.length ? <div className="ops-empty-inline">No referrals are available yet.</div> : (
        <div className="ops-recent-list">
          {recent.map((referral) => {
            return <Link className="ops-recent-row" key={referral.referral_id} to={`/app/referrals/${encodeURIComponent(referral.referral_id)}`}>
              <span className="ops-recent-row__id">{referral.referral_id}</span>
              <span className="ops-recent-row__destination">{referral.extracted?.recommendation?.referred_to || "Destination not documented"}</span>
              <StatusBadge status={referral.status} />
              <span className="ops-recent-row__date"><small>Created</small>{formatReferralDate(referral.created_at)}</span>
            </Link>;
          })}
        </div>
      )}
    </section>
  );
}

export default function DashboardPage() {
  const { user } = useAuth();
  const { data, isLoading, isFetching, error, refetch } = useQuery({
    queryKey: ["referrals"],
    queryFn: listReferrals,
    refetchOnMount: "always",
  });

  if (isLoading && !data) return <DashboardSkeleton />;
  if (error && !data) {
    const unauthorized = error?.response?.status === 401 || error?.response?.status === 403;
    return <main className="ops-dashboard" data-testid={TEST_IDS.dashboardRoot}>
      <div className="ops-page-heading"><p className="ops-eyebrow">OVERVIEW</p><h1>Operational overview</h1></div>
      <section className="ops-error" role="alert" data-testid={TEST_IDS.errorState}><AlertCircle aria-hidden="true" /><div><strong>{unauthorized ? "Referral access is unavailable" : "Dashboard data could not be loaded"}</strong><p>{unauthorized ? "Your account is not authorized to view this referral data. Contact your administrator if you believe this is incorrect." : "ClinBridge could not retrieve referrals available to your account."}</p>{!unauthorized && <button type="button" onClick={() => refetch()}><RefreshCw aria-hidden="true" /> Try again</button>}</div></section>
    </main>;
  }

  const referrals = data || [];
  const { counts } = getStatusCounts(referrals);
  const canCreate = canCreateReferrals(user.role);

  return (
    <div className="ops-dashboard" data-testid={TEST_IDS.dashboardRoot}>
      <header className="ops-page-heading ops-page-heading--dashboard">
        <div><p className="ops-eyebrow">CLINBRIDGE WORKSPACE</p><h1>Good day, {user.fullName || user.username}</h1><p className="ops-page-heading__description">Review the referrals and handovers available to your account.</p><p className="ops-scope-note">Based on referrals available to your account · {referrals.length} total</p></div>
        <div className="ops-page-heading__actions">{isFetching && <span className="ops-updating" role="status">Updating…</span>}{canCreate && <Link className="cb-button cb-button--primary" to="/app/new"><FilePlus2 aria-hidden="true" /> New referral</Link>}</div>
      </header>

      <section className="ops-kpi-grid" aria-label="Referral summary">
        <KpiCard label="Visible referrals" count={referrals.length} Icon={Files} />
        <KpiCard label="Created" count={counts.created} Icon={Clock3} status="created" />
        <KpiCard label="Awaiting acknowledgement" count={counts.sent} Icon={Send} status="sent" />
        <KpiCard label="Completed" count={counts.closed} Icon={CheckCircle2} status="closed" />
        <KpiCard label="Rejected" count={counts.rejected} Icon={XCircle} status="rejected" />
      </section>

      {error && data && <div className="ops-stale-note" role="status">Showing previously loaded referral data. Refresh failed; displayed counts may be out of date. <button type="button" onClick={() => refetch()}>Retry</button></div>}
      <div className="ops-dashboard-grid">
        <StatusDistribution referrals={referrals} />
        <AttentionPanel referrals={referrals} role={user.role} />
      </div>
      <RecentReferrals referrals={referrals} />
      {canCreate && !referrals.length && <div className="ops-create-note"><FilePlus2 aria-hidden="true" /><span>Start a handover by recording a new referral.</span><Link to="/app/new">Create referral <ArrowRight aria-hidden="true" /></Link></div>}
      <p className="ops-workflow-note">“Sent” records an internal workflow state. External hospital delivery is not connected.</p>
    </div>
  );
}
