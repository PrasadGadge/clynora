import { classifySignInFailure, consumeSessionExpiredNotice, SESSION_EXPIRED_KEY } from "./welcomeState";

function makeStorage(initial = {}) {
  const values = new Map(Object.entries(initial));
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, String(value)),
    removeItem: (key) => values.delete(key),
  };
}

test("distinguishes unavailable service, login credentials, session verification, and service errors", () => {
  expect(classifySignInFailure(new Error("offline"))).toBe("unavailable");
  expect(classifySignInFailure({ response: { status: 401 }, config: { url: "/api/auth/login" } })).toBe("credentials");
  expect(classifySignInFailure({ response: { status: 401 }, config: { url: "/api/auth/me" } })).toBe("session");
  expect(classifySignInFailure({ response: { status: 503 } })).toBe("service");
});

test("consumes a session-expired notice once without changing session credentials", () => {
  const storage = makeStorage({ [SESSION_EXPIRED_KEY]: "true", clinbridge_token: "retained-for-this-test" });

  expect(consumeSessionExpiredNotice(storage)).toBe("Your session expired. Sign in again to continue.");
  expect(consumeSessionExpiredNotice(storage)).toBe("");
  expect(storage.getItem("clinbridge_token")).toBe("retained-for-this-test");
});
