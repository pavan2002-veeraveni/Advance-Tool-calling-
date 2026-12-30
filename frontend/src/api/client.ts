const API_BASE =
  import.meta.env.VITE_API_BASE_URL ||
  (import.meta.env.PROD ? "/api/v1" : "http://localhost:8000/api/v1");

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    const detail = Array.isArray(err.detail)
      ? err.detail.map((d: any) => d.msg || JSON.stringify(d)).join("; ")
      : typeof err.detail === "string"
        ? err.detail
        : undefined;
    throw new Error(detail || `HTTP ${res.status}`);
  }
  return res.json();
}

export const api = {
  listTools: () => request<any[]>("/tools"),
  listRuns: () => request<any[]>("/runs"),
  getRun: (id: string) => request<any>(`/runs/${id}`),
  getTrace: (id: string) => request<any[]>(`/runs/${id}/trace`),
  getMetrics: () => request<any>("/metrics"),
  createRun: (goal: string, dry_run: boolean, idempotency_key?: string) =>
    request<any>("/runs", {
      method: "POST",
      body: JSON.stringify({ goal, dry_run, idempotency_key: idempotency_key || undefined }),
    }),
  executeRun: (id: string) => request<any>(`/runs/${id}/execute`, { method: "POST" }),
  approveStep: (id: string, step_index: number, action_digest: string) =>
    request<any>(`/runs/${id}/approve`, {
      method: "POST",
      body: JSON.stringify({ step_index, action_digest, actor: "web_operator" }),
    }),
  rejectStep: (id: string, step_index: number, action_digest: string) =>
    request<any>(`/runs/${id}/reject`, {
      method: "POST",
      body: JSON.stringify({ step_index, action_digest, actor: "web_operator" }),
    }),
};
