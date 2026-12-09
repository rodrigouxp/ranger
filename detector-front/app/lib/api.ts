// Cliente da API Flask (analyze-repo/api.py), acessada por /api via rewrite do next.config.ts

export type Pattern = { name: string; summary: string };
export type Catalog = { pick: number; patterns: Pattern[] };
export type Scan = { path: string; files: number; candidates: Record<string, number> };
export type Job = {
  status: "queued" | "running" | "done" | "error";
  steps: string[];
  error: string | null;
  result: { report: string; approved: boolean } | null;
};

async function call<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method: body ? "POST" : "GET",
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error ?? `erro ${res.status}: a API está rodando?`);
  return data as T;
}

export const getCatalog = () => call<Catalog>("/patterns");
export const scan = (path: string) => call<Scan>("/scan", { path });
export const startJob = (path: string, patterns: string[]) => call<{ id: string }>("/jobs", { path, patterns });
export const getJob = (id: string) => call<Job>(`/jobs/${id}`);
