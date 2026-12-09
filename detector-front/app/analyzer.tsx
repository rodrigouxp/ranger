"use client";

import { useEffect, useState } from "react";
import { type Catalog, type Job, type Scan, getCatalog, getJob, scan, startJob } from "./lib/api";
import Report from "./report";

// nós do grafo, na ordem em que rodam pela primeira vez
const STAGES: [string, string][] = [
  ["scanner", "Varredura dos arquivos"],
  ["planner", "Escolha dos arquivos"],
  ["analyzer", "Análise dos arquivos"],
  ["verifier", "Verificação no código"],
  ["writer", "Redação do relatório"],
  ["reviewer", "Revisão"],
  ["diagrammer", "Diagramas UML"],
];
const POLL_MS = 3000;

export default function Analyzer() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [path, setPath] = useState("");
  const [scanned, setScanned] = useState<Scan | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    getCatalog().then(setCatalog).catch((e) => setError(e.message));
  }, []);

  // consulta a análise até terminar
  useEffect(() => {
    if (!jobId) return;
    const timer = setInterval(async () => {
      try {
        const current = await getJob(jobId);
        setJob(current);
        if (current.status === "done" || current.status === "error") clearInterval(timer);
      } catch (e) {
        setError((e as Error).message);
        clearInterval(timer);
      }
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [jobId]);

  const running = !!jobId && job?.status !== "done" && job?.status !== "error";
  const pick = catalog?.pick ?? 3;

  async function onScan(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setScanned(null);
    setSelected([]);
    setJobId(null);
    setJob(null);
    try {
      setScanned(await scan(path.trim()));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function onAnalyze() {
    if (!scanned) return;
    setError("");
    setJob(null);
    try {
      const { id } = await startJob(scanned.path, selected);
      setJobId(id);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  function toggle(name: string) {
    setSelected((s) => (s.includes(name) ? s.filter((n) => n !== name) : s.length < pick ? [...s, name] : s));
  }

  return (
    <div className="flex flex-col gap-6">
      {/* 1. pasta */}
      <section className="card">
        <h2 className="step">1. Projeto</h2>
        <form onSubmit={onScan} className="flex flex-col gap-3 sm:flex-row">
          <input
            value={path}
            onChange={(e) => setPath(e.target.value)}
            placeholder="Caminho da pasta, ex.: C:\projetos\meu-app ou ../../Head-First-Design-Patterns"
            className="input flex-1"
            disabled={running}
            required
          />
          <button className="button" disabled={busy || running || !path.trim()}>
            {busy ? "Lendo…" : "Ler pasta"}
          </button>
        </form>
        {scanned && (
          <p className="mt-3 text-sm text-muted">
            {scanned.files} arquivos de código em <code className="break-all">{scanned.path}</code>
          </p>
        )}
      </section>

      {/* 2. patterns */}
      {scanned && catalog && (
        <section className="card">
          <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="step mb-0">2. Escolha {pick} patterns</h2>
            <span className="text-sm text-muted">
              {selected.length}/{pick} selecionados
            </span>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {catalog.patterns.map((p) => {
              const on = selected.includes(p.name);
              const candidates = scanned.candidates[p.name] ?? 0;
              return (
                <button
                  key={p.name}
                  type="button"
                  onClick={() => toggle(p.name)}
                  disabled={running || (!on && selected.length >= pick)}
                  aria-pressed={on}
                  className={`pattern ${on ? "pattern-on" : ""}`}
                >
                  <span className="flex items-start justify-between gap-2">
                    <span className="font-semibold">{p.name}</span>
                    <span className="badge" title="arquivos que a busca por regex apontou">
                      {candidates} {candidates === 1 ? "candidato" : "candidatos"}
                    </span>
                  </span>
                  <span className="text-sm text-muted">{p.summary}</span>
                </button>
              );
            })}
          </div>
          <button className="button mt-4 w-full sm:w-auto" onClick={onAnalyze} disabled={selected.length !== pick || running}>
            {running ? "Analisando…" : "Analisar"}
          </button>
        </section>
      )}

      {error && <p className="alert">{error}</p>}

      {/* 3. progresso e relatório */}
      {jobId && <Progress job={job} />}
      {job?.status === "done" && job.result && <Result report={job.result.report} approved={job.result.approved} />}
    </div>
  );
}

function Progress({ job }: { job: Job | null }) {
  const steps = job?.steps ?? [];
  const finished = job?.status === "done" || job?.status === "error";
  const last = STAGES.find(([node]) => node === steps.at(-1))?.[1];
  return (
    <section className="card">
      <h2 className="step flex items-center gap-2">
        3. Análise {!finished && <span className="spinner" aria-hidden />}
      </h2>
      {!finished && (
        <p className="mb-3 text-sm text-muted">
          {job?.status === "queued" ? "Na fila…" : last ? `Último passo concluído: ${last}` : "Começando…"} Costuma
          levar alguns minutos.
        </p>
      )}
      {job?.status === "error" && <p className="alert mb-3">Falhou: {job.error}</p>}
      <ol className="grid gap-2 sm:grid-cols-2">
        {STAGES.map(([node, label]) => {
          const count = steps.filter((s) => s === node).length;
          return (
            <li key={node} className={`flex items-center gap-2 text-sm ${count ? "" : "text-muted"}`}>
              <span className={`dot ${count ? "dot-on" : ""}`} aria-hidden />
              {label}
              {count > 1 && <span className="text-muted">×{count}</span>}
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function Result({ report, approved }: { report: string; approved: boolean }) {
  function download() {
    const url = URL.createObjectURL(new Blob([report], { type: "text/markdown" }));
    const link = Object.assign(document.createElement("a"), { href: url, download: "DOCUMENTACAO.md" });
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section className="card">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="step mb-0">Relatório</h2>
        <div className="flex items-center gap-2">
          <span className={`badge ${approved ? "badge-ok" : "badge-warn"}`}>
            {approved ? "Aprovado pelo revisor" : "Não aprovado"}
          </span>
          <button className="button-secondary" onClick={download}>
            Baixar .md
          </button>
        </div>
      </div>
      <Report markdown={report} />
    </section>
  );
}
