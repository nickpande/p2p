import React, { useState } from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiProvider, useApi } from "./api/context";
import { ThemeProvider } from "./lib/theme";
import { Layout, RoleMode } from "./components/Layout";
import { OverviewPage } from "./components/overview/OverviewPage";
import { ProvidersPage } from "./components/providers/ProvidersPage";
import { PlaygroundPage } from "./components/playground/PlaygroundPage";
import { ReportPage } from "./components/report/ReportPage";
import { SettingsPage } from "./components/settings/SettingsPage";
import { ProviderAuthPage } from "./components/provider/ProviderAuthPage";
import { ProviderDevicesPage } from "./components/provider/ProviderDevicesPage";
import { AddDeviceWizard } from "./components/provider/AddDeviceWizard";
import "./index.css";

const qc = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 3000,
    },
  },
});

function App() {
  const { user, userLoading } = useApi();

  // Route state
  const [role, setRole] = useState<RoleMode>(() => {
    // If user is accessing from /provider path, default to provider
    if (typeof window !== "undefined" && window.location.pathname.startsWith("/provider")) {
      return "provider";
    }
    return "admin";
  });

  const [adminPage, setAdminPage] = useState<string>("overview");
  const [providerPage, setProviderPage] = useState<string>("devices");

  // Admin content mapping
  const adminContent: Record<string, React.ReactNode> = {
    overview: <OverviewPage />,
    providers: <ProvidersPage />,
    playground: <PlaygroundPage />,
    report: <ReportPage />,
    settings: <SettingsPage />,
  };

  // Provider View Router
  let providerContent: React.ReactNode;
  if (!user && !userLoading) {
    providerContent = (
      <ProviderAuthPage
        onSuccess={() => setProviderPage("devices")}
        onGoToOps={() => setRole("admin")}
      />
    );
  } else if (user?.status === "pending") {
    providerContent = (
      <div className="max-w-md mx-auto my-16 p-8 text-center bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800 rounded-2xl space-y-4">
        <div className="w-12 h-12 rounded-full bg-amber-50 dark:bg-amber-950/40 text-amber-600 flex items-center justify-center mx-auto text-xl font-bold">
          ⏳
        </div>
        <h2 className="text-base font-bold text-zinc-900 dark:text-zinc-100">
          Account Pending Approval
        </h2>
        <p className="text-xs text-zinc-500">
          Your provider account ({user.email}) has been created and is waiting for operator review.
          Once approved, you will be able to onboard your compute devices.
        </p>
      </div>
    );
  } else if (providerPage === "playground") {
    providerContent = <PlaygroundPage />;
  } else if (providerPage === "settings") {
    providerContent = <SettingsPage />;
  } else if (providerPage === "add-device") {
    providerContent = (
      <AddDeviceWizard
        onDone={() => setProviderPage("devices")}
        onCancel={() => setProviderPage("devices")}
      />
    );
  } else {
    providerContent = (
      <ProviderDevicesPage onAddDevice={() => setProviderPage("add-device")} />
    );
  }

  // If not logged in, render unified auth screen
  if (!user && !userLoading) {
    return (
      <ProviderAuthPage
        onSuccess={() => {
          setProviderPage("devices");
        }}
        onGoToOps={() => setRole("admin")}
      />
    );
  }

  const effectiveRole: "admin" | "provider" =
    user?.role === "operator" ? role : "provider";

  return (
    <Layout
      role={effectiveRole}
      page={effectiveRole === "admin" ? adminPage : providerPage}
      onNavigate={(p) => (effectiveRole === "admin" ? setAdminPage(p) : setProviderPage(p))}
      onSwitchRole={(r) => {
        if (r === "admin" && user?.role !== "operator") return;
        setRole(r);
      }}
    >
      {effectiveRole === "admin" ? adminContent[adminPage] : providerContent}
    </Layout>
  );
}

const el = document.getElementById("root")!;
ReactDOM.createRoot(el).render(
  <React.StrictMode>
    <ThemeProvider>
      <QueryClientProvider client={qc}>
        <ApiProvider>
          <App />
        </ApiProvider>
      </QueryClientProvider>
    </ThemeProvider>
  </React.StrictMode>
);
