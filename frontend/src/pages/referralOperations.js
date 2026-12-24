import { STATUS_VALUES } from "../lib/api";

export const STATUS_GROUPS = [
  { status: "created", label: "Created" },
  { status: "reviewed", label: "Reviewed" },
  { status: "approved", label: "Approved" },
  { status: "sent", label: "Sent" },
  { status: "acknowledged", label: "Acknowledged" },
  { status: "closed", label: "Closed" },
  { status: "rejected", label: "Rejected" },
];

export const ATTENTION_BY_ROLE = {
  admin: [
    { statuses: ["created"], label: "Intake review", detail: "Newly created referrals" },
    { statuses: ["reviewed"], label: "Approval review", detail: "Reviewed referrals awaiting approval" },
    { statuses: ["approved"], label: "Ready to send", detail: "Approved referrals awaiting internal handover" },
    { statuses: ["sent"], label: "Acknowledgement pending", detail: "Sent referrals awaiting receipt acknowledgement" },
    { statuses: ["acknowledged"], label: "Closure review", detail: "Acknowledged referrals awaiting closure" },
  ],
  coordinator: [
    { statuses: ["created"], label: "Intake review", detail: "Newly created referrals" },
    { statuses: ["approved"], label: "Ready to send", detail: "Approved referrals awaiting internal handover" },
    { statuses: ["sent"], label: "Acknowledgement pending", detail: "Sent referrals awaiting receipt acknowledgement" },
    { statuses: ["acknowledged"], label: "Closure review", detail: "Acknowledged referrals awaiting closure" },
  ],
  referring_clinician: [
    { statuses: ["created"], label: "Intake review", detail: "Your referrals awaiting review" },
    { statuses: ["reviewed"], label: "Approval review", detail: "Your reviewed referrals awaiting approval" },
    { statuses: ["approved"], label: "Ready to send", detail: "Approved referrals awaiting internal handover" },
  ],
  receiving_clinician: [
    { statuses: ["sent"], label: "Acknowledgement pending", detail: "Assigned referrals awaiting your acknowledgement" },
    { statuses: ["acknowledged"], label: "Closure review", detail: "Acknowledged referrals awaiting closure" },
  ],
};

export function canCreateReferrals(role) {
  return role === "admin" || role === "referring_clinician";
}

export function getStatusCounts(referrals) {
  const counts = Object.fromEntries(STATUS_VALUES.map((status) => [status, 0]));
  let unrecognized = 0;
  referrals.forEach(({ status }) => {
    if (Object.prototype.hasOwnProperty.call(counts, status)) counts[status] += 1;
    else unrecognized += 1;
  });
  return { counts, unrecognized, total: referrals.length };
}

export function getAttentionItems(referrals, role) {
  return (ATTENTION_BY_ROLE[role] || []).map((item) => ({
    ...item,
    count: referrals.filter((referral) => item.statuses.includes(referral.status)).length,
    filterStatus: item.statuses.length === 1 ? item.statuses[0] : "all",
  })).filter((item) => item.count > 0);
}

function matchesSearch(referral, query) {
  const fields = [
    referral.referral_id,
    referral.patient_id,
    referral.created_by,
    referral.assigned_to,
    referral.extracted?.situation?.reason_for_referral,
    referral.extracted?.recommendation?.referred_to,
  ];
  return fields.some((value) => typeof value === "string" && value.toLocaleLowerCase().includes(query));
}

export function filterReferrals(referrals, filters) {
  const query = filters.query?.trim().toLocaleLowerCase() || "";
  return referrals.filter((referral) => {
    if (query && !matchesSearch(referral, query)) return false;
    if (filters.status && filters.status !== "all" && referral.status !== filters.status) return false;
    if (filters.createdFrom && (!referral.created_at || referral.created_at.slice(0, 10) < filters.createdFrom)) return false;
    if (filters.createdTo && (!referral.created_at || referral.created_at.slice(0, 10) > filters.createdTo)) return false;
    if (filters.destination && !(referral.extracted?.recommendation?.referred_to || "").toLocaleLowerCase().includes(filters.destination.toLocaleLowerCase())) return false;
    if (filters.assignedTo && referral.assigned_to !== filters.assignedTo) return false;
    return true;
  }).sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""));
}

export function getLastWorkflowDate(referral) {
  return [referral.closed_at, referral.acknowledged_at, referral.sent_at, referral.created_at]
    .filter((value) => value && !Number.isNaN(new Date(value).getTime()))
    .sort((a, b) => new Date(a).getTime() - new Date(b).getTime())
    .slice(-1)[0] || null;
}

export function formatReferralDate(value) {
  if (!value) return "Not recorded";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Not recorded";
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(date);
}

export function formatReferralDateTime(value) {
  if (!value) return "Not recorded";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Not recorded";
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

export function canAssignReferral(referral, user) {
  if (!referral || !user) return false;
  if (user.role === "admin" || user.role === "coordinator") return true;
  return user.role === "referring_clinician" && referral.created_by === user.username;
}

export function getAvailableWorkflowActions(referral, user) {
  if (!referral || !user) return [];
  const { status } = referral;
  const role = user.role;
  const actions = [];

  if (status === "created" && ["referring_clinician", "coordinator", "admin"].includes(role)) {
    actions.push({
      id: "mark_reviewed",
      label: "Mark reviewed",
      targetStatus: "reviewed",
      variant: "secondary",
      requiresConfirm: false,
    });
  }
  if ((status === "created" || status === "reviewed") && ["referring_clinician", "admin"].includes(role)) {
    actions.push({
      id: "approve",
      label: "Approve handover",
      targetStatus: "approved",
      variant: "primary",
      requiresConfirm: false,
    });
  }
  if (status === "approved" && ["referring_clinician", "coordinator", "admin"].includes(role)) {
    actions.push({
      id: "send",
      label: "Mark sent internally",
      targetStatus: "sent",
      variant: "primary",
      requiresConfirm: false,
    });
  }
  if (status === "sent" && ["receiving_clinician", "coordinator", "admin"].includes(role)) {
    actions.push({
      id: "acknowledge",
      label: "Acknowledge receipt",
      targetStatus: "acknowledged",
      variant: "primary",
      requiresConfirm: false,
    });
  }
  if (status === "acknowledged" && ["receiving_clinician", "coordinator", "admin"].includes(role)) {
    actions.push({
      id: "close",
      label: "Close handover",
      targetStatus: "closed",
      variant: "primary",
      requiresConfirm: true,
    });
  }
  if (["created", "reviewed", "approved"].includes(status) && ["referring_clinician", "receiving_clinician", "coordinator", "admin"].includes(role)) {
    actions.push({
      id: "reject",
      label: "Reject referral",
      targetStatus: "rejected",
      variant: "danger",
      requiresReason: true,
    });
  }
  if (status === "rejected" && ["referring_clinician", "coordinator", "admin"].includes(role)) {
    actions.push({
      id: "reopen",
      label: "Reopen for revision",
      targetStatus: "created",
      variant: "secondary",
      requiresConfirm: true,
    });
  }

  return actions;
}

export function getRoleWorkQueues(referrals, user) {
  const role = user?.role;
  const sorted = [...referrals].sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""));

  if (role === "admin") {
    return [
      { key: "created", label: "Intake review", description: "Newly created referrals awaiting initial review", items: sorted.filter((r) => r.status === "created") },
      { key: "reviewed", label: "Awaiting approval", description: "Reviewed referrals ready for clinician approval", items: sorted.filter((r) => r.status === "reviewed") },
      { key: "unassigned", label: "Requires assignment", description: "Active referrals with no assigned clinician", items: sorted.filter((r) => !r.assigned_to && r.status !== "closed" && r.status !== "rejected") },
      { key: "approved", label: "Ready to mark sent", description: "Approved handovers ready for internal sent state", items: sorted.filter((r) => r.status === "approved") },
      { key: "sent", label: "Awaiting acknowledgement", description: "Marked as sent in ClinBridge; awaiting receiving acknowledgement", items: sorted.filter((r) => r.status === "sent") },
      { key: "acknowledged", label: "Awaiting closure", description: "Acknowledged handovers ready to be closed", items: sorted.filter((r) => r.status === "acknowledged") },
      { key: "rejected", label: "Rejected", description: "Referrals returned for revision or coordination", items: sorted.filter((r) => r.status === "rejected") },
      { key: "closed", label: "Completed", description: "Closed handovers", items: sorted.filter((r) => r.status === "closed") },
    ];
  }

  if (role === "coordinator") {
    return [
      { key: "unassigned", label: "Requires assignment", description: "Active referrals without an assigned clinician", items: sorted.filter((r) => !r.assigned_to && r.status !== "closed" && r.status !== "rejected") },
      { key: "assigned", label: "Assigned & active", description: "Assigned referrals currently in progress", items: sorted.filter((r) => Boolean(r.assigned_to) && r.status !== "closed" && r.status !== "rejected") },
      { key: "sent", label: "Awaiting acknowledgement", description: "Internally marked as sent; awaiting receipt acknowledgement", items: sorted.filter((r) => r.status === "sent") },
      { key: "acknowledged", label: "Awaiting closure", description: "Acknowledged referrals ready for handover closure", items: sorted.filter((r) => r.status === "acknowledged") },
      { key: "rejected", label: "Rejected — coordination needed", description: "Rejected referrals that may be reopened or reassigned", items: sorted.filter((r) => r.status === "rejected") },
      { key: "approved", label: "Ready to mark sent", description: "Approved referrals ready for internal sent state", items: sorted.filter((r) => r.status === "approved") },
      { key: "created", label: "Intake review", description: "Newly created referrals", items: sorted.filter((r) => r.status === "created") },
    ];
  }

  if (role === "referring_clinician") {
    return [
      { key: "created", label: "Needs review", description: "Your authored referrals awaiting review", items: sorted.filter((r) => r.status === "created") },
      { key: "reviewed", label: "Awaiting approval", description: "Reviewed referrals awaiting your SBAR approval", items: sorted.filter((r) => r.status === "reviewed") },
      { key: "approved", label: "Ready to mark sent", description: "Approved referrals ready for internal handover", items: sorted.filter((r) => r.status === "approved") },
      { key: "rejected", label: "Rejected — revision needed", description: "Rejected referrals that can be reopened for revision", items: sorted.filter((r) => r.status === "rejected") },
      { key: "in_progress", label: "Internally sent & active", description: "Sent or acknowledged referrals awaiting completion", items: sorted.filter((r) => r.status === "sent" || r.status === "acknowledged") },
      { key: "closed", label: "Completed", description: "Closed handovers", items: sorted.filter((r) => r.status === "closed") },
    ];
  }

  if (role === "receiving_clinician") {
    return [
      { key: "sent", label: "Requires acknowledgement", description: "Referrals marked as sent in ClinBridge awaiting your acknowledgement", items: sorted.filter((r) => r.status === "sent") },
      { key: "acknowledged", label: "Acknowledged — awaiting closure", description: "Referrals you or your team acknowledged awaiting closure", items: sorted.filter((r) => r.status === "acknowledged") },
      { key: "assigned", label: "Assigned incoming", description: "Active referrals directly assigned to you", items: sorted.filter((r) => Boolean(r.assigned_to) && r.status !== "closed" && r.status !== "rejected") },
      { key: "facility_triage", label: "Unassigned facility referrals", description: "Unassigned referrals routed to your facility", items: sorted.filter((r) => !r.assigned_to && r.status !== "closed" && r.status !== "rejected") },
      { key: "completed", label: "Rejected or closed", description: "Completed or rejected referral records", items: sorted.filter((r) => r.status === "closed" || r.status === "rejected") },
    ];
  }

  return [];
}
