import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { AuthProvider, useAuth } from "./AuthContext";
import { getCurrentUser, getErrorMessage, login } from "../lib/api";

jest.mock("../lib/api", () => ({
  getCurrentUser: jest.fn(),
  getErrorMessage: jest.fn((error) => error?.message || "Session request failed"),
  login: jest.fn(),
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let root;
let container;
let currentAuth;

function AuthProbe() {
  currentAuth = useAuth();
  return <div data-testid="auth-status">{currentAuth.status}</div>;
}

async function mountProvider() {
  await act(async () => {
    root.render(<AuthProvider><AuthProbe /></AuthProvider>);
    await Promise.resolve();
  });
}

beforeEach(() => {
  localStorage.clear();
  getCurrentUser.mockReset();
  getErrorMessage.mockReset();
  getErrorMessage.mockImplementation((error) => error?.message || "Session request failed");
  login.mockReset();
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  currentAuth = null;
});

afterEach(async () => {
  await act(async () => root.unmount());
  container.remove();
});

test("verifies a persisted session with the current-user API before exposing authenticated state", async () => {
  localStorage.setItem("clinbridge_token", "persisted-token");
  getCurrentUser.mockResolvedValue({ username: "dr.rao", role: "receiving_clinician", full_name: "Dr Rao" });

  await mountProvider();

  expect(getCurrentUser).toHaveBeenCalledTimes(1);
  expect(currentAuth.status).toBe("authenticated");
  expect(currentAuth.user).toEqual({ username: "dr.rao", role: "receiving_clinician", fullName: "Dr Rao" });
  expect(localStorage.getItem("clinbridge_role")).toBe("receiving_clinician");
});

test("clears a persisted session rejected by the server", async () => {
  localStorage.setItem("clinbridge_token", "expired-token");
  getCurrentUser.mockRejectedValue({ response: { status: 401 } });

  await mountProvider();

  expect(currentAuth.status).toBe("unauthenticated");
  expect(currentAuth.user).toBeNull();
  expect(localStorage.getItem("clinbridge_token")).toBeNull();
});

test("keeps an unverifiable session recoverable when the server cannot be reached", async () => {
  localStorage.setItem("clinbridge_token", "persisted-token");
  getCurrentUser.mockRejectedValue(new Error("Network unavailable"));

  await mountProvider();

  expect(currentAuth.status).toBe("error");
  expect(currentAuth.sessionError).toBe("Network unavailable");
  expect(localStorage.getItem("clinbridge_token")).toBe("persisted-token");
});

test("sign in stores a token only after login, then establishes identity from the verified session", async () => {
  login.mockResolvedValue({ token: "new-token", username: "admin", role: "admin", full_name: "System Admin" });
  getCurrentUser.mockResolvedValue({ username: "admin", role: "admin", full_name: "System Admin" });
  await mountProvider();

  await act(async () => currentAuth.signIn("admin", "password"));

  expect(login).toHaveBeenCalledWith("admin", "password");
  expect(getCurrentUser).toHaveBeenCalledTimes(1);
  expect(localStorage.getItem("clinbridge_token")).toBe("new-token");
  expect(currentAuth.status).toBe("authenticated");
  expect(currentAuth.user.role).toBe("admin");
});
