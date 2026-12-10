// Cliente da API Flask (analyze-repo/api.py). Tudo em /api: no app compilado a própria API serve a interface;
// em desenvolvimento (npm run dev) o next.config.ts repassa /api para ela.

export type Status = {
  has_key: boolean;
  provider: string;
  model: string;
  model_fast: string;
  can_pick_folder: boolean;
  key_hint?: string;
  online?: boolean;   // versão hospedada: só GitHub, chave fixa no servidor
};
export type Pattern = { name: string; summary: string };
export type Catalog = { pick: number; patterns: Pattern[] };
export type Scan = { path: string; files: number; candidates: Record<string, number> };

// um nó do grafo começou ou terminou (analysis.py, run_analysis)
export type AgentEvent = {
  type: "start" | "end";
  node: string;
  task: string;
  detail: string;
  tokens?: number;
  at: number;
};

// um pattern citado numa ficha; confidence vem do verifier
export type Hit = { name: string; role: string; evidence: string; confidence: "confirmado" | "possivel" };
export type Card = {
  path: string;
  purpose: string;
  components: string[];
  patterns: Hit[];
  rejected?: string[];
  verified?: boolean;
};
export type Usage = { node: string; input: number; output: number };

export type JobStatus = "queued" | "running" | "done" | "error" | "cancelled";
export type Job = {
  id: string;
  path: string;
  patterns: string[];
  status: JobStatus;
  started: number;
  finished: number | null;
  events: AgentEvent[];
  error: string | null;
  error_detail: string | null;
  result: {
    report: string;
    approved: boolean;
    feedback: string;
    cards: Card[];
    usage: Usage[];
    files: number;
    revision: number;
  } | null;
};
export type JobSummary = Pick<Job, "id" | "path" | "patterns" | "status" | "started" | "finished"> & { tokens: number };

async function call<T>(path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method: body !== undefined ? "POST" : "GET",
      headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error("Não consegui falar com o servidor local. A janela do Iniciar continua aberta?");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error ?? `erro ${res.status}: o servidor local está rodando?`);
  return data as T;
}

export const getStatus = () => call<Status>("/status");
export const saveKey = (key: string) => call<{ ok: true }>("/key", { key });
export const pickFolder = () => call<{ path: string | null }>("/pick-folder", {});
export const getCatalog = () => call<Catalog>("/patterns");
export const scan = (path: string) => call<Scan>("/scan", { path });
export const startJob = (path: string, patterns: string[]) => call<{ id: string }>("/jobs", { path, patterns });
export const getJob = (id: string) => call<Job>(`/jobs/${id}`);
export const listJobs = () => call<{ jobs: JobSummary[] }>("/jobs");
export const cancelJob = (id: string) => call<{ ok: true }>(`/jobs/${id}/cancel`, {});
export const getFile = (id: string, path: string) =>
  call<{ path: string; code: string }>(`/jobs/${id}/file?path=${encodeURIComponent(path)}`);
