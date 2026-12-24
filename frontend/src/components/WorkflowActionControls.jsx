import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { LoaderCircle } from "lucide-react";
import {
  approveReferral,
  getErrorMessage,
  rejectReferral,
  updateReferralStatus,
} from "../lib/api";
import { getAvailableWorkflowActions } from "../pages/referralOperations";

export default function WorkflowActionControls({
  referral,
  user,
  compact = false,
  onActionSuccess,
}) {
  const queryClient = useQueryClient();
  const [rejectOpen, setRejectOpen] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [confirmAction, setConfirmAction] = useState(null);

  const actions = getAvailableWorkflowActions(referral, user);

  const mutation = useMutation({
    mutationFn: async ({ action, reason }) => {
      if (action.id === "approve") {
        return approveReferral(referral.referral_id, null);
      }
      if (action.id === "reject") {
        return rejectReferral(referral.referral_id, reason);
      }
      return updateReferralStatus(referral.referral_id, action.targetStatus);
    },
    onSuccess: (updated, variables) => {
      queryClient.setQueryData(["referral", referral.referral_id], updated);
      queryClient.invalidateQueries({ queryKey: ["referrals"] });
      queryClient.invalidateQueries({ queryKey: ["referral-history", referral.referral_id] });
      queryClient.invalidateQueries({ queryKey: ["referral-versions", referral.referral_id] });
      toast.success(`${updated.referral_id}: ${variables.action.label} completed.`);
      setRejectOpen(false);
      setRejectReason("");
      setConfirmAction(null);
      if (onActionSuccess) onActionSuccess(updated);
    },
    onError: (err) => {
      toast.error(getErrorMessage(err, "Unable to complete workflow action."));
    },
  });

  if (!referral || actions.length === 0) return null;

  const handleActionClick = (action) => {
    if (action.requiresReason) {
      setConfirmAction(null);
      setRejectOpen((open) => !open);
      return;
    }
    if (action.requiresConfirm) {
      setRejectOpen(false);
      setConfirmAction(action);
      return;
    }
    mutation.mutate({ action });
  };

  const handleRejectSubmit = (e) => {
    e.preventDefault();
    const trimmed = rejectReason.trim();
    if (!trimmed) {
      toast.error("Please provide a reason for rejecting this referral.");
      return;
    }
    const rejectAction = actions.find((a) => a.id === "reject");
    if (rejectAction) {
      mutation.mutate({ action: rejectAction, reason: trimmed });
    }
  };

  const buttonClass = (variant) => {
    if (variant === "primary") return "cb-button cb-button--primary";
    if (variant === "danger") {
      return "cb-button border border-rose-200 bg-white text-rose-700 hover:bg-rose-50";
    }
    return "cb-button cb-button--secondary";
  };

  return (
    <div className="space-y-2.5" data-testid={`workflow-actions-${referral.referral_id}`}>
      <div className={`flex flex-wrap items-center gap-2 ${compact ? "text-xs" : ""}`}>
        {actions.map((action) => (
          <button
            key={action.id}
            type="button"
            disabled={mutation.isPending}
            onClick={() => handleActionClick(action)}
            className={`${buttonClass(action.variant)} ${compact ? "!min-h-[2rem] !px-2.5 !py-1 !text-xs" : ""}`}
            data-testid={`action-${action.id}-${referral.referral_id}`}
          >
            {mutation.isPending && mutation.variables?.action?.id === action.id && (
              <LoaderCircle className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            )}
            {action.label}
          </button>
        ))}
      </div>

      {confirmAction && (
        <div
          className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-950 space-y-2"
          role="alert"
        >
          <p>
            Confirm <strong>{confirmAction.label}</strong> for{" "}
            <span className="font-mono">{referral.referral_id}</span>?
          </p>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={mutation.isPending}
              onClick={() => mutation.mutate({ action: confirmAction })}
              className="cb-button cb-button--primary !min-h-[1.9rem] !px-2.5 !py-1 !text-xs"
            >
              Confirm
            </button>
            <button
              type="button"
              disabled={mutation.isPending}
              onClick={() => setConfirmAction(null)}
              className="cb-button cb-button--secondary !min-h-[1.9rem] !px-2.5 !py-1 !text-xs"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {rejectOpen && (
        <form
          onSubmit={handleRejectSubmit}
          className="rounded-lg border border-rose-200 bg-rose-50/70 p-3 space-y-2 text-xs"
        >
          <label
            htmlFor={`reject-reason-${referral.referral_id}`}
            className="block font-semibold text-rose-900"
          >
            Rejection reason (required)
          </label>
          <textarea
            id={`reject-reason-${referral.referral_id}`}
            rows={2}
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
            placeholder="Specify what documentation or clinical detail needs revision…"
            className="w-full rounded-md border border-rose-200 bg-white px-2.5 py-1.5 text-xs text-slate-900 focus:outline-none focus:ring-2 focus:ring-rose-500"
          />
          <div className="flex items-center gap-2">
            <button
              type="submit"
              disabled={mutation.isPending}
              className="cb-button border border-rose-300 bg-rose-700 text-white hover:bg-rose-800 !min-h-[1.9rem] !px-2.5 !py-1 !text-xs"
            >
              Confirm rejection
            </button>
            <button
              type="button"
              disabled={mutation.isPending}
              onClick={() => {
                setRejectOpen(false);
                setRejectReason("");
              }}
              className="cb-button cb-button--secondary !min-h-[1.9rem] !px-2.5 !py-1 !text-xs"
            >
              Cancel
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
