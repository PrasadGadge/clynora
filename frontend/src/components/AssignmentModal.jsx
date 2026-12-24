import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { AlertCircle, Building2, CheckCircle2, History, LoaderCircle, Search, UserCheck, X } from "lucide-react";
import {
  assignReferral,
  getErrorMessage,
  getReferralAssignments,
  listClinics,
  listDoctors,
} from "../lib/api";
import { formatReferralDateTime } from "../pages/referralOperations";

export default function AssignmentModal({ referral, open, onClose, onAssigned }) {
  const queryClient = useQueryClient();
  const [selectedClinicId, setSelectedClinicId] = useState(referral?.clinic_id || "");
  const [clinicianSearch, setClinicianSearch] = useState("");
  const [selectedClinicianId, setSelectedClinicianId] = useState(referral?.assigned_to || "");
  const [notes, setNotes] = useState("");
  const [confirmReassign, setConfirmReassign] = useState(false);

  useEffect(() => {
    if (!open || !referral) return;
    setSelectedClinicId(referral.clinic_id || "");
    setSelectedClinicianId(referral.assigned_to || "");
    setClinicianSearch("");
    setNotes("");
    setConfirmReassign(false);
  }, [open, referral]);

  const { data: clinics = [], isLoading: loadingClinics, error: clinicsError } = useQuery({
    queryKey: ["clinics"],
    queryFn: () => listClinics(),
    enabled: open,
  });

  const { data: doctors = [], isLoading: loadingDoctors, error: doctorsError } = useQuery({
    queryKey: ["doctors", selectedClinicId || "all"],
    queryFn: () => listDoctors(selectedClinicId || null),
    enabled: open,
  });

  const { data: assignmentHistory = [], isLoading: loadingHistory } = useQuery({
    queryKey: ["referral-assignments", referral?.referral_id],
    queryFn: () => getReferralAssignments(referral.referral_id),
    enabled: open && Boolean(referral?.referral_id),
  });

  const filteredDoctors = useMemo(() => {
    const q = clinicianSearch.trim().toLowerCase();
    if (!q) return doctors;
    return doctors.filter((doc) =>
      [doc.name, doc.specialization, doc.qualification, doc.id, doc.clinic_name]
        .some((val) => typeof val === "string" && val.toLowerCase().includes(q))
    );
  }, [doctors, clinicianSearch]);

  const assignMutation = useMutation({
    mutationFn: (payload) => assignReferral(referral.referral_id, payload),
    onSuccess: (updated) => {
      queryClient.setQueryData(["referral", referral.referral_id], updated);
      queryClient.invalidateQueries({ queryKey: ["referrals"] });
      queryClient.invalidateQueries({ queryKey: ["referral-history", referral.referral_id] });
      queryClient.invalidateQueries({ queryKey: ["referral-versions", referral.referral_id] });
      queryClient.invalidateQueries({ queryKey: ["referral-assignments", referral.referral_id] });
      toast.success(
        updated.assigned_to
          ? `Referral ${updated.referral_id} assigned to ${updated.assigned_to}.`
          : `Referral ${updated.referral_id} routing updated.`
      );
      if (onAssigned) onAssigned(updated);
      onClose();
    },
    onError: (err) => {
      toast.error(getErrorMessage(err, "Unable to update referral assignment."));
    },
  });

  if (!open || !referral) return null;

  const isReassignment = Boolean(referral.assigned_to) && selectedClinicianId !== referral.assigned_to;
  const selectedDoctor = doctors.find((d) => d.id === selectedClinicianId);

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!selectedClinicianId && !selectedClinicId) {
      toast.error("Select a facility or receiving clinician before saving.");
      return;
    }
    if (isReassignment && !confirmReassign) {
      setConfirmReassign(true);
      return;
    }
    assignMutation.mutate({
      target_clinic_id: selectedClinicId || selectedDoctor?.clinic_id || null,
      assigned_clinician_id: selectedClinicianId || null,
      notes: notes.trim() || null,
    });
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="assign-modal-title"
      data-testid="assignment-modal"
    >
      <div className="bg-white border border-slate-200 rounded-xl shadow-xl w-full max-w-2xl max-h-[90vh] overflow-y-auto">
        <div className="flex items-start justify-between gap-4 px-6 py-4 border-b border-slate-100">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wider text-[#2F6B4F]">
              Referral Coordination
            </p>
            <h2 id="assign-modal-title" className="text-lg font-bold text-slate-900 mt-0.5">
              {referral.assigned_to ? "Reassign referral" : "Assign referral"} ·{" "}
              <span className="font-mono">{referral.referral_id}</span>
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Current assignee:{" "}
              <strong className="text-slate-800">{referral.assigned_to || "Unassigned"}</strong>
              {referral.clinic_id ? ` · Facility ${referral.clinic_id}` : ""}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close assignment dialog"
            className="p-1.5 rounded-md text-slate-400 hover:text-slate-700 hover:bg-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-5">
          {(clinicsError || doctorsError) && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800 flex items-center gap-2" role="alert">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{getErrorMessage(clinicsError || doctorsError, "Unable to load facility or clinician directory.")}</span>
            </div>
          )}

          <div>
            <label htmlFor="assign-facility" className="block text-xs font-semibold text-slate-700 mb-1.5">
              <span className="inline-flex items-center gap-1.5">
                <Building2 className="h-3.5 w-3.5 text-[#2F6B4F]" /> Receiving facility
              </span>
            </label>
            <select
              id="assign-facility"
              value={selectedClinicId}
              onChange={(e) => {
                setSelectedClinicId(e.target.value);
                setSelectedClinicianId("");
                setConfirmReassign(false);
              }}
              disabled={loadingClinics}
              className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-[#2F6B4F]"
            >
              <option value="">All facilities (no facility filter)</option>
              {clinics.map((clinic) => (
                <option key={clinic.id} value={clinic.id}>
                  {clinic.name} — {clinic.locality} ({clinic.id})
                </option>
              ))}
            </select>
          </div>

          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label htmlFor="assign-clinician-search" className="text-xs font-semibold text-slate-700 inline-flex items-center gap-1.5">
                <UserCheck className="h-3.5 w-3.5 text-[#2F6B4F]" /> Receiving clinician
              </label>
              <span className="text-[11px] text-slate-500">
                {loadingDoctors ? "Loading clinicians…" : `${filteredDoctors.length} available`}
              </span>
            </div>

            <div className="relative mb-2">
              <Search className="h-3.5 w-3.5 text-slate-400 absolute left-3 top-2.5" aria-hidden="true" />
              <input
                id="assign-clinician-search"
                type="text"
                value={clinicianSearch}
                onChange={(e) => setClinicianSearch(e.target.value)}
                placeholder="Filter clinicians by name, specialty, or ID…"
                className="w-full rounded-lg border border-slate-200 pl-8 pr-3 py-1.5 text-xs text-slate-900 focus:outline-none focus:ring-2 focus:ring-[#2F6B4F]"
              />
            </div>

            <div className="border border-slate-200 rounded-lg max-h-48 overflow-y-auto divide-y divide-slate-100">
              {!loadingDoctors && filteredDoctors.length === 0 && (
                <div className="p-4 text-xs text-slate-500 text-center">
                  No clinicians match this facility or search query.
                </div>
              )}
              {filteredDoctors.map((doc) => {
                const isSelected = selectedClinicianId === doc.id;
                return (
                  <button
                    key={doc.id}
                    type="button"
                    onClick={() => {
                      setSelectedClinicianId(doc.id);
                      if (!selectedClinicId && doc.clinic_id) setSelectedClinicId(doc.clinic_id);
                      setConfirmReassign(false);
                    }}
                    className={`w-full text-left px-3.5 py-2.5 flex items-center justify-between gap-3 transition-colors ${
                      isSelected ? "bg-emerald-50/80" : "hover:bg-slate-50"
                    }`}
                  >
                    <div>
                      <div className="text-xs font-semibold text-slate-900">{doc.name}</div>
                      <div className="text-[11px] text-slate-600">
                        {doc.specialization} · {doc.clinic_name || doc.clinic_id}
                      </div>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className="font-mono text-[11px] text-slate-500">{doc.id}</span>
                      {isSelected && <CheckCircle2 className="h-4 w-4 text-[#2F6B4F]" aria-hidden="true" />}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          <div>
            <label htmlFor="assign-notes" className="block text-xs font-semibold text-slate-700 mb-1.5">
              Coordination notes (optional)
            </label>
            <textarea
              id="assign-notes"
              rows={2}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Optional routing context recorded in assignment history…"
              className="w-full rounded-lg border border-slate-200 px-3 py-2 text-xs text-slate-900 focus:outline-none focus:ring-2 focus:ring-[#2F6B4F]"
            />
          </div>

          {confirmReassign && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900" role="alert">
              <strong>Confirm reassignment:</strong> This referral is currently assigned to{" "}
              <span className="font-mono">{referral.assigned_to}</span>. Saving will supersede the active
              assignment and record <span className="font-mono">{selectedClinicianId || "Unassigned"}</span> in
              the audit trail. Click <strong>Confirm assignment</strong> to proceed.
            </div>
          )}

          {assignMutation.isError && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800" role="alert">
              {getErrorMessage(assignMutation.error, "Assignment failed.")}
            </div>
          )}

          <div className="border-t border-slate-100 pt-4">
            <h3 className="text-xs font-semibold text-slate-700 flex items-center gap-1.5 mb-2">
              <History className="h-3.5 w-3.5 text-slate-400" /> Persisted assignment history
            </h3>
            {loadingHistory ? (
              <p className="text-xs text-slate-500">Loading assignment history…</p>
            ) : assignmentHistory.length === 0 ? (
              <p className="text-xs text-slate-500">No persisted assignment records yet.</p>
            ) : (
              <ul className="space-y-1.5 max-h-32 overflow-y-auto">
                {[...assignmentHistory].reverse().map((item) => (
                  <li key={item.id} className="text-[11px] text-slate-600 bg-slate-50 border border-slate-200/70 rounded-md px-2.5 py-1.5 flex items-center justify-between gap-2">
                    <span>
                      <strong className="font-mono text-slate-800">{item.assigned_clinician_id || "Unassigned"}</strong>
                      {item.target_clinic_id ? ` · ${item.target_clinic_id}` : ""}
                      {item.assigned_by_user_id ? ` · by ${item.assigned_by_user_id}` : ""}
                      {item.notes ? ` — ${item.notes}` : ""}
                    </span>
                    <span className="shrink-0 text-[10px] uppercase tracking-wide font-semibold text-slate-500">
                      {item.assignment_status} · {formatReferralDateTime(item.created_at)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100">
            <button
              type="button"
              onClick={onClose}
              className="cb-button cb-button--secondary"
              disabled={assignMutation.isPending}
            >
              Cancel
            </button>
            <button
              type="submit"
              className="cb-button cb-button--primary"
              disabled={assignMutation.isPending}
              data-testid="confirm-assignment-btn"
            >
              {assignMutation.isPending && <LoaderCircle className="h-3.5 w-3.5 animate-spin" />}
              {confirmReassign ? "Confirm assignment" : referral.assigned_to ? "Update assignment" : "Assign referral"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
