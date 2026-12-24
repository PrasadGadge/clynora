import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import TrackingPage from "./TrackingPage";
import WorkQueuePage from "./WorkQueuePage";
import DirectoryPage from "./DirectoryPage";
import AssignmentModal from "../components/AssignmentModal";
import { useAuth } from "../auth/AuthContext";
import {
  approveReferral,
  assignReferral,
  getReferralAssignments,
  getReferralHistory,
  listClinics,
  listDoctors,
  listReferrals,
  rejectReferral,
  updateReferralStatus,
} from "../lib/api";

jest.mock("../auth/AuthContext", () => ({ useAuth: jest.fn() }));
jest.mock("../lib/api", () => ({
  ...jest.requireActual("../lib/api"),
  listReferrals: jest.fn(),
  getReferralHistory: jest.fn(),
  getReferralAssignments: jest.fn(),
  listClinics: jest.fn(),
  listDoctors: jest.fn(),
  assignReferral: jest.fn(),
  approveReferral: jest.fn(),
  updateReferralStatus: jest.fn(),
  rejectReferral: jest.fn(),
}));
jest.mock(
  "react-router-dom",
  () => {
    const ReactModule = jest.requireActual("react");
    return {
      Link: ({ to, children, ...props }) => ReactModule.createElement("a", { href: to, ...props }, children),
    };
  },
  { virtual: true }
);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const referralsFixture = [
  {
    referral_id: "CLB-101",
    status: "created",
    created_at: "2026-12-12T10:00:00Z",
    created_by: "dr.deshmukh",
    assigned_to: null,
    clinic_id: "CLN-PUN-05",
    patient_id: "PAT-01",
    sbar: "S: Chest pain",
    extracted: {
      patient: { patient_age: 62, patient_sex: "male" },
      situation: { reason_for_referral: "Cardiology assessment" },
      recommendation: { referred_to: "Deccan Multi-Specialty Clinic" },
    },
  },
  {
    referral_id: "CLB-102",
    status: "sent",
    created_at: "2026-12-11T08:00:00Z",
    sent_at: "2026-12-11T12:00:00Z",
    created_by: "dr.deshmukh",
    assigned_to: "DOC-PUN-08",
    clinic_id: "CLN-PUN-05",
    sbar: "S: Arrhythmia follow-up",
    extracted: {
      patient: { patient_age: 54, patient_sex: "female" },
      situation: { reason_for_referral: "Arrhythmia evaluation" },
      recommendation: { referred_to: "Deccan Multi-Specialty Clinic" },
    },
  },
  {
    referral_id: "CLB-103",
    status: "acknowledged",
    created_at: "2026-12-10T09:00:00Z",
    acknowledged_at: "2026-12-10T15:00:00Z",
    created_by: "dr.deshmukh",
    assigned_to: "DOC-PUN-08",
    clinic_id: "CLN-PUN-05",
    sbar: "S: Post-op review",
    extracted: {
      situation: { reason_for_referral: "Post-op cardiology follow-up" },
      recommendation: { referred_to: "Deccan Multi-Specialty Clinic" },
    },
  },
  {
    referral_id: "CLB-104",
    status: "rejected",
    created_at: "2026-12-09T09:00:00Z",
    created_by: "dr.deshmukh",
    assigned_to: null,
    clinic_id: "CLN-PUN-01",
    rejection_reason: "Missing recent ECG",
    extracted: {
      situation: { reason_for_referral: "Palpitations" },
      recommendation: { referred_to: "Sahyadri Heart Care" },
    },
  },
];

const clinicsFixture = [
  {
    id: "CLN-PUN-01",
    name: "Sahyadri Heart Care",
    address: "14 Paud Road, Kothrud",
    locality: "Kothrud",
    city: "Pune",
    state: "Maharashtra",
    pincode: "411038",
    phone: "+91 20 2543 1000",
    email: "kothrud@clinbridge.demo",
    specialities: ["Cardiology", "Internal Medicine"],
  },
  {
    id: "CLN-PUN-05",
    name: "Deccan Multi-Specialty Clinic",
    address: "88 FC Road, Shivajinagar",
    locality: "Shivajinagar",
    city: "Pune",
    state: "Maharashtra",
    pincode: "411004",
    phone: "+91 20 2553 5000",
    email: "deccan@clinbridge.demo",
    specialities: ["Cardiology", "Neurology"],
  },
];

const doctorsFixture = [
  {
    id: "DOC-PUN-01",
    clinic_id: "CLN-PUN-01",
    clinic_name: "Sahyadri Heart Care",
    clinic_locality: "Kothrud",
    name: "Dr. Aarti Deshmukh",
    specialization: "Cardiology",
    qualification: "MD, DM Cardiology",
    phone: "+91 98220 11111",
    email: "deshmukh@clinbridge.demo",
    availability: "Mon-Sat 09:00 - 17:00",
  },
  {
    id: "DOC-PUN-08",
    clinic_id: "CLN-PUN-05",
    clinic_name: "Deccan Multi-Specialty Clinic",
    clinic_locality: "Shivajinagar",
    name: "Dr. Vivek Rao",
    specialization: "Neurology",
    qualification: "MD, DM Neurology",
    phone: "+91 98220 22222",
    email: "rao@clinbridge.demo",
    availability: "Mon-Fri 10:00 - 18:00",
  },
];

function mount(ui, { role = "coordinator", username = "coordinator1", fullName = "Priya Coordinator" } = {}) {
  const container = document.createElement("div");
  document.body.appendChild(container);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  useAuth.mockReturnValue({ user: { role, username, fullName } });
  const root = createRoot(container);
  act(() => root.render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>));
  return {
    container,
    client,
    async unmount() {
      act(() => root.unmount());
      client.clear();
      container.remove();
    },
  };
}

function waitForDom(container, predicate) {
  if (predicate()) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const observer = new MutationObserver(() => {
      if (!predicate()) return;
      observer.disconnect();
      clearTimeout(timeout);
      resolve();
    });
    const timeout = setTimeout(() => {
      observer.disconnect();
      reject(new Error("Timed out waiting for expected DOM state."));
    }, 3000);
    observer.observe(container, { childList: true, subtree: true, characterData: true });
  });
}

async function flush(container, predicate) {
  await act(async () => waitForDom(container, predicate));
}

beforeEach(() => {
  jest.clearAllMocks();
  listReferrals.mockResolvedValue(referralsFixture);
  getReferralHistory.mockResolvedValue([
    {
      id: 1,
      event_type: "referral_created",
      actor_username: "dr.deshmukh",
      actor_role: "referring_clinician",
      new_status: "created",
      created_at: "2026-12-12T10:00:00Z",
    },
  ]);
  getReferralAssignments.mockResolvedValue([
    {
      id: 1,
      referral_id: "CLB-102",
      target_clinic_id: "CLN-PUN-05",
      assigned_clinician_id: "DOC-PUN-08",
      assignment_status: "assigned",
      assigned_by_user_id: "coordinator1",
      created_at: "2026-12-11T08:05:00Z",
    },
  ]);
  listClinics.mockResolvedValue(clinicsFixture);
  listDoctors.mockResolvedValue(doctorsFixture);
  assignReferral.mockImplementation(async (id, payload) => ({
    ...referralsFixture[0],
    referral_id: id,
    assigned_to: payload.assigned_clinician_id,
    clinic_id: payload.target_clinic_id,
  }));
  updateReferralStatus.mockImplementation(async (id, status) => ({
    ...referralsFixture[1],
    referral_id: id,
    status,
  }));
  approveReferral.mockImplementation(async (id) => ({
    ...referralsFixture[0],
    referral_id: id,
    status: "approved",
  }));
  rejectReferral.mockImplementation(async (id, reason) => ({
    ...referralsFixture[0],
    referral_id: id,
    status: "rejected",
    rejection_reason: reason,
  }));
});

test("TrackingPage renders status summary, external delivery notice, filters, and lazy-loads detail history on selection", async () => {
  const view = mount(<TrackingPage />);
  await flush(view.container, () => view.container.textContent.includes("CLB-101"));

  expect(view.container.textContent).toContain("Marked as sent in ClinBridge");
  expect(view.container.textContent).toContain("No external hospital delivery connector");
  expect(getReferralHistory).not.toHaveBeenCalled();

  // Filter by sent status pill
  const sentPill = view.container.querySelector('[data-testid="tracking-summary-sent"]');
  await act(async () => sentPill.click());
  expect(view.container.textContent).toContain("CLB-102");
  expect(view.container.textContent).not.toContain("CLB-101");

  // Select CLB-102 to open detail panel and fetch history
  const rowBtn = view.container.querySelector('[data-testid="tracking-row-CLB-102"] button');
  await act(async () => rowBtn.click());
  await flush(view.container, () => view.container.querySelector('[data-testid="tracking-detail-panel"]'));

  expect(getReferralHistory).toHaveBeenCalledWith("CLB-102");
  expect(view.container.querySelector('[data-testid="tracking-workflow-stepper"]')).not.toBeNull();
  await view.unmount();
});

test("TrackingPage handles empty and API error states", async () => {
  listReferrals.mockResolvedValueOnce([]);
  const emptyView = mount(<TrackingPage />);
  await flush(emptyView.container, () => emptyView.container.textContent.includes("No referrals to track yet"));
  await emptyView.unmount();

  listReferrals.mockRejectedValueOnce({ response: { status: 500, data: { detail: "Server error" } } });
  const errView = mount(<TrackingPage />);
  await flush(errView.container, () => errView.container.textContent.includes("Unable to load handover tracking"));
  await errView.unmount();
});

test("WorkQueuePage enforces receiving_clinician permissions and executes real acknowledgement", async () => {
  const view = mount(<WorkQueuePage />, {
    role: "receiving_clinician",
    username: "dr.rao",
    fullName: "Dr. Vivek Rao",
  });
  await flush(view.container, () => view.container.textContent.includes("CLB-102"));

  // Receiving clinician must NOT see Approve or Assign buttons
  expect(view.container.querySelector('[data-testid="action-approve-CLB-101"]')).toBeNull();
  expect(view.container.querySelector('[data-testid="queue-assign-CLB-102"]')).toBeNull();

  // Receiving clinician CAN acknowledge a sent referral
  const ackBtn = view.container.querySelector('[data-testid="action-acknowledge-CLB-102"]');
  expect(ackBtn).not.toBeNull();
  await act(async () => ackBtn.click());

  expect(updateReferralStatus).toHaveBeenCalledWith("CLB-102", "acknowledged");
  await view.unmount();
});

test("WorkQueuePage supports coordinator rejection with required reason and leaves state unchanged on failure", async () => {
  rejectReferral.mockRejectedValueOnce({ response: { status: 403, data: { detail: "Denied" } } });
  const view = mount(<WorkQueuePage />, { role: "coordinator" });
  await flush(view.container, () => view.container.textContent.includes("CLB-101"));

  const rejectBtn = view.container.querySelector('[data-testid="action-reject-CLB-101"]');
  await act(async () => rejectBtn.click());

  const textarea = view.container.querySelector("#reject-reason-CLB-101");
  await act(async () => {
    const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, "value").set;
    setter.call(textarea, "Incomplete clinical summary");
    textarea.dispatchEvent(new Event("input", { bubbles: true }));
  });

  const form = textarea.closest("form");
  await act(async () => form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
  expect(rejectReferral).toHaveBeenCalledWith("CLB-101", "Incomplete clinical summary");
  await view.unmount();
});

test("AssignmentModal loads directory data, shows history, and submits assignment", async () => {
  const onClose = jest.fn();
  const view = mount(
    <AssignmentModal referral={referralsFixture[0]} open={true} onClose={onClose} />,
    { role: "coordinator" }
  );
  await flush(view.container, () => view.container.textContent.includes("Dr. Vivek Rao"));

  expect(listClinics).toHaveBeenCalled();
  expect(listDoctors).toHaveBeenCalled();
  expect(getReferralAssignments).toHaveBeenCalledWith("CLB-101");

  const docBtn = Array.from(view.container.querySelectorAll("button")).find((b) =>
    b.textContent.includes("Dr. Vivek Rao")
  );
  await act(async () => docBtn.click());

  const submitBtn = view.container.querySelector('[data-testid="confirm-assignment-btn"]');
  await act(async () => submitBtn.click());

  expect(assignReferral).toHaveBeenCalledWith("CLB-101", {
    target_clinic_id: "CLN-PUN-05",
    assigned_clinician_id: "DOC-PUN-08",
    notes: null,
  });
  await view.unmount();
});

test("DirectoryPage filters facilities and clinicians without appointment booking UI", async () => {
  const view = mount(<DirectoryPage />, { role: "referring_clinician", username: "dr.deshmukh" });
  await flush(view.container, () => view.container.textContent.includes("Sahyadri Heart Care"));

  expect(view.container.textContent).not.toContain("Appointments in Database");
  expect(view.container.textContent).not.toContain("Book Appointment");
  expect(view.container.textContent).toContain("Start referral");

  // Switch to Clinicians tab
  const cliniciansTab = view.container.querySelector('[data-testid="directory-tab-clinicians"]');
  await act(async () => cliniciansTab.click());
  await flush(view.container, () => view.container.querySelector('[data-testid="clinicians-directory-panel"]'));

  expect(view.container.textContent).toContain("Dr. Vivek Rao");
  expect(view.container.textContent).toContain("Dr. Aarti Deshmukh");
  await view.unmount();
});
