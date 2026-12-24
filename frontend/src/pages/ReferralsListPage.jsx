import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowRight, CalendarDays, FilePlus2, FilterX, RefreshCw, Search, X } from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import { getErrorMessage, listReferrals, STATUS_LABEL, STATUS_VALUES } from "../lib/api";
import { TEST_IDS } from "../constants/testIds/clinbridge";
import { StatusBadge } from "../components/StatusBadges";
import { canCreateReferrals, filterReferrals, formatReferralDate } from "./referralOperations";

const EMPTY_REFERRALS = [];

function PatientContext({ referral }) {
  if (referral.patient_id) return <span className="ops-mono">{referral.patient_id}</span>;
  const demographics = referral.extracted?.patient;
  const parts = [demographics?.patient_age ? `${demographics.patient_age} years` : null, demographics?.patient_sex].filter(Boolean);
  return parts.length ? <span>{parts.join(" · ")}</span> : <span className="ops-muted">Not documented</span>;
}

function ReferralCard({ referral }) {
  const destination = referral.extracted?.recommendation?.referred_to;
  const reason = referral.extracted?.situation?.reason_for_referral;
  return <article className="ops-referral-card">
    <div className="ops-referral-card__top"><Link to={`/app/referrals/${encodeURIComponent(referral.referral_id)}`} className="ops-mono">{referral.referral_id}</Link><StatusBadge status={referral.status} /></div>
    <dl className="ops-referral-card__details">
      <div><dt>Patient context</dt><dd><PatientContext referral={referral} /></dd></div>
      <div><dt>Destination</dt><dd>{destination || <span className="ops-muted">Not documented</span>}</dd></div>
      <div><dt>Referral reason</dt><dd>{reason || <span className="ops-muted">Not documented</span>}</dd></div>
      <div><dt>Created</dt><dd>{formatReferralDate(referral.created_at)}</dd></div>
      <div><dt>Routing</dt><dd>{referral.assigned_to || referral.created_by || <span className="ops-muted">Not assigned</span>}</dd></div>
    </dl>
    <Link className="ops-referral-card__open" to={`/app/referrals/${encodeURIComponent(referral.referral_id)}`}>Open referral <ArrowRight aria-hidden="true" /></Link>
  </article>;
}

export default function ReferralsListPage() {
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState(() => STATUS_VALUES.includes(searchParams.get("status")) ? searchParams.get("status") : "all");
  const [destination, setDestination] = useState("");
  const [assignedTo, setAssignedTo] = useState("");
  const [createdFrom, setCreatedFrom] = useState("");
  const [createdTo, setCreatedTo] = useState("");
  const { data, isLoading, isFetching, error, refetch } = useQuery({ queryKey: ["referrals"], queryFn: listReferrals, refetchOnMount: "always" });
  const queryStatus = searchParams.get("status");
  useEffect(() => setStatus(STATUS_VALUES.includes(queryStatus) ? queryStatus : "all"), [queryStatus]);
  const referrals = data || EMPTY_REFERRALS;
  const filtered = useMemo(() => filterReferrals(referrals, { query, status, destination, assignedTo, createdFrom, createdTo }), [referrals, query, status, destination, assignedTo, createdFrom, createdTo]);
  const canCreate = canCreateReferrals(user.role);
  const assignees = [...new Set(referrals.map((referral) => referral.assigned_to).filter(Boolean))].sort((a, b) => a.localeCompare(b));
  const activeFilters = [
    ...(query.trim() ? [{ label: `Search: ${query.trim()}`, clear: () => setQuery("") }] : []),
    ...(status !== "all" ? [{ label: `Status: ${STATUS_LABEL[status]}`, clear: () => {
      setStatus("all");
      const next = new URLSearchParams(searchParams);
      next.delete("status");
      setSearchParams(next, { replace: true });
    } }] : []),
    ...(destination ? [{ label: `Destination: ${destination}`, clear: () => setDestination("") }] : []),
    ...(assignedTo ? [{ label: `Assigned to: ${assignedTo}`, clear: () => setAssignedTo("") }] : []),
    ...(createdFrom ? [{ label: `Created from: ${createdFrom}`, clear: () => setCreatedFrom("") }] : []),
    ...(createdTo ? [{ label: `Created through: ${createdTo}`, clear: () => setCreatedTo("") }] : []),
  ];

  const clearFilters = () => {
    setQuery(""); setStatus("all"); setDestination(""); setAssignedTo(""); setCreatedFrom(""); setCreatedTo(""); setSearchParams({}, { replace: true });
  };
  const changeStatus = (value) => {
    setStatus(value);
    const next = new URLSearchParams(searchParams);
    if (value === "all") next.delete("status"); else next.set("status", value);
    setSearchParams(next, { replace: true });
  };

  return <div className="ops-register" data-testid={TEST_IDS.referralsListRoot}>
    <header className="ops-page-heading">
      <div><p className="ops-eyebrow">WORKSPACE / REFERRALS</p><h1>Referral register</h1><p className="ops-page-heading__description">Search and review referrals available to your account.</p></div>
      <div className="ops-page-heading__actions"><span className="ops-record-count">{isLoading ? "Loading records…" : `${filtered.length} of ${referrals.length} visible`}</span>{canCreate && <Link className="cb-button cb-button--primary" to="/app/new"><FilePlus2 aria-hidden="true" /> New referral</Link>}</div>
    </header>

    <section className="ops-filter-panel" aria-label="Referral search and filters">
      <div className="ops-filter-panel__search"><Search aria-hidden="true" /><label className="sr-only" htmlFor="referral-search">Search visible referrals</label><input id="referral-search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search ID, patient ID, reason, destination, creator or assignee" />{query && <button type="button" onClick={() => setQuery("")} aria-label="Clear search"><X aria-hidden="true" /></button>}</div>
      <div className="ops-filter-panel__controls">
        <label>Status<select value={status} onChange={(event) => changeStatus(event.target.value)}><option value="all">All statuses</option>{STATUS_VALUES.map((value) => <option value={value} key={value}>{STATUS_LABEL[value]}</option>)}</select></label>
        <label>Destination<input value={destination} onChange={(event) => setDestination(event.target.value)} placeholder="Any destination" /></label>
        <label>Assigned clinician<select value={assignedTo} onChange={(event) => setAssignedTo(event.target.value)}><option value="">All assignments</option>{assignees.map((assignee) => <option key={assignee} value={assignee}>{assignee}</option>)}</select></label>
        <label><span><CalendarDays aria-hidden="true" /> Created from</span><input type="date" value={createdFrom} max={createdTo || undefined} onChange={(event) => setCreatedFrom(event.target.value)} /></label>
        <label><span><CalendarDays aria-hidden="true" /> Created through</span><input type="date" value={createdTo} min={createdFrom || undefined} onChange={(event) => setCreatedTo(event.target.value)} /></label>
      </div>
      <div className="ops-filter-panel__footer"><span>{isLoading ? "Waiting for authorized referral data…" : `${filtered.length} matching referral${filtered.length === 1 ? "" : "s"}`}{isFetching && !isLoading ? " · Updating" : ""}</span>{activeFilters.length > 0 && <button className="ops-clear-filters" type="button" onClick={clearFilters}><FilterX aria-hidden="true" /> Clear all</button>}</div>
      {activeFilters.length > 0 && <ul className="ops-filter-chips" aria-label="Active filters">{activeFilters.map((filter) => <li key={filter.label}><span>{filter.label}</span><button type="button" onClick={filter.clear} aria-label={`Remove ${filter.label} filter`}><X aria-hidden="true" /></button></li>)}</ul>}
    </section>

    {isLoading && !data && <div className="ops-register-loading" aria-busy="true" role="status"><span>Loading referrals available to your account…</span><div className="ops-register-loading__row" /><div className="ops-register-loading__row" /></div>}
    {error && !data && <section className="ops-error" role="alert" data-testid={TEST_IDS.errorState}><span><strong>Unable to load referrals</strong><p>{error?.response?.status === 401 || error?.response?.status === 403 ? "Your account is not authorized to view these referrals." : getErrorMessage(error, "Check the server connection and try again.")}</p><button type="button" onClick={() => refetch()}><RefreshCw aria-hidden="true" /> Try again</button></span></section>}
    {error && data && <p className="ops-stale-note" role="status">Refresh failed. Showing the previously loaded referral list. <button type="button" onClick={() => refetch()}>Retry</button></p>}
    {!isLoading && !error && filtered.length === 0 && <section className="ops-register-empty" data-testid={TEST_IDS.emptyState}><Search aria-hidden="true" /><h2>{referrals.length ? "No matching referrals" : "No referrals available"}</h2><p>{referrals.length ? "Adjust or clear the selected filters to see more records." : "Referrals will appear here when they are available within your account scope."}</p>{activeFilters.length > 0 && <button type="button" onClick={clearFilters}>Clear filters</button>}{!referrals.length && canCreate && <Link to="/app/new">Create a referral <ArrowRight aria-hidden="true" /></Link>}</section>}

    {!isLoading && !error && filtered.length > 0 && <>
      <div className="ops-register-table-wrap"><table className="ops-register-table"><caption className="sr-only">Referrals visible to the authenticated account</caption><thead><tr><th scope="col">Referral</th><th scope="col">Patient context</th><th scope="col">Reason</th><th scope="col">Destination</th><th scope="col">Routing</th><th scope="col">Status</th><th scope="col">Created</th><th scope="col"><span className="sr-only">Open record</span></th></tr></thead><tbody>{filtered.map((referral) => <tr key={referral.referral_id} data-testid={TEST_IDS.referralListRow}>
        <td><Link className="ops-mono ops-referral-id" to={`/app/referrals/${encodeURIComponent(referral.referral_id)}`}>{referral.referral_id}</Link></td>
        <td><PatientContext referral={referral} /></td>
        <td className="ops-cell-reason">{referral.extracted?.situation?.reason_for_referral || <span className="ops-muted">Not documented</span>}</td>
        <td>{referral.extracted?.recommendation?.referred_to || <span className="ops-muted">Not documented</span>}</td>
        <td><span>{referral.assigned_to || "Unassigned"}</span><small>{referral.created_by ? `Created by ${referral.created_by}` : "Creator not recorded"}</small></td>
        <td><StatusBadge status={referral.status} /></td>
        <td className="ops-date-cell">{formatReferralDate(referral.created_at)}</td>
        <td><Link className="ops-open-link" to={`/app/referrals/${encodeURIComponent(referral.referral_id)}`}>Open <ArrowRight aria-hidden="true" /></Link></td>
      </tr>)}</tbody></table></div>
      <div className="ops-register-cards">{filtered.map((referral) => <ReferralCard key={referral.referral_id} referral={referral} />)}</div>
      <p className="ops-register-note">Showing all records returned by the authorized referral endpoint. This list is currently unpaginated; patient names, facility names, and general updated timestamps are not exposed by this response.</p>
    </>}
  </div>;
}
