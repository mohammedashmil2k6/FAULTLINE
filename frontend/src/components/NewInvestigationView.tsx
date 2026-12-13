import { useState, type FormEvent } from "react";
import { api } from "../api";

interface Props {
  dockerAvailable: boolean;
  onStarted: (investigationId: string) => void;
}

export function NewInvestigationView({ dockerAvailable, onStarted }: Props) {
  const [repoPath, setRepoPath] = useState("");
  const [bugDescription, setBugDescription] = useState("");
  const [initialError, setInitialError] = useState("");
  const [provider, setProvider] = useState<"deterministic" | "ollama" | "llamacpp">("deterministic");
  const [modelName, setModelName] = useState("");
  const [attemptRepair, setAttemptRepair] = useState(false);
  const [allowHostFallback, setAllowHostFallback] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await api.startInvestigation({
        repo_path: repoPath.trim(),
        bug_description: bugDescription.trim(),
        initial_error: initialError.trim() || null,
        provider,
        model_name: modelName.trim() || null,
        attempt_repair: attemptRepair,
        allow_host_fallback: allowHostFallback,
      });
      onStarted(res.investigation_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="card" style={{ maxWidth: 760 }}>
      <h2 style={{ marginTop: 0 }}>New Investigation</h2>
      {!dockerAvailable && (
        <div className="banner-warn">
          Docker daemon is not reachable. Execution requires either starting Docker or explicitly
          enabling untrusted host fallback below.
        </div>
      )}
      {error && <div className="banner-err">{error}</div>}
      <form onSubmit={handleSubmit}>
        <div className="form-row">
          <label>Local Python Repository Path</label>
          <input
            className="input"
            value={repoPath}
            onChange={(e) => setRepoPath(e.target.value)}
            placeholder="C:\path\to\python-repo"
            required
          />
        </div>
        <div className="form-row">
          <label>Bug Description</label>
          <textarea
            className="textarea"
            value={bugDescription}
            onChange={(e) => setBugDescription(e.target.value)}
            placeholder="Describe the observed defect or failing behavior..."
            required
          />
        </div>
        <div className="form-row">
          <label>Optional Error Message / Stack Trace</label>
          <textarea
            className="textarea"
            style={{ minHeight: 64 }}
            value={initialError}
            onChange={(e) => setInitialError(e.target.value)}
            placeholder="AssertionError: ..."
          />
        </div>
        <div className="grid-4" style={{ gridTemplateColumns: "1fr 1fr" }}>
          <div className="form-row">
            <label>Inference Provider</label>
            <select
              className="select"
              value={provider}
              onChange={(e) =>
                setProvider(e.target.value as "deterministic" | "ollama" | "llamacpp")
              }
            >
              <option value="deterministic">deterministic (No LLM)</option>
              <option value="ollama">ollama (Local CPU)</option>
              <option value="llamacpp">llamacpp (Local Server)</option>
            </select>
          </div>
          <div className="form-row">
            <label>Model Name Override (optional)</label>
            <input
              className="input"
              value={modelName}
              onChange={(e) => setModelName(e.target.value)}
              placeholder="qwen2.5-coder:3b-instruct-q4_K_M"
            />
          </div>
        </div>
        <div className="form-row">
          <label style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--text)" }}>
            <input
              type="checkbox"
              checked={attemptRepair}
              onChange={(e) => setAttemptRepair(e.target.checked)}
            />
            Attempt candidate patch generation and independent verification
          </label>
        </div>
        <div className="form-row">
          <label style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--text)" }}>
            <input
              type="checkbox"
              checked={allowHostFallback}
              onChange={(e) => setAllowHostFallback(e.target.checked)}
            />
            Allow untrusted host subprocess fallback when Docker is unavailable
          </label>
        </div>
        <button className="btn" type="submit" disabled={submitting}>
          {submitting ? "Starting..." : "Start Investigation"}
        </button>
      </form>
    </div>
  );
}
