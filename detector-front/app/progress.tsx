"use client";

import { useEffect, useState } from "react";
import type { Job } from "./lib/api";
import { BRAIN_LABEL, STAGES, duration, fmt, stageStates } from "./lib/stages";

// Checklist dinâmico: cada agente com o estado real que vem do backend (pendente, rodando, concluído),
// a frase do que ele está fazendo ou decidiu, e os tokens gastos. Ver docs/pesquisa-ux-agentes.md.
export default function Progress({ job, onCancel }: { job: Job | null; onCancel: () => void }) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  const [cancelling, setCancelling] = useState(false);
  const active = !job || job.status === "queued" || job.status === "running";

  // relógio da duração; para quando a análise termina
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(timer);
  }, [active]);

  const events = job?.events ?? [];
  const states = stageStates(events);
  const tokens = events.reduce((sum, e) => sum + (e.tokens ?? 0), 0);
  const elapsed = job ? (job.finished ?? now) - job.started : 0;
  const current = STAGES.find((s) => states[s.node].running.length);

  return (
    <section className="card" aria-live="polite">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="step mb-0 flex items-center gap-2">
          3. Agentes trabalhando {active && <span className="spinner" aria-hidden />}
        </h2>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="badge" title="tempo desde o início">⏱ {duration(elapsed)}</span>
          <span className="badge" title="tokens de entrada + saída, somados de todos os agentes">
            {fmt.format(tokens)} tokens
          </span>
          {active && (
            <button
              className="button-secondary"
              disabled={cancelling}
              onClick={() => {
                setCancelling(true);
                onCancel();
              }}
            >
              {cancelling ? "Parando ao fim da etapa…" : "Cancelar"}
            </button>
          )}
        </div>
      </div>

      {active && (
        <p className="mb-4 text-sm text-muted">
          {job?.status === "queued"
            ? "Na fila: outra análise está rodando."
            : current
              ? `Agora: ${states[current.node].running.at(-1)?.detail || current.does}.`
              : "Começando…"}{" "}
          Costuma levar alguns minutos; pode deixar esta aba aberta e voltar depois.
        </p>
      )}

      <ol className="flex flex-col">
        {STAGES.map((s, i) => {
          const st = states[s.node];
          const running = st.running.length > 0;
          const state = running ? "running" : st.done ? "done" : "pending";
          const failed = job?.status === "error" && running;
          return (
            <li key={s.node} className="timeline-item" data-state={failed ? "failed" : state}>
              <span className="timeline-dot" aria-hidden>
                {failed ? "!" : state === "done" ? "✓" : state === "running" ? "" : i + 1}
              </span>
              <div className="min-w-0 flex-1 pb-4">
                <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                  <span className="font-semibold">{s.name}</span>
                  <span className="text-xs text-muted">{BRAIN_LABEL[s.brain]}</span>
                  {st.done > 1 && (
                    <span className="badge" title="o revisor fez o grafo voltar a este agente">
                      rodou {st.done}×
                    </span>
                  )}
                  {st.tokens > 0 && <span className="ml-auto text-xs text-muted">{fmt.format(st.tokens)} tokens</span>}
                </div>
                <p className="text-sm text-muted">
                  {failed ? "Parou aqui. " : ""}
                  {running ? st.running.at(-1)?.detail || s.does : st.last?.detail || s.does}
                </p>
              </div>
            </li>
          );
        })}
      </ol>

      {/* registro completo, para quem quer ver o raciocínio passo a passo (Thinking Toggle) */}
      {events.length > 0 && (
        <details className="mt-2 text-sm">
          <summary className="cursor-pointer text-muted">Ver registro detalhado ({events.length} eventos)</summary>
          <ol className="mt-2 flex max-h-72 flex-col gap-1 overflow-y-auto font-mono text-xs">
            {events.map((e, i) => (
              <li key={i} className="flex gap-2">
                <span className="text-muted">{duration(e.at - (job?.started ?? e.at))}</span>
                <span>{e.type === "start" ? "▶" : "■"}</span>
                <span className="font-semibold">{e.node}</span>
                <span className="min-w-0 break-words text-muted">
                  {e.detail}
                  {e.tokens ? ` · ${fmt.format(e.tokens)} tokens` : ""}
                </span>
              </li>
            ))}
          </ol>
        </details>
      )}
    </section>
  );
}
