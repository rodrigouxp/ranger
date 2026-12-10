"use client";

import { useEffect, useRef, useState } from "react";
import { type Card, type Hit, type Job, getFile } from "./lib/api";
import { STAGES, duration, fmt } from "./lib/stages";
import Report from "./report";

type Tab = "achados" | "relatorio" | "custo";

// Resultado: primeiro o resumo (aprovado? quanto do projeto foi lido? quanto custou?), depois os achados
// como cartões com selo de confiança e evidência (o "recibo" do trabalho), o relatório e o custo por agente.
export default function Results({ job }: { job: Job }) {
  const [tab, setTab] = useState<Tab>("achados");
  const [viewing, setViewing] = useState<{ card: Card; hit?: Hit } | null>(null);
  const result = job.result!;
  const hits = result.cards.flatMap((c) => c.patterns);
  const confirmed = hits.filter((h) => h.confidence === "confirmado").length;
  const possible = hits.length - confirmed;
  const rejected = result.cards.reduce((n, c) => n + (c.rejected?.length ?? 0), 0);
  const tokens = result.usage.reduce((n, u) => n + u.input + u.output, 0);
  const pending = result.feedback
    .split("\n")
    .map((l) => l.replace(/^-\s*/, "").trim())
    .filter(Boolean);

  return (
    <section className="card">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="step mb-0">4. Resultado</h2>
        <span className={`badge ${result.approved ? "badge-ok" : "badge-warn"}`}>
          {result.approved ? "✓ Aprovado pelo revisor" : "Não aprovado pelo revisor"}
        </span>
      </div>

      {/* números do resumo */}
      <dl className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="confirmados" value={confirmed} hint="o verificador releu o código e confirmou" tone="ok" />
        <Stat label="possíveis" value={possible} hint="o verificador não teve certeza: confira você" tone="warn" />
        <Stat label="descartados" value={rejected} hint="o analyzer citou, o verificador recusou" />
        <Stat
          label={`de ${fmt.format(result.files)} arquivos lidos`}
          value={result.cards.length}
          hint="o relatório cobre uma amostra escolhida pelo planner, não o projeto inteiro"
        />
      </dl>
      <p className="mb-4 text-sm text-muted">
        {fmt.format(tokens)} tokens em {duration((job.finished ?? job.started) - job.started)} ·{" "}
        {result.revision} {result.revision === 1 ? "revisão" : "revisões"} · padrões procurados: {job.patterns.join(", ")}
      </p>

      {/* sucesso parcial: o relatório sai, mas com as pendências à vista */}
      {!result.approved && pending.length > 0 && (
        <div className="mb-4 rounded-lg border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm">
          <p className="font-semibold">O revisor atingiu o limite de revisões com estas pendências:</p>
          <ul className="mt-1 list-disc pl-5">
            {pending.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </div>
      )}

      <div role="tablist" className="mb-4 flex gap-1 border-b border-border">
        {(
          [
            ["achados", "Achados"],
            ["relatorio", "Relatório e UML"],
            ["custo", "Custo por agente"],
          ] as [Tab, string][]
        ).map(([id, label]) => (
          <button key={id} role="tab" aria-selected={tab === id} className="tab" onClick={() => setTab(id)}>
            {label}
          </button>
        ))}
      </div>

      {tab === "achados" && <Findings job={job} onView={(card, hit) => setViewing({ card, hit })} />}
      {tab === "relatorio" && (
        <>
          <div className="mb-3 flex justify-end">
            <button className="button-secondary" onClick={() => download(result.report)}>
              Baixar .md
            </button>
          </div>
          <Report markdown={result.report} />
        </>
      )}
      {tab === "custo" && <Cost job={job} />}

      {viewing && <CodeViewer job={job} {...viewing} onClose={() => setViewing(null)} />}
    </section>
  );
}

function Stat({ label, value, hint, tone }: { label: string; value: number; hint: string; tone?: "ok" | "warn" }) {
  const color = tone === "ok" ? "text-emerald-600 dark:text-emerald-400" : tone === "warn" ? "text-amber-600 dark:text-amber-400" : "";
  return (
    <div className="rounded-lg border border-border p-3" title={hint}>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={`text-2xl font-semibold ${color}`}>{fmt.format(value)}</dd>
    </div>
  );
}

// Achados por padrão; dentro dele, uma instância por pasta (as classes que cumprem os papéis juntas)
function Findings({ job, onView }: { job: Job; onView: (card: Card, hit: Hit) => void }) {
  const cards = job.result!.cards;
  return (
    <div className="flex flex-col gap-6">
      <p className="text-sm text-muted">
        <span className="badge badge-ok">Confirmado</span> o verificador (modelo forte) releu o código e confirmou.{" "}
        <span className="badge badge-warn">Possível</span> ele não teve certeza: vale conferir a evidência.
      </p>
      {job.patterns.map((name) => {
        const rows = cards.flatMap((card) => card.patterns.filter((h) => h.name === name).map((hit) => ({ card, hit })));
        const groups = Object.entries(Object.groupBy(rows, (r) => folderOf(r.card.path)));
        const dropped = cards.flatMap((card) =>
          (card.rejected ?? []).filter((r) => r.startsWith(name)).map((text) => ({ card, text })),
        );
        return (
          <section key={name}>
            <h3 className="mb-2 text-lg font-semibold">
              {name}{" "}
              <span className="text-sm font-normal text-muted">
                {groups.length
                  ? `${groups.length} ${groups.length === 1 ? "instância" : "instâncias"}`
                  : "nenhuma instância na amostra lida"}
              </span>
            </h3>
            <div className="flex flex-col gap-3">
              {groups.map(([folder, items]) => (
                <div key={folder} className="rounded-lg border border-border">
                  <p className="border-b border-border px-3 py-2 font-mono text-xs break-all text-muted">{folder}/</p>
                  <ul>
                    {items!.map(({ card, hit }) => (
                      <li key={card.path + hit.role} className="finding">
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono text-sm font-semibold">{fileName(card.path)}</span>
                            <span className="badge">{hit.role}</span>
                            <span className={`badge ${hit.confidence === "confirmado" ? "badge-ok" : "badge-warn"}`}>
                              {hit.confidence === "confirmado" ? "Confirmado" : "Possível"}
                            </span>
                          </div>
                          <p className="mt-1 text-sm text-muted">Evidência: {hit.evidence}</p>
                        </div>
                        <button className="button-secondary shrink-0" onClick={() => onView(card, hit)}>
                          Ver código
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
            {dropped.length > 0 && (
              <details className="mt-2 text-sm">
                <summary className="cursor-pointer text-muted">
                  {dropped.length} {dropped.length === 1 ? "citação descartada" : "citações descartadas"} pelo verificador
                </summary>
                <ul className="mt-2 flex flex-col gap-1">
                  {dropped.map(({ card, text }) => (
                    <li key={card.path + text}>
                      <span className="font-mono">{fileName(card.path)}</span>:{" "}
                      <span className="text-muted">{text.slice(name.length).replace(/^:\s*/, "")}</span>
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </section>
        );
      })}
    </div>
  );
}

function Cost({ job }: { job: Job }) {
  const usage = job.result!.usage;
  const rows = STAGES.map((s) => {
    const calls = usage.filter((u) => u.node === s.node);
    return { s, calls: calls.length, input: sum(calls.map((c) => c.input)), output: sum(calls.map((c) => c.output)) };
  }).filter((r) => r.calls);
  const total = sum(rows.map((r) => r.input + r.output)) || 1;
  return (
    <div className="report">
      <table>
        <thead>
          <tr>
            <th>Agente</th>
            <th>Chamadas</th>
            <th>Entrada</th>
            <th>Saída</th>
            <th>Parte do total</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.s.node}>
              <td>{r.s.name}</td>
              <td>{r.calls}</td>
              <td>{fmt.format(r.input)}</td>
              <td>{fmt.format(r.output)}</td>
              <td>
                <span className="cost-bar" style={{ width: `${((r.input + r.output) / total) * 100}%` }} />{" "}
                {Math.round(((r.input + r.output) / total) * 100)}%
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="text-sm text-muted">Scanner e Diagrammer não usam LLM e não gastam tokens.</p>
    </div>
  );
}

// Janela com o código do arquivo, rolada até a classe, para conferir a evidência
function CodeViewer({ job, card, hit, onClose }: { job: Job; card: Card; hit?: Hit; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [code, setCode] = useState<string | null>(null);
  const [error, setError] = useState("");
  const name = fileName(card.path).replace(/\.\w+$/, "");

  useEffect(() => {
    ref.current?.showModal();
    getFile(job.id, card.path)
      .then((f) => setCode(f.code))
      .catch((e) => setError(e.message));
  }, [job.id, card.path]);

  useEffect(() => {
    ref.current?.querySelector(".line-hit")?.scrollIntoView({ block: "center" });
  }, [code]);

  const lines = code?.split("\n") ?? [];
  const declaration = new RegExp(`\\b(class|interface|enum)\\s+${name}\\b`);
  return (
    <dialog ref={ref} onClose={onClose} className="code-dialog">
      <div className="flex items-start justify-between gap-3 border-b border-border p-4">
        <div className="min-w-0">
          <p className="font-mono text-sm font-semibold break-all">{card.path}</p>
          {hit && (
            <p className="mt-1 text-sm text-muted">
              {hit.name} · {hit.role} · {hit.evidence}
            </p>
          )}
        </div>
        <button className="button-secondary" onClick={() => ref.current?.close()} autoFocus>
          Fechar
        </button>
      </div>
      <div className="overflow-auto p-4">
        {error && <p className="alert">{error}</p>}
        {code === null && !error && <p className="text-sm text-muted">Carregando…</p>}
        <pre className="font-mono text-xs leading-5">
          {lines.map((line, i) => (
            <div key={i} className={declaration.test(line) ? "line-hit" : undefined}>
              <span className="mr-4 inline-block w-8 text-right text-muted select-none">{i + 1}</span>
              {line}
            </div>
          ))}
        </pre>
      </div>
    </dialog>
  );
}

const folderOf = (path: string) => path.split("/").slice(0, -1).join("/") || ".";
const fileName = (path: string) => path.split("/").at(-1) ?? path;
const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);

function download(report: string) {
  const url = URL.createObjectURL(new Blob([report], { type: "text/markdown" }));
  const link = Object.assign(document.createElement("a"), { href: url, download: "DOCUMENTACAO.md" });
  link.click();
  URL.revokeObjectURL(url);
}
