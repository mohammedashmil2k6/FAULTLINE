import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { DashboardView } from "./components/DashboardView";
import { InvestigationWorkspace } from "./components/InvestigationWorkspace";
import { NewInvestigationView } from "./components/NewInvestigationView";
import { RepositoryExplorer } from "./components/RepositoryExplorer";
import type { DashboardOverview, HealthResponse, InvestigationDetail } from "./types";

type Screen = "dashboard" | "new" | "explorer" | "detail";

export function App() {
  const [screen, setScreen] = useState<Screen>("dashboard");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [dashboard, setDashboard] = useState<DashboardOverview | null>(null);
  const [loadingDash, setLoadingDash] = useState(false);
  const [dashError, setDashError] = useState<string | null>(null);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [detail, setDetail] = useState<InvestigationDetail | null>(null);

  const loadDashboard = useCallback(async () => {
    setLoadingDash(true);
    setDashError(null);
    try {
      const [h, d] = await Promise.all([api.health(), api.dashboard()]);
      setHealth(h);
      setDashboard(d);
    } catch (err) {
      setDashError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoadingDash(false);
    }
  }, []);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  useEffect(() => {
    if (!activeId || screen !== "detail") return;
    let cancelled = false;
    let timer: number | undefined;

    async function poll() {
      if (!activeId || cancelled) return;
      try {
        const res = await api.getInvestigation(activeId);
        if (!cancelled) {
          setDetail(res);
          if (res.status === "queued" || res.status === "running") {
            timer = window.setTimeout(poll, 1200);
          }
        }
      } catch {
        // surfaced in detail view if unreachable
      }
    }

    void poll();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [activeId, screen]);

  function openInvestigation(id: string) {
    setActiveId(id);
    setDetail(null);
    setScreen("detail");
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          FAULTLINE
          <span className="brand-sub">Autonomous Debug Engineer</span>
        </div>
        <button
          className={`nav-btn ${screen === "dashboard" ? "active" : ""}`}
          onClick={() => {
            setScreen("dashboard");
            void loadDashboard();
          }}
        >
          Dashboard
        </button>
        <button
          className={`nav-btn ${screen === "new" ? "active" : ""}`}
          onClick={() => setScreen("new")}
        >
          New Investigation
        </button>
        <button
          className={`nav-btn ${screen === "explorer" ? "active" : ""}`}
          onClick={() => setScreen("explorer")}
        >
          Repository Explorer
        </button>
        {activeId && (
          <button
            className={`nav-btn ${screen === "detail" ? "active" : ""}`}
            onClick={() => setScreen("detail")}
          >
            Active Case ({activeId})
          </button>
        )}
        <div style={{ marginTop: "auto", padding: "8px", fontSize: 11 }} className="muted">
          Docker: {health ? (health.docker_available ? "ready" : "unavailable") : "..."}
          <br />
          Provider: {health?.default_provider ?? "..."}
        </div>
      </aside>

      <main className="main-area">
        {screen === "dashboard" && (
          <DashboardView
            dashboard={dashboard}
            loading={loadingDash}
            error={dashError}
            onRefresh={() => void loadDashboard()}
            onSelectInvestigation={openInvestigation}
            onNewInvestigation={() => setScreen("new")}
          />
        )}
        {screen === "new" && (
          <NewInvestigationView
            dockerAvailable={health?.docker_available ?? false}
            onStarted={openInvestigation}
          />
        )}
        {screen === "explorer" && <RepositoryExplorer />}
        {screen === "detail" && detail && <InvestigationWorkspace detail={detail} />}
        {screen === "detail" && !detail && (
          <div className="card muted">Loading investigation {activeId}...</div>
        )}
      </main>
    </div>
  );
}
