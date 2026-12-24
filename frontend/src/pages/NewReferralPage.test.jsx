import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import NewReferralPage from "./NewReferralPage";
import { useAuth } from "../auth/AuthContext";
import {
  createManualReferral, listPatients, listClinics, listDoctors,
  previewManualReferral, listDemoScenarios,
} from "../lib/api";

jest.mock("../auth/AuthContext", () => ({ useAuth: jest.fn() }));
jest.mock("react-router-dom", () => ({ useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("../lib/api", () => ({
  createReferral: jest.fn(), createManualReferral: jest.fn(), runDemoScenario: jest.fn(),
  previewReferral: jest.fn(), previewManualReferral: jest.fn(), previewDemoScenario: jest.fn(),
  listDemoScenarios: jest.fn(), listPatients: jest.fn(), listClinics: jest.fn(), listDoctors: jest.fn(),
  getErrorMessage: jest.fn((error) => error?.message || "Request failed"),
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let root; let container; let queryClient;

async function mount(role = "referring_clinician") {
  container = document.createElement("div"); document.body.appendChild(container);
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  useAuth.mockReturnValue({ user: { role, username: "clinician", fullName: "Dr Clinician" } });
  listPatients.mockResolvedValue([]); listClinics.mockResolvedValue([]); listDoctors.mockResolvedValue([]);
  root = createRoot(container);
  await act(async () => { root.render(<QueryClientProvider client={queryClient}><NewReferralPage /></QueryClientProvider>); await Promise.resolve(); });
}

async function clickButton(label) {
  const button = [...container.querySelectorAll("button")].find((candidate) => candidate.textContent.includes(label));
  if (!button) throw new Error(`Button not found: ${label}`);
  await act(async () => { button.click(); await Promise.resolve(); });
}

async function waitForText(text) {
  if (container.textContent.includes(text)) return;
  await act(async () => new Promise((resolve, reject) => {
    const observer = new MutationObserver(() => {
      if (!container.textContent.includes(text)) return;
      observer.disconnect(); clearTimeout(timeout); resolve();
    });
    const timeout = setTimeout(() => { observer.disconnect(); reject(new Error(`Timed out waiting for ${text}`)); }, 2000);
    observer.observe(container, { childList: true, subtree: true, characterData: true });
  }));
}

async function enterReferralReason() {
  const reason = container.querySelector('input[placeholder="Document the reason for referral"]');
  await act(async () => {
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
    setter.call(reason, "Cardiology review");
    reason.dispatchEvent(new window.Event("input", { bubbles: true }));
    reason.dispatchEvent(new window.Event("change", { bubbles: true }));
  });
}

async function unmount() {
  await act(async () => root.unmount());
  queryClient.clear(); container.remove();
}

beforeEach(() => {
  jest.clearAllMocks();
  previewManualReferral.mockResolvedValue({ extracted: { background: { allergies: [] } }, validation: { quality_score: 80, missing_fields: ["allergies"], potential_conflicts: [] }, source_evidence: {}, sbar: "SBAR draft", intake_source: "manual", ai_extraction_status: "not_used" });
  createManualReferral.mockResolvedValue({ referral_id: "CLB-TEST-01", intake_source: "manual" });
});

test("shows a role-specific denial for accounts without referral creation permission", async () => {
  await mount("receiving_clinician");
  expect(container.textContent).toContain("does not have permission to create referrals");
  expect(container.textContent).not.toContain("Choose an intake method");
  await unmount();
});

test("requires an intake method and preserves manual form data across the guided steps", async () => {
  await mount();
  const progress = container.querySelector('[role="progressbar"][aria-label="Referral creation progress"]');
  expect(progress).not.toBeNull();
  expect(progress.getAttribute("aria-valuenow")).toBe("1");
  await clickButton("Continue");
  expect([...container.querySelectorAll("button")].find((button) => button.textContent.includes("Continue")).disabled).toBe(true);
  await clickButton("Manual referral");
  await clickButton("Continue");
  expect(container.textContent).toContain("Patient information");
  await clickButton("Continue");
  expect(container.textContent).toContain("Clinical information");
  await clickButton("Continue");
  expect(container.textContent).toContain("Enter the reason for referral");
  await enterReferralReason();
  await clickButton("Continue");
  expect(container.textContent).toContain("Structure information");
  await clickButton("Previous");
  expect(container.querySelector('input[placeholder="Document the reason for referral"]').value).toBe("Cardiology review");
  await unmount();
});

test("previews before showing findings and submits only after explicit clinician confirmation", async () => {
  await mount();
  await clickButton("Manual referral"); await clickButton("Continue"); await clickButton("Continue");
  await enterReferralReason();
  await clickButton("Continue");
  expect(container.textContent).toContain("Information processing");
  await clickButton("Structure and review information");
  expect(previewManualReferral).toHaveBeenCalledTimes(1);
  expect(container.textContent).toContain("Not a Clinical Risk Score");
  expect(container.textContent).toContain("allergies — not documented in the submitted information");
  await clickButton("Continue to confirmation");
  expect(container.textContent).toContain("No referral has been saved yet");
  expect(createManualReferral).not.toHaveBeenCalled();
  const confirm = container.querySelector('input[type="checkbox"]');
  await act(async () => { confirm.click(); });
  await clickButton("Confirm and create referral");
  expect(createManualReferral).toHaveBeenCalledTimes(1);
  await unmount();
});

test("loads synthetic scenarios from the authorized backend catalog instead of frontend fixtures", async () => {
  listDemoScenarios.mockResolvedValue({ mode: "deterministic synthetic scenario", scenarios: [{ id: "missing-info", label: "Missing information" }] });
  await mount(); await clickButton("Synthetic demo scenario");
  await waitForText("Missing information");
  expect(listDemoScenarios).toHaveBeenCalledTimes(1);
  expect(container.textContent).toContain("Missing information");
  expect(container.textContent).toContain("No real patient information");
  await unmount();
});
