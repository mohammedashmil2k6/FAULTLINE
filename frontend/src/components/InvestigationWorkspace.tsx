import { useState } from "react";
import type { InvestigationDetail } from "../types";
import { verdictBadgeClass } from "./DashboardView";

type TabId = "timeline" | "hypotheses" | "trace" | "patches" | "report";

function renderDiff(diffText: string) {
  return diffText.split("\n").map((line, i) => {
    const cls = line.startsWith("+")
      ? "diff-add"
      : line.startsWith("-")
        ? "diff-del"
        : line.startsWith("@@")
          ? "diff-hunk"
          : "";
    return (
      <div key={i} className={cls}>
        {line}
      </div>
    );
  });
}

export function InvestigationWorkspace({ detail }: { detail: InvestigationDetail }) {
  const [tab, setTab] = useState<TabId>("timeline");
  const state = detail.state;
  const report = detail.report;
  const traceKeys = Object.keys(detail.traces);
  const [selectedExpId, setSelectedExpId] = useState<string>(traceKeys[0] ?? "");
  const activeTrace = detail.traces[selectedExpId] ?? (traceKeys[0] ? detail.traces[traceKeys[0]] : undefined);

  return (
    <div>
      <div className="card">
        <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
          <div>
            <h2 style={{ margin: "0 0 4px 0" }}>
              Investigation <span style={{ fontFamily: "var(--mono)" }}>{detail.investigation_id}</span>
            </h2>
            <div className="muted">{state?.bug_description ?? "Loading investigation..."}</div>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <span className="badge badge-info">status: {detail.status}</span>
            {state && <span className="badge">phase: {state.phase}</span>}
            {report && (
              <span className={verdictBadgeClass(report.verification_verdict)}>
                {report.verification_verdict}
              </span>
            )}
          </div>
        </div>
        {detail.error_message && (
          <div className="banner-err" style={{ marginTop: 12, marginBottom: 0 }}>
            {detail.error_message}
          </div>
        )}
      </div>

      <div className="tabs">
        {(["timeline", "hypotheses", "trace", "patches", "report"] as TabId[]).map((t) => (
          <button
            key={t}
            className={`nav-btn ${tab === t ? "active" : ""}`}
            onClick={() => setTab(t)}
          >
            {t.toUpperCase()}
          </button>
        ))}
      </div>

      {!state && <div className="card muted">Waiting for initial state...</div>}

      {state && tab === "timeline" && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Audit Timeline &amp; Experiments</h3>
          {state.audit_log.map((entry, idx) => (
            <div key={idx} style={{ padding: "6px 0", borderBottom: "1px solid var(--border)" }}>
              <span className="badge">{entry.phase}</span>{" "}
              <strong style={{ fontSize: 13 }}>{entry.action}</strong>{" "}
              <span className="muted">{entry.detail}</span>
            </div>
          ))}
          <h4 style={{ marginTop: 18 }}>Experiments ({state.experiments.length})</h4>
          {state.experiments.length === 0 ? (
            <p className="muted">No experiments executed yet.</p>
          ) : (
            state.experiments.map((exp) => (
              <div key={exp.experiment_id} className="card" style={{ background: "var(--bg)" }}>
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <strong>{exp.command_description}</strong>
                  <span className={exp.execution.exit_code === 0 ? "badge badge-ok" : "badge badge-err"}>
                    exit {exp.execution.exit_code} ({exp.execution.environment})
                  </span>
                </div>
                <div className="muted" style={{ marginTop: 4 }}>{exp.conclusion}</div>
              </div>
            ))
          )}
        </div>
      )}

      {state && tab === "hypotheses" && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Competing Hypotheses ({state.hypotheses.length})</h3>
          {state.hypotheses.length === 0 ? (
            <p className="muted">No hypotheses recorded yet.</p>
          ) : (
            state.hypotheses.map((h) => (
              <div key={h.hypothesis_id} className="card" style={{ background: "var(--bg)" }}>
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <strong>{h.description}</strong>
                  <span className="badge">{h.status} | conf {h.confidence}</span>
                </div>
                <div className="muted" style={{ marginTop: 6 }}>
                  Supporting evidence: {h.supporting_evidence_ids.length} | Contradicting:{" "}
                  {h.contradicting_evidence_ids.length}
                </div>
                {h.experiment_result && (
                  <div className="muted" style={{ marginTop: 4 }}>Result: {h.experiment_result}</div>
                )}
              </div>
            ))
          )}
        </div>
      )}

      {tab === "trace" && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Runtime Trace Viewer</h3>
          {traceKeys.length === 0 ? (
            <p className="muted">No runtime traces captured for this investigation.</p>
          ) : (
            <>
              <div className="form-row" style={{ maxWidth: 320 }}>
                <label>Experiment Trace</label>
                <select
                  className="select"
                  value={activeTrace ? (selectedExpId || traceKeys[0]) : ""}
                  onChange={(e) => setSelectedExpId(e.target.value)}
                >
                  {traceKeys.map((k) => (
                    <option key={k} value={k}>
                      {k}
                    </option>
                  ))}
                </select>
              </div>
              {activeTrace && (
                <>
                  <div className="muted" style={{ marginBottom: 8 }}>
                    Events captured: {activeTrace.events.length} / {activeTrace.total_events_seen}{" "}
                    (redactions: {activeTrace.redacted_keys_count}, truncated:{" "}
                    {String(activeTrace.truncated)})
                  </div>
                  <div className="code-block" style={{ maxHeight: 420, overflowY: "auto" }}>
                    {activeTrace.events.slice(0, 80).map((ev) => (
                      <div key={ev.seq}>
                        {"  ".repeat(Math.min(ev.depth, 6))}
                        [{ev.kind}] {ev.function_name} @ {ev.file_path}:{ev.line}
                        {ev.exception_type ? ` !! ${ev.exception_type}: ${ev.exception_message}` : ""}
                      </div>
                    ))}
                  </div>
                </>
              )}
            </>
          )}
        </div>
      )}

      {state && tab === "patches" && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Patch Review ({state.candidate_patches.length})</h3>
          {state.candidate_patches.length === 0 ? (
            <p className="muted">No candidate patches generated for this investigation.</p>
          ) : (
            state.candidate_patches.map((p) => (
              <div key={p.patch_id} className="card" style={{ background: "var(--bg)" }}>
                <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 8 }}>
                  <strong>{p.description}</strong>
                  {p.verification && (
                    <span className={verdictBadgeClass(p.verification.verdict)}>
                      {p.verification.verdict} (regressions: {p.verification.regression_count})
                    </span>
                  )}
                </div>
                <div className="code-block">{renderDiff(p.unified_diff)}</div>
              </div>
            ))
          )}
        </div>
      )}

      {tab === "report" && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Final Engineering Report</h3>
          {!report ? (
            <p className="muted">Report will appear once the investigation finishes.</p>
          ) : (
            <>
              <div className="form-row">
                <div className="muted">Root Cause (confidence: {report.confidence})</div>
                <div>{report.root_cause ?? "Inconclusive"}</div>
              </div>
              <div className="form-row">
                <div className="muted">Verification Verdict</div>
                <span className={verdictBadgeClass(report.verification_verdict)}>
                  {report.verification_verdict}
                </span>
              </div>
              {report.remaining_uncertainty.length > 0 && (
                <div className="form-row">
                  <div className="muted">Remaining Uncertainty</div>
                  <ul>
                    {report.remaining_uncertainty.map((u, idx) => (
                      <li key={idx}>{u}</li>
                    ))}
                  </ul>
                </div>
              )}
              <div className="form-row">
                <div className="muted">Recorded Evidence</div>
                <ul>
                  {report.evidence_summary.map((e, idx) => (
                    <li key={idx} style={{ fontSize: 13 }}>{e}</li>
                  ))}
                </ul>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
