import type { DashboardOverview, RepairVerdict } from "../types";

interface Props {
  dashboard: DashboardOverview | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onSelectInvestigation: (id: string) => void;
  onNewInvestigation: () => void;
}

export function verdictBadgeClass(verdict: RepairVerdict): string {
  if (verdict === "verified_repair") return "badge badge-ok";
  if (verdict === "partially_verified_repair") return "badge badge-warn";
  if (verdict === "rejected_repair") return "badge badge-err";
  return "badge badge-info";
}

export function DashboardView({
  dashboard,
  loading,
  error,
  onRefresh,
  onSelectInvestigation,
  onNewInvestigation,
}: Props) {
  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
        <h2 style={{ margin: 0 }}>Dashboard</h2>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn btn-secondary" onClick={onRefresh} disabled={loading}>
            {loading ? "Refreshing..." : "Refresh"}
          </button>
          <button className="btn" onClick={onNewInvestigation}>
            New Investigation
          </button>
        </div>
      </div>

      {error && <div className="banner-err">{error}</div>}

      {dashboard && (
        <>
          <div className="grid-4">
            <div className="card">
              <div className="muted">Total Investigations</div>
              <div className="metric-val">{dashboard.total_investigations}</div>
            </div>
            <div className="card">
              <div className="muted">Verified Repairs</div>
              <div className="metric-val" style={{ color: "var(--green)" }}>
                {dashboard.verified_repairs}
              </div>
            </div>
            <div className="card">
              <div className="muted">Inconclusive / Rejected</div>
              <div className="metric-val" style={{ color: "var(--amber)" }}>
                {dashboard.inconclusive_or_rejected}
              </div>
            </div>
            <div className="card">
              <div className="muted">Active Jobs</div>
              <div className="metric-val">{dashboard.active_jobs}</div>
            </div>
          </div>

          <div className="card">
            <h3 style={{ marginTop: 0 }}>Recent Investigations</h3>
            {dashboard.recent.length === 0 ? (
              <p className="muted">
                No investigations recorded yet. Start one from &ldquo;New Investigation&rdquo;.
              </p>
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Bug Description</th>
                    <th>Repository</th>
                    <th>Experiments</th>
                    <th>Verdict</th>
                  </tr>
                </thead>
                <tbody>
                  {dashboard.recent.map((row) => (
                    <tr
                      key={row.investigation_id}
                      style={{ cursor: "pointer" }}
                      onClick={() => onSelectInvestigation(row.investigation_id)}
                    >
                      <td style={{ fontFamily: "var(--mono)" }}>{row.investigation_id}</td>
                      <td>{row.bug_description}</td>
                      <td className="muted" style={{ fontFamily: "var(--mono)" }}>
                        {row.repository_path}
                      </td>
                      <td>{row.experiments_count}</td>
                      <td>
                        <span className={verdictBadgeClass(row.verification_verdict)}>
                          {row.verification_verdict}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}
    </div>
  );
}
