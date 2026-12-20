"use client";

import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { clearToken, getToken, logoutRequest, setToken, setUnauthorizedHandler } from "./api";

interface Auth {
  /** False until the saved login has been read, so pages do not flash the login screen. */
  ready: boolean;
  loggedIn: boolean;
  signIn: (token: string) => void;
  signOut: () => Promise<void>;
}

const Context = createContext<Auth | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [ready, setReady] = useState(false);
  const [loggedIn, setLoggedIn] = useState(false);

  useEffect(() => {
    setLoggedIn(getToken() !== null);
    setReady(true);
  }, []);

  // The server said the login is no longer valid: forget it and go to the login page.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      clearToken();
      setLoggedIn(false);
      router.replace("/login");
    });
    return () => setUnauthorizedHandler(null);
  }, [router]);

  const signIn = useCallback((token: string) => {
    setToken(token);
    setLoggedIn(true);
  }, []);

  const signOut = useCallback(async () => {
    try {
      await logoutRequest(); // revokes the token on the server; fine if it fails
    } catch {
      /* the token is forgotten here either way */
    }
    clearToken();
    setLoggedIn(false);
    router.replace("/");
  }, [router]);

  const value = useMemo(() => ({ ready, loggedIn, signIn, signOut }), [ready, loggedIn, signIn, signOut]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useAuth(): Auth {
  const value = useContext(Context);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}

/** For pages that need a login: sends visitors without one to /login. */
export function useRequireLogin(): boolean {
  const { ready, loggedIn } = useAuth();
  const router = useRouter();
  useEffect(() => {
    if (ready && !loggedIn) router.replace("/login");
  }, [ready, loggedIn, router]);
  return ready && loggedIn;
}
