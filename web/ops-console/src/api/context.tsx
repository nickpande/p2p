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
} from "../api/client";

interface ApiContextValue {
  creds: Credentials;
  client: ApiClient;
  connected: boolean | null; // null = checking
  setCreds: (c: Credentials) => void;
  refresh: () => void;
}

export const ApiContext = createContext<ApiContextValue | null>(null);

export function ApiProvider({ children }: { children: React.ReactNode }) {
  const [creds, setCredsState] = useState<Credentials>(loadCredentials);
  const [connected, setConnected] = useState<boolean | null>(null);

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

  useEffect(() => {
    checkHealth();
  }, [checkHealth]);

  const setCreds = useCallback(
    (c: Credentials) => {
      saveCredentials(c);
      setCredsState(c);
    },
    []
  );

  return (
    <ApiContext.Provider value={{ creds, client, connected, setCreds, refresh: checkHealth }}>
      {children}
    </ApiContext.Provider>
  );
}

export function useApi(): ApiContextValue {
  const ctx = useContext(ApiContext);
  if (!ctx) throw new Error("useApi must be used inside <ApiProvider>");
  return ctx;
}
