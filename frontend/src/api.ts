import type {
  DashboardOverview,
  HealthResponse,
  InvestigationDetail,
  RepoAnalysis,
} from "./types";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!resp.ok) {
    let detail = resp.statusText;
    try {
      const payload = (await resp.json()) as { detail?: string };
      if (payload.detail) detail = payload.detail;
    } catch {
      // keep statusText
    }
    throw new Error(`${resp.status}: ${detail}`);
  }
  return (await resp.json()) as T;
}

export const api = {
  health: () => requestJson<HealthResponse>("/api/health"),
  dashboard: () => requestJson<DashboardOverview>("/api/dashboard"),
  startInvestigation: (body: {
    repo_path: string;
    bug_description: string;
    initial_error?: string | null;
    provider: "deterministic" | "ollama" | "llamacpp";
    model_name?: string | null;
    attempt_repair: boolean;
    allow_host_fallback: boolean;
  }) =>
    requestJson<{ investigation_id: string; status: string }>("/api/investigations", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getInvestigation: (id: string) =>
    requestJson<InvestigationDetail>(`/api/investigations/${encodeURIComponent(id)}`),
  analyzeRepo: (repo_path: string, query?: string) =>
    requestJson<{ analysis: RepoAnalysis }>("/api/repo/analyze", {
      method: "POST",
      body: JSON.stringify({ repo_path, query: query || null }),
    }),
  readFile: (repo_path: string, file_path: string) =>
    requestJson<{
      file_path: string;
      start_line: number;
      end_line: number;
      total_lines: number;
      content: string;
    }>("/api/repo/file", {
      method: "POST",
      body: JSON.stringify({ repo_path, file_path, start_line: 1, end_line: 250 }),
    }),
};
