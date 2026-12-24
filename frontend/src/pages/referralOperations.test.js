import {
  canCreateReferrals,
  filterReferrals,
  getAttentionItems,
  getLastWorkflowDate,
  getStatusCounts,
} from "./referralOperations";

const referrals = [
  { referral_id: "CLB-101", status: "created", created_at: "2026-12-10T09:00:00Z", created_by: "referrer-a", patient_id: "P-11", extracted: { situation: { reason_for_referral: "Chest discomfort" }, recommendation: { referred_to: "Cardiology" } } },
  { referral_id: "CLB-102", status: "sent", created_at: "2026-12-11T09:00:00Z", sent_at: "2026-12-12T12:00:00Z", assigned_to: "doctor-b", extracted: { situation: { reason_for_referral: "Follow up" }, recommendation: { referred_to: "Neurology" } } },
  { referral_id: "CLB-103", status: "closed", created_at: "2026-12-09T09:00:00Z", closed_at: "2026-12-13T12:00:00Z" },
  { referral_id: "CLB-104", status: "rejected", created_at: "2026-12-08T09:00:00Z" },
];

test("counts every workflow state from the visible referral list and identifies unsupported states", () => {
  const result = getStatusCounts([...referrals, { referral_id: "legacy", status: "unknown" }]);
  expect(result.counts.created).toBe(1);
  expect(result.counts.sent).toBe(1);
  expect(result.counts.closed).toBe(1);
  expect(result.counts.rejected).toBe(1);
  expect(result.unrecognized).toBe(1);
  expect(result.total).toBe(5);
});

test("exposes only role-relevant workflow states and referral creation permissions", () => {
  expect(getAttentionItems(referrals, "receiving_clinician").map((item) => item.label)).toEqual(["Acknowledgement pending"]);
  expect(getAttentionItems(referrals, "coordinator").map((item) => item.label)).toEqual(["Intake review", "Acknowledgement pending"]);
  expect(getAttentionItems(referrals, "referring_clinician").map((item) => item.label)).toEqual(["Intake review"]);
  expect(canCreateReferrals("admin")).toBe(true);
  expect(canCreateReferrals("referring_clinician")).toBe(true);
  expect(canCreateReferrals("coordinator")).toBe(false);
  expect(canCreateReferrals("receiving_clinician")).toBe(false);
});

test("applies combined search, workflow status, destination, assignment, and creation-date filters", () => {
  const result = filterReferrals(referrals, {
    query: "follow up",
    status: "sent",
    destination: "neuro",
    assignedTo: "doctor-b",
    createdFrom: "2026-12-11",
    createdTo: "2026-12-11",
  });
  expect(result.map((referral) => referral.referral_id)).toEqual(["CLB-102"]);
  expect(filterReferrals(referrals, { query: "no match", status: "all" })).toEqual([]);
  expect(filterReferrals(referrals, { query: "", status: "all" }).map((referral) => referral.referral_id)).toEqual(["CLB-102", "CLB-101", "CLB-103", "CLB-104"]);
});

test("uses the most recent available persisted workflow timestamp", () => {
  expect(getLastWorkflowDate(referrals[1])).toBe("2026-12-12T12:00:00Z");
  expect(getLastWorkflowDate({ created_at: "invalid" })).toBeNull();
  expect(getLastWorkflowDate({})).toBeNull();
});
