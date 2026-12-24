import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { getCurrentUser, getErrorMessage, login } from "../lib/api";
import { isValidRole } from "../constants/roles";

const AuthContext = createContext(null);
const TOKEN_KEY = "clinbridge_token";

function normalizeUser(user) {
  if (!user || !isValidRole(user.role) || !user.username) {
    throw new Error("The server returned an invalid user session.");
  }
  return {
    username: user.username,
    role: user.role,
    fullName: user.full_name || user.username,
  };
}

function clearStoredSession() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem("clinbridge_role");
  localStorage.removeItem("clinbridge_username");
}

function storeUser(user) {
  localStorage.setItem("clinbridge_role", user.role);
  localStorage.setItem("clinbridge_username", user.username);
}

export function AuthProvider({ children }) {
  const [status, setStatus] = useState(() =>
    localStorage.getItem(TOKEN_KEY) ? "loading" : "unauthenticated"
  );
  const [user, setUser] = useState(null);
  const [sessionError, setSessionError] = useState("");

  const bootstrap = useCallback(async () => {
    if (!localStorage.getItem(TOKEN_KEY)) {
      clearStoredSession();
      setUser(null);
      setStatus("unauthenticated");
      setSessionError("");
      return;
    }
    setStatus("loading");
    setSessionError("");
    try {
      const verifiedUser = normalizeUser(await getCurrentUser());
      storeUser(verifiedUser);
      setUser(verifiedUser);
      setStatus("authenticated");
    } catch (error) {
      if (error?.response?.status === 401) {
        clearStoredSession();
        setUser(null);
        setStatus("unauthenticated");
      } else {
        setSessionError(getErrorMessage(error, "Unable to verify your session.") || "Unable to verify your session.");
        setStatus("error");
      }
    }
  }, []);

  useEffect(() => {
    bootstrap();
  }, [bootstrap]);

  const signIn = useCallback(async (username, password) => {
    const credentials = await login(username, password);
    if (!credentials?.token) throw new Error("The server did not return a session token.");
    localStorage.setItem(TOKEN_KEY, credentials.token);
    try {
      const verifiedUser = normalizeUser(await getCurrentUser());
      storeUser(verifiedUser);
      setUser(verifiedUser);
      setStatus("authenticated");
      setSessionError("");
      return verifiedUser;
    } catch (error) {
      clearStoredSession();
      setUser(null);
      setStatus("unauthenticated");
      throw error;
    }
  }, []);

  const signOut = useCallback(() => {
    clearStoredSession();
    setUser(null);
    setSessionError("");
    setStatus("unauthenticated");
  }, []);

  const value = useMemo(() => ({
    status,
    user,
    sessionError,
    signIn,
    signOut,
    retrySession: bootstrap,
  }), [status, user, sessionError, signIn, signOut, bootstrap]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider.");
  return value;
}
