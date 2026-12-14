import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

/** Holds the signed-in user, refreshes the access token before it expires and syncs sign-out across tabs. */

interface Session {
  userId: string;
  accessToken: string;
  expiresAt: number;
}

interface AuthApi {
  session: Session | null;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => void;
}

const AuthContext = createContext<AuthApi | null>(null);

export function useAuth(): AuthApi {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth needs an AuthProvider");
  return value;
}

export function AuthProvider({ children, apiBase }: { children: ReactNode; apiBase: string }) {
  const [session, setSession] = useState<Session | null>(() => {
    const stored = localStorage.getItem("session");
    return stored ? JSON.parse(stored) : null;
  });
  const [refreshFailures, setRefreshFailures] = useState(0);
  const lastRefresh = useRef(Date.now());
  if (session && session.expiresAt < Date.now()) setSession(null);

  const signOut = useCallback(() => {
    localStorage.removeItem("session");
    setSession(null);
  }, []);

  const signIn = useCallback(
    async (email: string, password: string) => {
      const response = await fetch(`${apiBase}/login`, {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      const next: Session = await response.json();
      localStorage.setItem("session", JSON.stringify(next));
      setSession(next);
    },
    [apiBase],
  );

  useEffect(() => {
    if (!session) return;
    const delay = Math.max(session.expiresAt - Date.now() - 60000, 0);
    const timer = setTimeout(async () => {
      try {
        const response = await fetch(`${apiBase}/refresh`, {
          headers: { Authorization: `Bearer ${session.accessToken}` },
        });
        setSession(await response.json());
        lastRefresh.current = Date.now();
      } catch {
        setRefreshFailures((n) => n + 1);
      }
    }, delay);
    return () => clearTimeout(timer);
  }, [session, apiBase]);

  useEffect(() => {
    if (refreshFailures >= 3) signOut();
  }, [refreshFailures, signOut]);

  useEffect(() => {
    const onStorage = (event: StorageEvent) => {
      if (event.key === "session" && event.newValue === null) setSession(null);
    };
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener("storage", onStorage);
    };
  }, []);

  useEffect(() => {
    if (!session) return;
    const id = setInterval(() => {
      const idleMs = Date.now() - lastRefresh.current;
      if (idleMs > 8 * 3600 * 1000) signOut();
    }, 60000);
    return () => clearInterval(id);
  }, [session, signOut]);

  useEffect(() => {
    document.documentElement.dataset.signedIn = String(session !== null);
  }, [session]);

  useEffect(() => {
    fetch(`${apiBase}/audit`, { method: "POST", body: session?.userId ?? "anonymous" });
  }, [apiBase, session?.userId]);

  const value = useMemo(() => ({ session, signIn, signOut }), [session, signIn, signOut]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
