"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { getMe, login as loginApi, logout as logoutApi, register as registerApi } from "@/lib/api/auth";
import { getAccessToken, getRefreshToken } from "@/lib/api/tokens";
import type { LoginRequest, RegisterRequest, UserMe } from "@/lib/api/types";

export type SessionStatus = "loading" | "authenticated" | "unauthenticated";

interface SessionContextValue {
  user: UserMe | null;
  status: SessionStatus;
  login: (payload: LoginRequest) => Promise<UserMe>;
  register: (payload: RegisterRequest) => Promise<UserMe>;
  logout: () => Promise<void>;
  refreshSession: () => Promise<UserMe | null>;
}

const SessionContext = createContext<SessionContextValue | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserMe | null>(null);
  const [status, setStatus] = useState<SessionStatus>("loading");

  const refreshSession = useCallback(async (): Promise<UserMe | null> => {
    const hasToken = Boolean(getAccessToken() || getRefreshToken());
    if (!hasToken) {
      setUser(null);
      setStatus("unauthenticated");
      return null;
    }
    try {
      const me = await getMe();
      setUser(me);
      setStatus("authenticated");
      return me;
    } catch {
      setUser(null);
      setStatus("unauthenticated");
      return null;
    }
  }, []);

  useEffect(() => {
    void refreshSession();
  }, [refreshSession]);

  const login = useCallback(async (payload: LoginRequest): Promise<UserMe> => {
    const res = await loginApi(payload);
    setUser(res.user);
    setStatus("authenticated");
    return res.user;
  }, []);

  const register = useCallback(async (payload: RegisterRequest): Promise<UserMe> => {
    const res = await registerApi(payload);
    setUser(res.user);
    setStatus("authenticated");
    return res.user;
  }, []);

  const logout = useCallback(async (): Promise<void> => {
    await logoutApi();
    setUser(null);
    setStatus("unauthenticated");
  }, []);

  return (
    <SessionContext.Provider value={{ user, status, login, register, logout, refreshSession }}>
      {children}
    </SessionContext.Provider>
  );
}

export function useSession(): SessionContextValue {
  const ctx = useContext(SessionContext);
  if (!ctx) {
    throw new Error("useSession must be used inside a SessionProvider.");
  }
  return ctx;
}
