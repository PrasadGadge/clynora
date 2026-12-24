import { SESSION_EXPIRED_KEY } from "./sessionStorageKeys";
export { SESSION_EXPIRED_KEY };

export function consumeSessionExpiredNotice(storage = window.sessionStorage) {
  const expired = storage.getItem(SESSION_EXPIRED_KEY) === "true";
  if (expired) storage.removeItem(SESSION_EXPIRED_KEY);
  return expired ? "Your session expired. Sign in again to continue." : "";
}

export function classifySignInFailure(error) {
  if (!error?.response) return "unavailable";
  if (error.response.status === 401) {
    const endpoint = error.config?.url || "";
    if (endpoint.endsWith("/auth/login")) return "credentials";
    if (endpoint.endsWith("/auth/me")) return "session";
  }
  return "service";
}
