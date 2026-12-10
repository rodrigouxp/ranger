// Cliente da API Flask (analyze-repo/api.py). Tudo em /api: no app compilado a própria API serve a interface;
// em desenvolvimento (npm run dev) o next.config.ts repassa /api para ela.

export type Status = {
  has_key: boolean;
  provider: string;
  model: string;
  model_fast: string;
  can_pick_folder: boolean;
  key_hint?: string;
  online?: boolean;   // versão hospedada: só GitHub, e cada pessoa usa a própria chave (guardada no navegador)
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

async function call<T>(path: string, body?: unknown, extra?: Record<string, string>): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method: body !== undefined ? "POST" : "GET",
      headers: body !== undefined ? { "Content-Type": "application/json", ...extra } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error("Não consegui falar com o servidor local. A janela do Iniciar continua aberta?");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error ?? `erro ${res.status}: o servidor local está rodando?`);
  return data as T;
}

// ==== Chave da Groq ====
// Local: a API grava no .env do computador. Online: a chave fica só neste navegador (localStorage) e vai no
// cabeçalho X-Groq-Key de cada análise; o servidor não guarda.
const KEY_STORE = "ranger.groqKey";
let online = false;
const localKey = () => (typeof window === "undefined" ? "" : localStorage.getItem(KEY_STORE) ?? "");

export const getStatus = async () => {
  const s = await call<Status>("/status");
  online = !!s.online;
  if (!online) return s;
  const key = localKey();
  return { ...s, has_key: !!key, key_hint: key ? key.slice(-4) : undefined };
};
export const saveKey = async (key: string) => {
  if (!online) return call<{ ok: true }>("/key", { key });
  if (!/^[\w-]{20,}$/.test(key.trim())) throw new Error("essa chave não parece válida: copie de console.groq.com/keys");
  localStorage.setItem(KEY_STORE, key.trim());
  return { ok: true as const };
};
export const forgetKey = () => localStorage.removeItem(KEY_STORE);
export const pickFolder = () => call<{ path: string | null }>("/pick-folder", {});
export const getCatalog = () => call<Catalog>("/patterns");
export const scan = (path: string) => call<Scan>("/scan", { path });
// ==== Análises anteriores ====
// Online, o navegador guarda os ids das análises que iniciou e só pede essas: cada pessoa vê só o próprio histórico.
const JOBS_STORE = "ranger.myJobs";
const myJobs = (): string[] => {
  try { return JSON.parse(localStorage.getItem(JOBS_STORE) ?? "[]"); } catch { return []; }
};

export const startJob = async (path: string, patterns: string[]) => {
  const r = await call<{ id: string }>("/jobs", { path, patterns }, online ? { "X-Groq-Key": localKey() } : undefined);
  if (online) localStorage.setItem(JOBS_STORE, JSON.stringify([r.id, ...myJobs()].slice(0, 50)));
  return r;
};
export const getJob = (id: string) => call<Job>(`/jobs/${id}`);
export const listJobs = () =>
  call<{ jobs: JobSummary[] }>(online ? `/jobs?ids=${myJobs().join(",")}` : "/jobs");
export const cancelJob = (id: string) => call<{ ok: true }>(`/jobs/${id}/cancel`, {});
export const getFile = (id: string, path: string) =>
  call<{ path: string; code: string }>(`/jobs/${id}/file?path=${encodeURIComponent(path)}`);
