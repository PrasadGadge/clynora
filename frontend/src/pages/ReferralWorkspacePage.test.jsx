import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import ReferralWorkspacePage from "./ReferralWorkspacePage";
import { useAuth } from "../auth/AuthContext";
import { getReferral, getReferralHistory, getReferralVersions, getReferralVersion, approveReferral, updateReferralStatus } from "../lib/api";

jest.mock("../auth/AuthContext", () => ({ useAuth: jest.fn() }));
jest.mock("react-router-dom", () => ({
  useParams: () => ({ id: "CLB-TEST-01" }),
  useSearchParams: () => [new URLSearchParams(globalThis.location.search), (params) => globalThis.history.replaceState(null, "", `?${params.toString()}`)],
  Link: ({ to, children, onClick, ...props }) => <a href={to} onClick={onClick} {...props}>{children}</a>,
}), { virtual: true });
jest.mock("../lib/api", () => ({
  getReferral: jest.fn(), getReferralHistory: jest.fn(), getReferralVersions: jest.fn(), getReferralVersion: jest.fn(),
  getPatient: jest.fn(), getClinic: jest.fn(), getDoctor: jest.fn(), approveReferral: jest.fn(),
  updateReferralStatus: jest.fn(), rejectReferral: jest.fn(), getErrorMessage: jest.fn((error) => error?.message || "Request failed"),
  STATUS_LABEL: { created: "Created", reviewed: "Reviewed", approved: "Approved", sent: "Sent", acknowledged: "Acknowledged", closed: "Closed", rejected: "Rejected" },
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let container; let root; let queryClient; let confirmSpy;

const referralFixture = (overrides = {}) => ({
  referral_id: "CLB-TEST-01", raw_text: "Patient 64 F. Chest discomfort. Allergies not documented.",
  extracted: {
    patient: { patient_age: 64, patient_sex: "female" },
    situation: { reason_for_referral: "Chest discomfort", urgency_documented: null, urgency_source: "not_documented" },
    background: { history: "Hypertension", medications: ["amlodipine"], allergies: [] },
    assessment: { vitals: { blood_pressure: "128/78 mmHg", heart_rate: "84 bpm", spo2: null, temperature: null }, investigations: ["ECG pending"], diagnosis_documented: null, imaging: [] },
    recommendation: { referred_to: "Cardiology", referring_physician_contact: "Dr Example", treatment_documented: null },
  },
  validation: { missing_fields: ["allergies"], potential_conflicts: ["Medication and allergy information requires verification"], quality_score: 75, band: "needs_information", missing_critical_count: 1, missing_optional_count: 1, conflict_count: 1, base_score: 100, possible_duplicates: [] },
  source_evidence: { "situation.reason_for_referral": { field_name: "reason_for_referral", value: "Chest discomfort", source: "Chest discomfort." } },
  sbar: "=== SBAR HANDOVER (draft — clinician review required) ===\n\nS — SITUATION\nChest discomfort\nUrgency: Not documented\n\nB — BACKGROUND\nHistory: Hypertension\nMedications: amlodipine\nAllergies: Not documented\n\nA — ASSESSMENT\nVitals: BP 128/78 mmHg, HR 84 bpm, SpO2 Not documented, Temp Not documented\nInvestigations: ECG pending\n\nR — RECOMMENDATION / REQUEST\nReferred to: Cardiology\nReferring physician contact: Dr Example\n--- Referral Quality Score: 75/100 ---",
  status: "created", created_at: "2026-12-01T10:00:00Z", created_by: "clinician", assigned_to: "", clinic_id: null, patient_id: null, intake_source: "ai", ai_extraction_status: "success", is_demo: false,
  ...overrides,
});

async function mount({ role = "referring_clinician", username = "clinician", entry = "/app/referrals/CLB-TEST-01?tab=overview", referral = referralFixture(), referralError = null } = {}) {
  container = document.createElement("div"); document.body.appendChild(container);
  window.history.replaceState(null, "", entry);
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  useAuth.mockReturnValue({ user: { role, username, fullName: "Dr Example" } });
  let persistedReferral = referral;
  if (referralError) getReferral.mockRejectedValue(referralError);
  else getReferral.mockImplementation(async () => persistedReferral);
  getReferralHistory.mockResolvedValue([{ id: 1, event_type: "referral_created", actor_username: "clinician", actor_role: "referring_clinician", created_at: "2026-12-01T10:00:00Z", new_status: "created", change_summary: "Referral created" }]);
  getReferralVersions.mockResolvedValue([{ version_number: 1, actor_username: "clinician", change_summary: "Initial intake", created_at: "2026-12-01T10:00:00Z" }]);
  getReferralVersion.mockResolvedValue({ version_number: 1, data: referral });
  approveReferral.mockImplementation(async (_id, edited) => { persistedReferral = { ...persistedReferral, status: "approved", sbar: edited || persistedReferral.sbar }; return persistedReferral; });
  updateReferralStatus.mockImplementation(async (_id, status) => { persistedReferral = { ...persistedReferral, status }; return persistedReferral; });
  confirmSpy = jest.spyOn(window, "confirm").mockReturnValue(true);
  root = createRoot(container);
  await act(async () => { root.render(<QueryClientProvider client={queryClient}><ReferralWorkspacePage /></QueryClientProvider>); await new Promise((resolve) => setTimeout(resolve, 0)); });
}

async function click(label) {
  const item = [...container.querySelectorAll("a,button,summary")].find((candidate) => candidate.textContent.includes(label));
  if (!item) throw new Error(`Unable to find control containing “${label}”`);
  await act(async () => { item.click(); await new Promise((resolve) => setTimeout(resolve, 0)); });
}

async function waitForText(text) {
  if (container.textContent.includes(text)) return;
  await act(async () => new Promise((resolve, reject) => {
    const observer = new MutationObserver(() => { if (container.textContent.includes(text)) { observer.disconnect(); clearTimeout(timeout); resolve(); } });
    const timeout = setTimeout(() => { observer.disconnect(); reject(new Error(`Timed out waiting for “${text}”`)); }, 2000);
    observer.observe(container, { childList: true, subtree: true, characterData: true });
  }));
}

async function unmount() {
  await act(async () => root.unmount());
  queryClient.clear(); container.remove(); confirmSpy.mockRestore();
}

beforeEach(() => jest.clearAllMocks());

test("loads persisted referral header and overview metrics from the referral response", async () => {
  await mount(); await waitForText("CLB-TEST-01");
  expect(container.textContent).toContain("Chest discomfort");
  expect(container.textContent).toContain("75");
  expect(container.textContent).toContain("Not a Clinical Risk Score");
  expect(container.textContent).toContain("Allergies — not documented");
  expect(getReferral).toHaveBeenCalledWith("CLB-TEST-01");
  await unmount();
});

test("direct-linked Intelligence tab shows original source, persisted extraction caveat, and heuristic evidence", async () => {
  await mount({ entry: "/app/referrals/CLB-TEST-01?tab=intelligence" }); await waitForText("Original referral and structured information");
  expect(container.textContent).toContain("Persisted extraction is authoritative");
  expect(container.textContent).toContain("Heuristic source excerpt — not verified source location");
  expect(container.textContent).toContain("not proof of clinical correctness");
  const missingField = [...container.querySelectorAll("button")].find((button) => button.textContent.includes("Allergies") && button.textContent.includes("Not documented"));
  await act(async () => missingField.click());
  expect(container.textContent).toContain("No source excerpt is available for this field");
  await unmount();
});

test("receiving clinician can inspect SBAR but cannot edit or approve it", async () => {
  await mount({ role: "receiving_clinician", username: "receiver", entry: "/app/referrals/CLB-TEST-01?tab=sbar" }); await waitForText("SBAR handover");
  expect(container.textContent).toContain("Receiving clinicians cannot approve this referral");
  expect(container.querySelector("#sbar-editor")).toBeNull();
  expect(container.textContent).not.toContain("Approve handover");
  await unmount();
});

test("receiving clinician sees acknowledgement only for a sent referral and transition refreshes persisted state", async () => {
  await mount({ role: "receiving_clinician", username: "receiver", referral: referralFixture({ status: "sent" }) });
  await waitForText("Acknowledge receipt");
  expect([...container.querySelectorAll("button")].some((button) => button.textContent.includes("Mark reviewed"))).toBe(false);
  await click("Acknowledge receipt");
  await waitForText("Current state Acknowledged");
  expect(updateReferralStatus).toHaveBeenCalledWith("CLB-TEST-01", "acknowledged");
  expect(queryClient.getQueryData(["referral", "CLB-TEST-01"]).status).toBe("acknowledged");
  await unmount();
});

test("authorized owner saves an edited SBAR through backend approval and refreshes referral caches", async () => {
  await mount({ entry: "/app/referrals/CLB-TEST-01?tab=sbar" }); await waitForText("Edit handover before approval");
  const editor = container.querySelector("#sbar-editor");
  await act(async () => { const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, "value").set; setter.call(editor, "Reviewed SBAR text"); editor.dispatchEvent(new Event("input", { bubbles: true })); editor.dispatchEvent(new Event("change", { bubbles: true })); });
  await click("Save edits and approve");
  await waitForText("Backend status confirms approved");
  expect(approveReferral).toHaveBeenCalledWith("CLB-TEST-01", "Reviewed SBAR text");
  expect(queryClient.getQueryData(["referral", "CLB-TEST-01"]).status).toBe("approved");
  await unmount();
});

test("activity and stored version content are loaded from their referral-scoped APIs", async () => {
  await mount({ entry: "/app/referrals/CLB-TEST-01?tab=activity" }); await waitForText("Referral activity");
  expect(container.textContent).toContain("Referral created");
  expect(container.textContent).toContain("not a tamper-proof ledger");
  await click("Versions"); await waitForText("Version 1");
  await click("Version 1"); await waitForText("View complete stored snapshot");
  expect(getReferralVersion).toHaveBeenCalledWith("CLB-TEST-01", 1);
  await unmount();
});

test("failed referral retrieval presents unavailable state without showing protected details", async () => {
  await mount({ referralError: { response: { status: 403, data: { detail: "Access to this referral is not authorized" } } } });
  await waitForText("Referral unavailable");
  expect(container.textContent).not.toContain("Access to this referral is not authorized");
  await unmount();
});

test("clinical data tab separates documented fields from not documented fields", async () => {
  await mount({ entry: "/app/referrals/CLB-TEST-01?tab=clinical" });
  await waitForText("Clinical information");
  expect(container.textContent).toContain("128/78 mmHg");
  expect(container.textContent).toContain("amlodipine");
  expect(container.textContent).toContain("Not documented");
  expect(container.textContent).toContain("do not mean a negative clinical finding");
  await unmount();
});

test("failed approval keeps persisted SBAR and status unchanged", async () => {
  await mount({ entry: "/app/referrals/CLB-TEST-01?tab=sbar" });
  await waitForText("Edit handover before approval");
  approveReferral.mockRejectedValueOnce({ response: { status: 403, data: { detail: "Forbidden" } } });
  await click("Approve handover");
  await new Promise((resolve) => setTimeout(resolve, 20));
  expect(container.textContent).toContain("This handover is a draft and has not been approved.");
  expect(queryClient.getQueryData(["referral", "CLB-TEST-01"]).status).toBe("created");
  await unmount();
});
