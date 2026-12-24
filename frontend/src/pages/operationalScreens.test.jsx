import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import DashboardPage from "./DashboardPage";
import ReferralsListPage from "./ReferralsListPage";
import { useAuth } from "../auth/AuthContext";
import { listReferrals } from "../lib/api";

jest.mock("../auth/AuthContext", () => ({ useAuth: jest.fn() }));
jest.mock("../lib/api", () => ({
  ...jest.requireActual("../lib/api"),
  listReferrals: jest.fn(),
}));
jest.mock("react-router-dom", () => {
  const ReactModule = jest.requireActual("react");
  return {
    Link: ({ to, children, ...props }) => ReactModule.createElement("a", { href: to, ...props }, children),
    useSearchParams: () => [new URLSearchParams(globalThis.window.location.search), (params) => {
      const query = params.toString();
      globalThis.window.history.replaceState({}, "", `${globalThis.window.location.pathname}${query ? `?${query}` : ""}`);
    }],
  };
}, { virtual: true });

const fixture = [
  {
    referral_id: "CLB-201", status: "created", created_at: "2026-12-10T09:00:00Z", created_by: "referrer-a", patient_id: "P-21",
    extracted: { patient: { patient_age: 46, patient_sex: "female" }, situation: { reason_for_referral: "Persistent headache" }, recommendation: { referred_to: "Neurology" } },
  },
  {
    referral_id: "CLB-202", status: "sent", created_at: "2026-12-11T09:00:00Z", sent_at: "2026-12-12T09:00:00Z", assigned_to: "doctor-b", created_by: "referrer-a",
    extracted: { situation: { reason_for_referral: "Review follow up" }, recommendation: { referred_to: "Cardiology" } },
  },
];

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

function mount(ui, { role = "admin", pathname = "/app" } = {}) {
  const container = document.createElement("div");
  document.body.appendChild(container);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  useAuth.mockReturnValue({ user: { role, username: "test-user", fullName: "Dr Test User" } });
  const root = createRoot(container);
  window.history.replaceState({}, "", pathname);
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
      reject(new Error("Timed out waiting for the expected DOM state."));
    }, 3000);
    observer.observe(container, { childList: true, subtree: true, characterData: true });
  });
}

async function flushQueries(container, predicate) {
  await act(async () => waitForDom(container, predicate));
}

beforeEach(() => {
  listReferrals.mockReset();
  listReferrals.mockResolvedValue(fixture);
});

test("dashboard renders a referral loading skeleton before showing counts", async () => {
  let resolveReferrals;
  listReferrals.mockReturnValue(new Promise((resolve) => { resolveReferrals = resolve; }));
  const view = mount(<DashboardPage />);
  expect(view.container.querySelector('[data-testid="dashboard-loading"]')).not.toBeNull();
  await act(async () => { resolveReferrals(fixture); await Promise.resolve(); });
  await flushQueries(view.container, () => view.container.textContent.includes("Visible referrals"));
  expect(view.container.textContent).toContain("Visible referrals");
  expect(view.container.textContent).toContain("2");
  expect(view.container.textContent).toContain("Based on referrals available to your account");
  await view.unmount();
});

test("dashboard empty and API error states are explicit and retryable", async () => {
  listReferrals.mockResolvedValueOnce([]);
  const empty = mount(<DashboardPage />);
  await flushQueries(empty.container, () => empty.container.textContent.includes("No referrals are available yet."));
  expect(empty.container.textContent).toContain("No referrals are available yet.");
  await empty.unmount();

  listReferrals.mockRejectedValueOnce({ response: { status: 503, data: { detail: "Service unavailable" } } });
  const failed = mount(<DashboardPage />);
  await flushQueries(failed.container, () => failed.container.textContent.includes("Dashboard data could not be loaded"));
  expect(failed.container.textContent).toContain("Dashboard data could not be loaded");
  expect(failed.container.querySelector('[role="alert"] button')).not.toBeNull();
  await failed.unmount();
});

test("dashboard communicates a forbidden API response without claiming the session expired", async () => {
  listReferrals.mockRejectedValueOnce({ response: { status: 403, data: { detail: "Forbidden" } } });
  const view = mount(<DashboardPage />, { role: "receiving_clinician" });
  await flushQueries(view.container, () => view.container.textContent.includes("Referral access is unavailable"));
  expect(view.container.textContent).toContain("not authorized to view this referral data");
  expect(view.container.querySelector('[role="alert"] button')).toBeNull();
  await view.unmount();
});

test("dashboard exposes role-appropriate creation and attention options", async () => {
  const admin = mount(<DashboardPage />, { role: "admin" });
  await flushQueries(admin.container, () => admin.container.textContent.includes("New referral"));
  expect(admin.container.textContent).toContain("New referral");
  expect(admin.container.textContent).toContain("Intake review");
  await admin.unmount();

  const receiving = mount(<DashboardPage />, { role: "receiving_clinician" });
  await flushQueries(receiving.container, () => receiving.container.textContent.includes("Acknowledgement pending"));
  expect(receiving.container.textContent).not.toContain("New referral");
  expect(receiving.container.textContent).toContain("Acknowledgement pending");
  await receiving.unmount();
});

test("register renders API fields, supports search and status filtering, and handles no results", async () => {
  const view = mount(<ReferralsListPage />, { pathname: "/app/referrals" });
  await flushQueries(view.container, () => view.container.textContent.includes("CLB-201"));
  expect(view.container.textContent).toContain("CLB-201");
  expect(view.container.textContent).toContain("P-21");
  expect(view.container.textContent).toContain("Persistent headache");
  expect(view.container.textContent).not.toContain("Source facility");

  const search = view.container.querySelector("#referral-search");
  await act(async () => {
    Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(search, "Neurology");
    search.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await flushQueries(view.container, () => view.container.textContent.includes("1 matching referral"));
  expect(view.container.textContent).toContain("CLB-201");
  expect(view.container.textContent).not.toContain("CLB-202");

  const status = view.container.querySelector('select');
  await act(async () => {
    Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, "value").set.call(status, "sent");
    status.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flushQueries(view.container, () => view.container.textContent.includes("No matching referrals"));
  expect(view.container.textContent).toContain("No matching referrals");
  await act(async () => view.container.querySelector('[aria-label="Remove Status: Sent filter"]').click());
  expect(view.container.textContent).toContain("CLB-201");
  expect(view.container.textContent).not.toContain("CLB-202");
  await act(async () => view.container.querySelector(".ops-clear-filters").click());
  expect(view.container.textContent).toContain("CLB-201");
  expect(view.container.textContent).toContain("CLB-202");
  await view.unmount();
});

test("register applies entry status from the dashboard and hides creation for receiving clinicians", async () => {
  const view = mount(<ReferralsListPage />, { role: "receiving_clinician", pathname: "/app/referrals?status=sent" });
  await flushQueries(view.container, () => view.container.textContent.includes("CLB-202"));
  expect(view.container.textContent).toContain("CLB-202");
  expect(view.container.textContent).not.toContain("CLB-201");
  expect(view.container.textContent).not.toContain("New referral");
  await view.unmount();
});
