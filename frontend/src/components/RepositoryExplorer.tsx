import { useState } from "react";
import { api } from "../api";
import type { RepoAnalysis } from "../types";

export function RepositoryExplorer() {
  const [repoPath, setRepoPath] = useState("");
  const [query, setQuery] = useState("");
  const [analysis, setAnalysis] = useState<RepoAnalysis | null>(null);
  const [selectedFile, setSelectedFile] = useState<string | null>(null);
  const [fileContent, setFileContent] = useState<string>("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleAnalyze() {
    setError(null);
    setLoading(true);
    try {
      const res = await api.analyzeRepo(repoPath.trim(), query.trim() || undefined);
      setAnalysis(res.analysis);
      setSelectedFile(null);
      setFileContent("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  async function handleSelectFile(relPath: string) {
    setSelectedFile(relPath);
    try {
      const res = await api.readFile(repoPath.trim(), relPath);
      setFileContent(res.content);
    } catch (err) {
      setFileContent(err instanceof Error ? err.message : String(err));
    }
  }

  const activeFileEntry = analysis?.repo_map.files.find((f) => f.path === selectedFile);
  const importEdges =
    analysis?.repo_map.dependencies.filter((d) => d.kind === "imports").slice(0, 18) ?? [];

  return (
    <div>
      <div className="card">
        <h2 style={{ marginTop: 0 }}>Repository Explorer</h2>
        {error && <div className="banner-err">{error}</div>}
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <input
            className="input"
            style={{ flex: 2, minWidth: 220 }}
            value={repoPath}
            onChange={(e) => setRepoPath(e.target.value)}
            placeholder="Local repository path..."
          />
          <input
            className="input"
            style={{ flex: 1, minWidth: 160 }}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Optional bug query..."
          />
          <button className="btn" onClick={handleAnalyze} disabled={loading || !repoPath.trim()}>
            {loading ? "Scanning..." : "Analyze"}
          </button>
        </div>
        {analysis && <p className="muted" style={{ marginBottom: 0 }}>{analysis.repo_map.summary}</p>}
      </div>

      {analysis && (
        <div className="split-2">
          <div className="card" style={{ maxHeight: 540, overflowY: "auto" }}>
            <h3 style={{ marginTop: 0 }}>Python Files ({analysis.repo_map.python_files})</h3>
            {analysis.repo_map.files.map((f) => (
              <div
                key={f.path}
                onClick={() => handleSelectFile(f.path)}
                style={{
                  padding: "6px 8px",
                  cursor: "pointer",
                  borderRadius: 4,
                  fontFamily: "var(--mono)",
                  fontSize: 12,
                  background: selectedFile === f.path ? "var(--surface-2)" : "transparent",
                }}
              >
                {f.path}{" "}
                {f.is_test && <span className="badge badge-info">test</span>}
              </div>
            ))}
          </div>

          <div>
            <div className="card">
              <h3 style={{ marginTop: 0 }}>
                {selectedFile ? selectedFile : "Select a file to inspect source & symbols"}
              </h3>
              {selectedFile && (
                <div className="code-block" style={{ maxHeight: 320, overflowY: "auto" }}>
                  {fileContent}
                </div>
              )}
              {activeFileEntry && activeFileEntry.symbols.length > 0 && (
                <div style={{ marginTop: 12 }}>
                  <div className="muted" style={{ marginBottom: 6 }}>Extracted Symbols</div>
                  {activeFileEntry.symbols.map((sym) => (
                    <div key={sym.qualified_name} style={{ fontSize: 12, fontFamily: "var(--mono)" }}>
                      <span className="badge">{sym.kind}</span> {sym.qualified_name} (L
                      {sym.start_line}-{sym.end_line})
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="card">
              <h3 style={{ marginTop: 0 }}>Module Import Graph ({importEdges.length} shown)</h3>
              {importEdges.length === 0 ? (
                <p className="muted">No static import edges discovered.</p>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                  {importEdges.map((edge, idx) => (
                    <div key={idx} style={{ fontFamily: "var(--mono)", fontSize: 12 }}>
                      <span>{edge.source}</span>{" "}
                      <span className="muted">-&gt;</span>{" "}
                      <span style={{ color: "var(--accent)" }}>{edge.target}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
