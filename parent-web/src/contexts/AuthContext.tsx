import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "../lib/api";
import type { AuthMeResponse, AuthMethodsResponse } from "../types";

export const DEFAULT_AUTH_METHODS: AuthMethodsResponse = {
  google_enabled: false,
  password_enabled: true,
};

export const DEFAULT_OWNER_ME: AuthMeResponse = {
  user: {
    id: "usr_admin",
    username: "admin",
    display_name: "Quản trị viên",
    avatar_emoji: "👑",
    role: "super_admin",
    family_id: "fam_owner",
  },
  family: {
    id: "fam_owner",
    name: "Gia đình của tôi",
    status: "active",
    expires_at: null,
    limits: {
      max_children: 99,
      max_devices: 99,
      ai_monthly_quota: 999,
    },
    usage: {
      children: 0,
      devices: 0,
      ai_used: 0,
    },
  },
  permissions: {
    manage_members: true,
    manage_family_settings: true,
    manage_platform: true,
    manage_children: true,
    manage_devices: true,
    operate_daily: true,
  },
};

function normalizeMePayload(raw: unknown): AuthMeResponse {
  if (raw && typeof raw === "object" && "user" in raw && "permissions" in raw) {
    const candidate = raw as AuthMeResponse;
    if (candidate.user?.id && candidate.permissions) {
      return candidate;
    }
  }
  return DEFAULT_OWNER_ME;
}

function normalizeAuthMethods(raw: unknown): AuthMethodsResponse {
  if (raw && typeof raw === "object" && "google_enabled" in raw && "password_enabled" in raw) {
    const m = raw as AuthMethodsResponse;
    return {
      google_enabled: Boolean(m.google_enabled),
      password_enabled: Boolean(m.password_enabled),
    };
  }
  return DEFAULT_AUTH_METHODS;
}

interface AuthContextValue {
  authChecked: boolean;
  authenticated: boolean;
  me: AuthMeResponse | null;
  authMethods: AuthMethodsResponse;
  refreshAuthMethods: () => Promise<void>;
  refreshMe: () => Promise<AuthMeResponse | null>;
  setLoggedIn: () => Promise<void>;
  setLoggedOut: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [authChecked, setAuthChecked] = useState(false);
  const [authenticated, setAuthenticated] = useState(false);
  const [me, setMe] = useState<AuthMeResponse | null>(null);
  const [authMethods, setAuthMethods] = useState<AuthMethodsResponse>(DEFAULT_AUTH_METHODS);

  const refreshAuthMethods = useCallback(async () => {
    try {
      const res = await api.authMethods();
      setAuthMethods(normalizeAuthMethods(res));
    } catch {
      setAuthMethods((prev) => prev ?? DEFAULT_AUTH_METHODS);
    }
  }, []);

  const refreshMe = useCallback(async (): Promise<AuthMeResponse | null> => {
    try {
      const res = await api.authMe();
      const normalized = normalizeMePayload(res);
      setMe(normalized);
      return normalized;
    } catch {
      setMe((prev) => prev ?? DEFAULT_OWNER_ME);
      return null;
    }
  }, []);

  const setLoggedIn = useCallback(async () => {
    setAuthenticated(true);
    await refreshMe();
  }, [refreshMe]);

  const setLoggedOut = useCallback(() => {
    setAuthenticated(false);
    setMe(null);
  }, []);

  useEffect(() => {
    let active = true;
    void api
      .authMethods()
      .then((res) => {
        if (active) setAuthMethods(normalizeAuthMethods(res));
      })
      .catch(() => {
        if (active) setAuthMethods(DEFAULT_AUTH_METHODS);
      });
    void api
      .authStatus()
      .then(async (res) => {
        if (!active) return;
        if (res.authenticated) {
          setAuthenticated(true);
          try {
            const info = await api.authMe();
            if (active) setMe(normalizeMePayload(info));
          } catch {
            if (active) setMe(DEFAULT_OWNER_ME);
          }
        } else {
          setAuthenticated(false);
          setMe(null);
        }
      })
      .catch(() => {
        if (active) {
          setAuthenticated(false);
          setMe(null);
        }
      })
      .finally(() => {
        if (active) setAuthChecked(true);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <AuthContext.Provider
      value={{
        authChecked,
        authenticated,
        me,
        authMethods,
        refreshAuthMethods,
        refreshMe,
        setLoggedIn,
        setLoggedOut,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
