import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import {
  ApiClient,
  buildClient,
  Credentials,
  loadCredentials,
  saveCredentials,
  UserAccount,
} from "../api/client";

interface ApiContextValue {
  creds: Credentials;
  client: ApiClient;
  connected: boolean | null; // null = checking
  user: UserAccount | null;
  userLoading: boolean;
  setUser: (u: UserAccount | null) => void;
  setCreds: (c: Credentials) => void;
  refresh: () => void;
  refreshUser: () => Promise<void>;
}

export const ApiContext = createContext<ApiContextValue | null>(null);

export function ApiProvider({ children }: { children: React.ReactNode }) {
  const [creds, setCredsState] = useState<Credentials>(loadCredentials);
  const [connected, setConnected] = useState<boolean | null>(null);
  const [user, setUser] = useState<UserAccount | null>(null);
  const [userLoading, setUserLoading] = useState<boolean>(true);

  const client = useMemo(() => buildClient(creds), [creds]);

  const checkHealth = useCallback(() => {
    if (!creds.baseUrl) {
      setConnected(false);
      return;
    }
    setConnected(null);
    client
      .healthz()
      .then(() => setConnected(true))
      .catch(() => setConnected(false));
  }, [client, creds.baseUrl]);

  const refreshUser = useCallback(async () => {
    try {
      setUserLoading(true);
      const u = await client.me();
      setUser(u);
    } catch {
      setUser(null);
    } finally {
      setUserLoading(false);
    }
  }, [client]);

  useEffect(() => {
    checkHealth();
  }, [checkHealth]);

  useEffect(() => {
    refreshUser();
  }, [refreshUser]);

  const setCreds = useCallback(
    (c: Credentials) => {
      saveCredentials(c);
      setCredsState(c);
    },
    []
  );

  const refresh = useCallback(() => {
    checkHealth();
    refreshUser();
  }, [checkHealth, refreshUser]);

  return (
    <ApiContext.Provider
      value={{
        creds,
        client,
        connected,
        user,
        userLoading,
        setUser,
        setCreds,
        refresh,
        refreshUser,
      }}
    >
      {children}
    </ApiContext.Provider>
  );
}

export function useApi(): ApiContextValue {
  const ctx = useContext(ApiContext);
  if (!ctx) throw new Error("useApi must be used inside ApiProvider");
  return ctx;
}
