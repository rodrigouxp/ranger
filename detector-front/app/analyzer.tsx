"use client";

import { useCallback, useEffect, useState } from "react";
import {
  type Catalog,
  type Job,
  type JobSummary,
  type Scan,
  type Status,
  cancelJob,
  getCatalog,
  getJob,
  getStatus,
  listJobs,
  pickFolder,
  saveKey,
  scan,
  startJob,
} from "./lib/api";
import { duration, fmt } from "./lib/stages";
import Progress from "./progress";
import Results from "./results";

const POLL_MS = 1500;
const FINAL = ["done", "error", "cancelled"];

// Fluxo em 4 passos: projeto → padrões → (contrato) agentes trabalhando → resultado.
// Cada passo só aparece quando o anterior foi resolvido, para a tela não mostrar tudo de uma vez.
export default function Analyzer() {
  const [status, setStatus] = useState<Status | null>(null);
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [path, setPath] = useState("");
  const [scanned, setScanned] = useState<Scan | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [history, setHistory] = useState<JobSummary[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  const refreshHistory = useCallback(() => {
    listJobs().then((r) => setHistory(r.jobs)).catch(() => {});
  }, []);

  useEffect(() => {
    getStatus().then(setStatus).catch((e) => setError(e.message));
    getCatalog().then(setCatalog).catch((e) => setError(e.message));
    refreshHistory();
  }, [refreshHistory]);

  // consulta a análise enquanto ela roda
  useEffect(() => {
    if (!jobId) return;
    let stop = false;
    async function poll() {
      try {
        const current = await getJob(jobId!);
        if (stop) return;
        setJob(current);
        if (FINAL.includes(current.status)) {
          refreshHistory();
          return;
        }
      } catch (e) {
        if (!stop) setError((e as Error).message);
        return;
      }
      setTimeout(poll, POLL_MS);
    }
    poll();
    return () => {
      stop = true;
    };
  }, [jobId, refreshHistory]);

  const running = !!jobId && !FINAL.includes(job?.status ?? "queued");
  const pick = catalog?.pick ?? 3;

  async function onScan(e?: React.FormEvent, value = path) {
    e?.preventDefault();
    setBusy(value.startsWith("http") ? "Baixando o repositório…" : "Lendo a pasta…");
    setError("");
    setScanned(null);
    setSelected([]);
    setJobId(null);
    setJob(null);
    try {
      setScanned(await scan(value.trim()));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  }

  async function onPick() {
    setError("");
    setBusy("Escolha a pasta na janela que abriu…");
    try {
      const { path: chosen } = await pickFolder();
      setBusy("");
      if (chosen) {
        setPath(chosen);
        await onScan(undefined, chosen);
      }
    } catch (e) {
      setError((e as Error).message);
      setBusy("");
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

  async function openPast(id: string) {
    setError("");
    try {
      const past = await getJob(id);
      setJob(past);
      setJobId(FINAL.includes(past.status) ? null : id);
      window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
    } catch (e) {
      setError((e as Error).message);
    }
  }

  function toggle(name: string) {
    setSelected((s) => (s.includes(name) ? s.filter((n) => n !== name) : s.length < pick ? [...s, name] : s));
  }

  if (status && !status.has_key) return <KeySetup onSaved={() => getStatus().then(setStatus)} />;

  return (
    <div className="flex flex-col gap-6">
      {/* 1. projeto */}
      <section className="card">
        <h2 className="step">1. Qual projeto analisar?</h2>
        <form onSubmit={onScan} className="flex flex-col gap-3 sm:flex-row">
          <input
            value={path}
            onChange={(e) => setPath(e.target.value)}
            placeholder="Pasta no computador ou URL do GitHub"
            aria-label="Pasta do projeto ou URL do GitHub"
            className="input flex-1"
            disabled={running}
            required
          />
          {status?.can_pick_folder && (
            <button type="button" className="button-secondary" onClick={onPick} disabled={!!busy || running}>
              Escolher pasta…
            </button>
          )}
          <button className="button" disabled={!!busy || running || !path.trim()}>
            Ler projeto
          </button>
        </form>
        <p className="mt-2 text-xs text-muted">
          Ex.: <code>C:\projetos\Head-First-Design-Patterns</code> ou{" "}
          <button type="button" className="link" onClick={() => setPath("https://github.com/bethrobson/Head-First-Design-Patterns")}>
            https://github.com/bethrobson/Head-First-Design-Patterns
          </button>
          . Lê arquivos .java, .py, .ts e .js.
        </p>
        {busy && (
          <p className="mt-3 flex items-center gap-2 text-sm text-muted">
            <span className="spinner" aria-hidden /> {busy}
          </p>
        )}
        {scanned && (
          <p className="mt-3 text-sm">
            ✓ {fmt.format(scanned.files)} arquivos de código em <code className="break-all">{scanned.path}</code>
          </p>
        )}
      </section>

      {/* 2. padrões */}
      {scanned && catalog && (
        <section className="card">
          <div className="mb-1 flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="step mb-0">2. Quais padrões procurar?</h2>
            <span className="text-sm text-muted">
              {selected.length} de até {pick}
            </span>
          </div>
          <p className="mb-4 text-sm text-muted">
            Os candidatos vêm de uma busca por nomes e estrutura, sem IA e sem custo. Muitos candidatos não garantem o
            padrão; zero candidatos não garante que ele não exista.
          </p>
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
                    <span className={`badge ${candidates ? "" : "opacity-60"}`} title="arquivos que a busca sem IA apontou">
                      {candidates} {candidates === 1 ? "candidato" : "candidatos"}
                    </span>
                  </span>
                  <span className="text-sm text-muted">{p.summary}</span>
                </button>
              );
            })}
          </div>

          {/* contrato da execução: o que vai acontecer antes de gastar tokens */}
          {selected.length > 0 && !jobId && !job && status && (
            <div className="contract mt-5">
              <p className="font-semibold">Antes de começar</p>
              <ul className="mt-2 flex flex-col gap-1 text-sm">
                <li>
                  <b>O que:</b> 7 agentes procuram {selected.join(", ")} numa amostra de até 30 dos{" "}
                  {fmt.format(scanned.files)} arquivos.
                </li>
                <li>
                  <b>Com quais modelos:</b> {status.model} (forte) e {status.model_fast} (rápido), na {status.provider}.
                </li>
                <li>
                  <b>Tempo e custo:</b> alguns minutos e parte da cota diária gratuita da Groq. Dá para cancelar a qualquer
                  momento.
                </li>
                <li>
                  <b>Limites:</b> a IA pode errar. Cada achado vem como confirmado ou possível, com a evidência no código
                  para você conferir.
                </li>
              </ul>
              <button className="button mt-4 w-full sm:w-auto" onClick={onAnalyze} disabled={running}>
                Iniciar análise
              </button>
            </div>
          )}
        </section>
      )}

      {error && <p className="alert">{error}</p>}

      {/* 3. progresso */}
      {(jobId || job) && <Progress job={job} onCancel={() => jobId && cancelJob(jobId).catch(() => {})} />}

      {job?.status === "error" && (
        <div className="alert">
          <p className="font-semibold">{job.error}</p>
          <p className="mt-1">As etapas marcadas com ✓ acima terminaram antes do erro.</p>
          {job.error_detail && (
            <details className="mt-2">
              <summary className="cursor-pointer">Detalhe técnico</summary>
              <code className="mt-1 block text-xs break-words">{job.error_detail}</code>
            </details>
          )}
        </div>
      )}
      {job?.status === "cancelled" && (
        <p className="rounded-lg border border-border px-4 py-3 text-sm">
          Análise cancelada. Nada foi gravado além do registro no histórico; os tokens das etapas concluídas já foram
          gastos.
        </p>
      )}

      {/* 4. resultado */}
      {job?.status === "done" && job.result && <Results job={job} />}

      {history.length > 0 && <History jobs={history} onOpen={openPast} disabled={running} />}
    </div>
  );
}

// Primeiro uso: a chave fica só neste computador (analyze-repo/.env)
function KeySetup({ onSaved }: { onSaved: () => void }) {
  const [key, setKey] = useState("");
  const [error, setError] = useState("");
  return (
    <section className="card">
      <h2 className="step">Antes de tudo: a chave da Groq</h2>
      <p className="mb-4 text-sm text-muted">
        Os agentes usam modelos da Groq, que tem um plano gratuito. Crie uma chave em{" "}
        <a className="link" href="https://console.groq.com/keys" target="_blank" rel="noreferrer">
          console.groq.com/keys
        </a>{" "}
        e cole abaixo. Ela fica salva só neste computador, no arquivo <code>analyze-repo/.env</code>.
      </p>
      <form
        className="flex flex-col gap-3 sm:flex-row"
        onSubmit={async (e) => {
          e.preventDefault();
          setError("");
          try {
            await saveKey(key);
            onSaved();
          } catch (err) {
            setError((err as Error).message);
          }
        }}
      >
        <input
          type="password"
          value={key}
          onChange={(e) => setKey(e.target.value)}
          placeholder="gsk_…"
          aria-label="Chave da Groq"
          className="input flex-1"
          required
        />
        <button className="button">Salvar chave</button>
      </form>
      {error && <p className="alert mt-3">{error}</p>}
    </section>
  );
}

// Histórico: análises salvas em analyze-repo/execucoes, para rever sem gastar tokens de novo
function History({ jobs, onOpen, disabled }: { jobs: JobSummary[]; onOpen: (id: string) => void; disabled: boolean }) {
  const label: Record<string, string> = { done: "concluída", error: "com erro", cancelled: "cancelada" };
  return (
    <details className="card">
      <summary className="cursor-pointer font-semibold">Análises anteriores ({jobs.length})</summary>
      <ul className="mt-3 flex flex-col divide-y divide-border">
        {jobs.map((j) => (
          <li key={j.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
            <div className="min-w-0">
              <p className="font-mono text-xs break-all">{j.path.split(/[\\/]/).slice(-1)[0]}</p>
              <p className="text-muted">
                {new Date(j.started * 1000).toLocaleString("pt-BR")} · {j.patterns.join(", ")} · {label[j.status] ?? j.status}
                {j.finished ? ` · ${duration(j.finished - j.started)}` : ""} · {fmt.format(j.tokens)} tokens
              </p>
            </div>
            <button className="button-secondary" onClick={() => onOpen(j.id)} disabled={disabled}>
              Abrir
            </button>
          </li>
        ))}
      </ul>
    </details>
  );
}
