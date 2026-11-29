import React, { useState } from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiProvider } from "./api/context";
import { ThemeProvider } from "./lib/theme";
import { Layout } from "./components/Layout";
import { OverviewPage } from "./components/overview/OverviewPage";
import { ProvidersPage } from "./components/providers/ProvidersPage";
import { PlaygroundPage } from "./components/playground/PlaygroundPage";
import { ReportPage } from "./components/report/ReportPage";
import { SettingsPage } from "./components/settings/SettingsPage";
import "./index.css";

const qc = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 3000,
    },
  },
});

type Page = "overview" | "providers" | "playground" | "report" | "settings";

function App() {
  const [page, setPage] = useState<Page>("overview");

  const content: Record<Page, React.ReactNode> = {
    overview: <OverviewPage />,
    providers: <ProvidersPage />,
    playground: <PlaygroundPage />,
    report: <ReportPage />,
    settings: <SettingsPage />,
  };

  return (
    <Layout page={page} onNavigate={setPage}>
      {content[page]}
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
