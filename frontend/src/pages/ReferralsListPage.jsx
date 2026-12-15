import { useState, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { listReferrals, STATUS_VALUES, STATUS_LABEL, getErrorMessage } from "../lib/api";
import { TEST_IDS } from "../constants/testIds/clinbridge";
import { StatusBadge, QualityBandBadge } from "../components/StatusBadges";
import {
  FilePlus2,
  AlertTriangle,
  Info,
  Search,
  X,
  RotateCcw,
  RefreshCw,
  Loader2,
  FileText,
} from "lucide-react";

export default function ReferralsListPage() {
  const navigate = useNavigate();
  const [searchInput, setSearchInput] = useState("");
  const [debouncedQ, setDebouncedQ] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");

  // Debounce search input to avoid requests on every keystroke
  useEffect(() => {
    const handler = setTimeout(() => {
      setDebouncedQ(searchInput.trim());
    }, 250);
    return () => clearTimeout(handler);
  }, [searchInput]);

  const isFiltered = Boolean(debouncedQ || statusFilter !== "all");

  const {
    data: referrals = [],
    isLoading,
    isFetching,
    error,
    refetch,
  } = useQuery({
    queryKey: ["referrals", { q: debouncedQ, status: statusFilter }],
    queryFn: () => listReferrals({ q: debouncedQ, status: statusFilter }),
    refetchOnMount: "always",
  });

  const handleClearFilters = () => {
    setSearchInput("");
    setDebouncedQ("");
    setStatusFilter("all");
  };

  return (
    <div data-testid={TEST_IDS.referralsListRoot} className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-slate-900">Referrals</h1>
          <p className="text-sm text-slate-500 mt-1">
            Search, filter, and track clinical referrals processed by ClinBridge.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => refetch()}
            disabled={isFetching}
            aria-label="Refresh referrals list"
            data-testid="refresh-referrals-btn"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 px-3 py-2 text-sm font-medium shadow-sm transition disabled:opacity-50"
            title="Refresh list"
          >
            <RefreshCw className={`h-4 w-4 text-slate-500 ${isFetching ? "animate-spin" : ""}`} />
            <span className="hidden sm:inline">Refresh</span>
          </button>
          <Link
            to="/app/new"
            className="inline-flex items-center gap-1.5 rounded-full bg-[#2F6B4F] hover:bg-[#1E4634] text-white px-4 py-2 text-sm font-medium shadow-sm transition"
          >
            <FilePlus2 className="h-4 w-4" /> New referral
          </Link>
        </div>
      </div>

      {/* Search & Filter Toolbar */}
      <div className="bg-white border border-slate-200/80 rounded-xl p-4 shadow-sm space-y-3">
        <div className="flex flex-col md:flex-row items-stretch md:items-center gap-3">
          {/* Search Box */}
          <div className="relative flex-1">
            <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-slate-400">
              <Search className="h-4 w-4" />
            </div>
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search by Referral ID (CLB-...), reason, destination, clinician, patient ID..."
              aria-label="Search referrals"
              data-testid="search-referrals-input"
              className="w-full pl-9 pr-8 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#2F6B4F]/20 focus:border-[#2F6B4F]"
            />
            {searchInput && (
              <button
                type="button"
                onClick={() => setSearchInput("")}
                aria-label="Clear search input"
                className="absolute inset-y-0 right-0 pr-2.5 flex items-center text-slate-400 hover:text-slate-600"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>

          {/* Status Filter */}
          <div className="flex items-center gap-2">
            <label htmlFor="status-filter" className="text-xs font-medium text-slate-500 uppercase tracking-wider whitespace-nowrap">
              Status:
            </label>
            <select
              id="status-filter"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="Filter by workflow status"
              data-testid="status-filter-select"
              className="py-2 px-3 text-sm border border-slate-200 rounded-lg bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-[#2F6B4F]/20 focus:border-[#2F6B4F]"
            >
              <option value="all">All Statuses</option>
              {STATUS_VALUES.map((st) => (
                <option key={st} value={st}>
                  {STATUS_LABEL[st] || st}
                </option>
              ))}
            </select>
          </div>

          {/* Clear Filters Button */}
          {isFiltered && (
            <button
              type="button"
              onClick={handleClearFilters}
              aria-label="Clear filters"
              data-testid="clear-filters-btn"
              className="inline-flex items-center gap-1 text-xs font-medium text-slate-600 hover:text-slate-900 bg-slate-100 hover:bg-slate-200 px-3 py-2 rounded-lg transition"
            >
              <RotateCcw className="h-3.5 w-3.5" /> Clear filters
            </button>
          )}
        </div>

        {/* Results Count Feedback */}
        <div className="flex items-center justify-between text-xs text-slate-500 pt-1 border-t border-slate-100">
          <span>
            {isLoading
              ? "Loading referrals..."
              : isFiltered
              ? `Found ${referrals.length} matching referral${referrals.length === 1 ? "" : "s"}`
              : `Total referrals: ${referrals.length}`}
          </span>
          {isFetching && !isLoading && (
            <span className="inline-flex items-center gap-1 text-slate-400">
              <Loader2 className="h-3 w-3 animate-spin" /> Updating...
            </span>
          )}
        </div>
      </div>

      {/* Referrals Table & States */}
      <div className="bg-white border border-slate-200/80 rounded-xl shadow-sm overflow-hidden">
        {isLoading && (
          <div className="p-12 text-center text-sm text-slate-500 space-y-2">
            <Loader2 className="h-6 w-6 animate-spin mx-auto text-[#2F6B4F]" />
            <div>Loading referrals…</div>
          </div>
        )}

        {error && (
          <div data-testid={TEST_IDS.errorState} className="p-8 text-center space-y-3 bg-rose-50/50">
            <div className="inline-flex items-center justify-center p-2 rounded-full bg-rose-100 text-rose-700">
              <AlertTriangle className="h-5 w-5" />
            </div>
            <div className="text-sm font-semibold text-rose-900">Unable to load referrals</div>
            <p className="text-xs text-rose-700 max-w-md mx-auto">
              {getErrorMessage(error, "Check server connection and authorization.")}
            </p>
            <div>
              <button
                type="button"
                onClick={() => refetch()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-700 hover:bg-rose-800 text-white text-xs font-medium transition"
              >
                <RefreshCw className="h-3.5 w-3.5" /> Try Again
              </button>
            </div>
          </div>
        )}

        {!isLoading && !error && referrals.length === 0 && !isFiltered && (
          <div data-testid={TEST_IDS.emptyState} className="p-12 text-center space-y-2">
            <FileText className="h-8 w-8 text-slate-300 mx-auto" />
            <div className="text-slate-700 font-medium text-sm">No referrals yet.</div>
            <p className="text-xs text-slate-500">Create your first clinical referral to get started.</p>
            <div className="pt-2">
              <Link
                to="/app/new"
                className="inline-flex items-center gap-1.5 text-sm font-medium text-[#1E4634] hover:text-[#2F6B4F]"
              >
                Create the first referral →
              </Link>
            </div>
          </div>
        )}

        {!isLoading && !error && referrals.length === 0 && isFiltered && (
          <div data-testid="empty-search-state" className="p-12 text-center space-y-3">
            <Search className="h-8 w-8 text-slate-300 mx-auto" />
            <div className="text-slate-800 font-medium text-sm">No matching referrals found</div>
            <p className="text-xs text-slate-500 max-w-md mx-auto">
              No referrals matched your search term &ldquo;{searchInput}&rdquo;
              {statusFilter !== "all" ? ` with status &ldquo;${STATUS_LABEL[statusFilter] || statusFilter}&rdquo;` : ""}.
            </p>
            <div className="pt-1">
              <button
                type="button"
                onClick={handleClearFilters}
                className="inline-flex items-center gap-1 text-xs font-medium text-[#1E4634] hover:text-[#2F6B4F] bg-emerald-50 px-3 py-1.5 rounded-lg border border-emerald-200"
              >
                <RotateCcw className="h-3.5 w-3.5" /> Reset search &amp; filters
              </button>
            </div>
          </div>
        )}

        {!isLoading && !error && referrals.length > 0 && (
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="bg-slate-50/60 text-slate-500 text-xs uppercase tracking-wider">
                <tr>
                  <th className="text-left px-6 py-3 font-medium">Referral ID</th>
                  <th className="text-left px-6 py-3 font-medium">Reason</th>
                  <th className="text-left px-6 py-3 font-medium">Destination</th>
                  <th className="text-left px-6 py-3 font-medium">Status</th>
                  <th className="text-left px-6 py-3 font-medium">Quality</th>
                  <th className="text-left px-6 py-3 font-medium">Score</th>
                  <th className="text-left px-6 py-3 font-medium">Signals</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {[...referrals].reverse().map((r) => {
                  const missing = r.validation?.missing_fields?.length || 0;
                  const conflicts = r.validation?.potential_conflicts?.length || 0;
                  return (
                    <tr
                      key={r.referral_id}
                      data-testid={TEST_IDS.referralListRow}
                      onClick={() => navigate(`/app/referrals/${r.referral_id}`)}
                      className="hover:bg-slate-50/80 cursor-pointer transition-colors"
                    >
                      <td className="px-6 py-3 font-mono font-medium">
                        <Link
                          to={`/app/referrals/${r.referral_id}`}
                          onClick={(e) => e.stopPropagation()}
                          className="text-slate-900 hover:text-[#2F6B4F] focus:outline-none focus:underline"
                        >
                          {r.referral_id}
                        </Link>
                        {r.assigned_to && (
                          <div className="text-[11px] text-slate-400 font-sans font-normal">
                            Assigned: {r.assigned_to}
                          </div>
                        )}
                      </td>
                      <td className="px-6 py-3 text-slate-700 max-w-xs truncate">
                        {r.extracted?.situation?.reason_for_referral || (
                          <span className="text-slate-400">Not documented</span>
                        )}
                      </td>
                      <td className="px-6 py-3 text-slate-700">
                        {r.extracted?.recommendation?.referred_to || (
                          <span className="text-slate-400">Not documented</span>
                        )}
                      </td>
                      <td className="px-6 py-3">
                        <StatusBadge status={r.status} />
                      </td>
                      <td className="px-6 py-3">
                        <QualityBandBadge band={r.validation?.band} />
                      </td>
                      <td className="px-6 py-3 font-mono">
                        {r.validation?.quality_score ?? "—"}/100
                      </td>
                      <td className="px-6 py-3 text-xs">
                        <div className="flex flex-wrap gap-1.5">
                          {missing > 0 && (
                            <span className="inline-flex items-center gap-1 rounded bg-amber-50 text-amber-800 border border-amber-200 px-1.5 py-0.5">
                              <Info className="h-3 w-3" /> {missing}
                            </span>
                          )}
                          {conflicts > 0 && (
                            <span className="inline-flex items-center gap-1 rounded bg-rose-50 text-rose-800 border border-rose-200 px-1.5 py-0.5">
                              <AlertTriangle className="h-3 w-3" /> {conflicts}
                            </span>
                          )}
                          {missing === 0 && conflicts === 0 && (
                            <span className="text-slate-400">Clean</span>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
