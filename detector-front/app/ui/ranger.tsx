"use client";

// Ranger: app em janela, com navegação e uma página por etapa. Fala com a API Flask (analyze-repo/api.py) em /api.
import { useEffect, useMemo, useState } from "react";
import {
  type Card, type Catalog, type Hit, type Job, type JobSummary, type Scan, type Status,
  cancelJob, forgetKey, getCatalog, getFile, getJob, getStatus, listJobs, pickFolder, saveKey, scan, startJob,
} from "../lib/api";
import { BRAIN_LABEL, STAGES, duration, fmt, stageStates } from "../lib/stages";
import Logo from "../logo";
import Report from "../report";
import { Icon, PatternIcon } from "./icons";
import Scene from "./scene";
import { STUDY } from "./study";

type Page = "inicio" | "historico" | "chave";
type Panel = { kind: "contrato" } | { kind: "registro" } | { kind: "codigo"; card: Card; hit: Hit } | null;
const FINAL = ["done", "error", "cancelled"];
const STEPS = ["Repositório", "Padrões", "Análise", "Resultado"];
const EXAMPLE = "https://github.com/bethrobson/Head-First-Design-Patterns";

export default function App() {
  const [page, setPage] = useState<Page>("inicio");
  const [step, setStep] = useState(1);
  const [status, setStatus] = useState<Status | null>(null);
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [path, setPath] = useState("");
  const [scanned, setScanned] = useState<Scan | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [history, setHistory] = useState<JobSummary[]>([]);
  const [panel, setPanel] = useState<Panel>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  const refresh = () => listJobs().then((r) => setHistory(r.jobs)).catch(() => {});
  useEffect(() => {
    // o histórico espera o status: online, ele depende dos ids guardados neste navegador
    getStatus().then((s) => { setStatus(s); if (!s.has_key) setPage("chave"); refresh(); }).catch((e) => setError(e.message));
    getCatalog().then(setCatalog).catch((e) => setError(e.message));
  }, []);

  // acompanha a análise; ao terminar, a página de resultado toma o lugar da de progresso
  useEffect(() => {
    if (!jobId) return;
    let stop = false;
    const poll = async () => {
      try {
        const j = await getJob(jobId);
        if (stop) return;
        setJob(j);
        if (FINAL.includes(j.status)) {
          refresh();
          if (j.status === "done") setTimeout(() => !stop && setStep(4), 1200);
          return;
        }
      } catch (e) { setError((e as Error).message); return; }
      setTimeout(poll, 800);
    };
    poll();
    return () => { stop = true; };
  }, [jobId]);

  const running = !!job && !FINAL.includes(job.status);
  const states = useMemo(() => stageStates(job?.events ?? []), [job]);

  // o título da aba mostra o progresso: dá para trabalhar em outra aba e voltar quando terminar
  useEffect(() => {
    const done = STAGES.filter((s) => states[s.node].done).length;
    document.title = running ? `(${done}/7) Analisando · Ranger` : job?.status === "done" ? "✓ Análise concluída · Ranger" : "Ranger";
  }, [running, job, states]);

  async function readRepo(value = path) {
    if (!value.trim()) return;
    setError(""); setBusy(value.startsWith("http") ? "Baixando o repositório…" : "Lendo a pasta…");
    try {
      const s = await scan(value.trim());
      setScanned(s); setSelected([]); setJob(null); setJobId(null); setStep(2);
    } catch (e) { setError((e as Error).message); } finally { setBusy(""); }
  }

  async function choose() {
    setError(""); setBusy("Escolha a pasta na janela que abriu…");
    try {
      const { path: p } = await pickFolder();
      setBusy("");
      if (p) { setPath(p); await readRepo(p); }
    } catch (e) { setError((e as Error).message); setBusy(""); }
  }

  async function start() {
    if (!scanned) return;
    setError(""); setPanel(null);
    try {
      const { id } = await startJob(scanned.path, selected);
      setJob(null); setJobId(id); setStep(3);
    } catch (e) { setError((e as Error).message); }
  }

  async function openPast(id: string) {
    const j = await getJob(id);
    setJob(j); setJobId(null); setSelected(j.patterns); setPage("inicio"); setStep(j.status === "done" ? 4 : 3);
  }

  function restart() { setStep(1); setScanned(null); setSelected([]); setJob(null); setJobId(null); setPanel(null); }

  const nav: [Page, string, React.ReactNode][] = [
    ["inicio", "Análise", Icon.search], ["historico", "Análises anteriores", Icon.history],
    ["chave", "Chave da API", Icon.key],
  ];

  return (
    <div className="desk">
      <div className="window">
        <header className="titlebar">
          <div className="brand"><Logo size={30} /><span>Ranger</span></div>
          <nav aria-label="Principal">
            {nav.map(([id, label, icon]) => (
              <button key={id} className={`navbtn ${page === id ? "on" : ""}`} onClick={() => setPage(id)}
                aria-current={page === id ? "page" : undefined}>
                {icon}<span>{label}</span>
                {id === "historico" && history.length > 0 && <span className="count">{history.length}</span>}
                {id === "chave" && status && !status.has_key && <span className="dot-alert" aria-label="falta configurar" />}
              </button>
            ))}
          </nav>
          {running && page !== "inicio" && (
            <button className="live" onClick={() => setPage("inicio")}><span className="pulse" />Analisando…</button>
          )}
        </header>

        <main className="content">
          {error && <div className="alert" role="alert">{Icon.alert}<span>{error}</span><button className="x" onClick={() => setError("")}>{Icon.close}</button></div>}

          {page === "inicio" && (
            <>
              <Stepper step={step} canGo={(n) => !running && n !== step && (n === 1 || (n === 2 && !!scanned) || (n === 4 && job?.status === "done"))} onGo={setStep} />
              {step === 1 && (
                <StepRepo path={path} setPath={setPath} busy={busy} onRead={() => readRepo()} onChoose={choose}
                  canPick={!!status?.can_pick_folder} hasKey={!!status?.has_key} online={!!status?.online} onKey={() => setPage("chave")} />
              )}
              {step === 2 && scanned && catalog && (
                <StepPatterns scanned={scanned} catalog={catalog} selected={selected} setSelected={setSelected}
                  onBack={() => setStep(1)} onNext={() => setPanel({ kind: "contrato" })} />
              )}
              {step === 3 && (
                <StepWork job={job} states={states} onCancel={() => jobId && cancelJob(jobId)}
                  onLog={() => setPanel({ kind: "registro" })} onBack={() => setStep(2)} />
              )}
              {step === 4 && job?.result && (
                <StepResult job={job} states={states} onLog={() => setPanel({ kind: "registro" })}
                  onView={(card, hit) => setPanel({ kind: "codigo", card, hit })} onNew={restart} />
              )}
            </>
          )}
          {page === "historico" && <HistoryPage jobs={history} onOpen={openPast} onNew={() => { restart(); setPage("inicio"); }} />}
          {page === "chave" && status && (
            <KeyPage status={status} onSaved={() => getStatus().then((s) => { setStatus(s); setPage(s.has_key ? "inicio" : "chave"); })} />
          )}
        </main>

        {panel && (
          <div className="scrim" onClick={() => setPanel(null)}>
            <aside className="panel" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}
              onKeyDown={(e) => e.key === "Escape" && setPanel(null)}>
              {panel.kind === "contrato" && scanned && status && (
                <Contract scanned={scanned} selected={selected} status={status} onClose={() => setPanel(null)} onStart={start} />
              )}
              {panel.kind === "registro" && <Log job={job} onClose={() => setPanel(null)} />}
              {panel.kind === "codigo" && job && <Code job={job} card={panel.card} hit={panel.hit} onClose={() => setPanel(null)} />}
            </aside>
          </div>
        )}
      </div>
    </div>
  );
}

function Stepper({ step, canGo, onGo }: { step: number; canGo: (n: number) => boolean; onGo: (n: number) => void }) {
  return (
    <ol className="stepper" aria-label="Etapas">
      {STEPS.map((label, i) => {
        const n = i + 1;
        const cls = n < step ? "past" : n === step ? "now" : "";
        return (
          <li key={label} className={cls} aria-current={n === step ? "step" : undefined}>
            <button disabled={!canGo(n)} onClick={() => onGo(n)}>
              <span className="num">{n < step ? Icon.check : n}</span>{label}
            </button>
          </li>
        );
      })}
    </ol>
  );
}

// ==== Etapa 1: um campo só. "Escolher pasta" preenche o campo pela janela do sistema e já lê. ====
function StepRepo(p: { path: string; setPath: (v: string) => void; busy: string; onRead: () => void; onChoose: () => void;
  canPick: boolean; hasKey: boolean; online: boolean; onKey: () => void }) {
  return (
    <section className="hero-step">
      <h1>Qual repositório você quer analisar?</h1>
      <p className="lead">{p.online ? "Cole o endereço de um repositório público do GitHub." : "Uma pasta do seu computador ou o endereço de um repositório no GitHub."} O Ranger lê arquivos .java, .py, .ts e .js.</p>
      {!p.hasKey && (
        <div className="note">{Icon.key}<span>Antes de analisar, configure a chave da Groq.</span><button className="btn ghost sm" onClick={p.onKey}>Configurar</button></div>
      )}
      <form className="repo" onSubmit={(e) => { e.preventDefault(); p.onRead(); }}>
        <span className="lead-icon">{p.path.startsWith("http") ? Icon.github : Icon.folder}</span>
        <input value={p.path} onChange={(e) => p.setPath(e.target.value)} aria-label="Pasta ou URL do GitHub"
          placeholder={p.online ? "https://github.com/dono/repositorio" : "C:\\projetos\\meu-app ou https://github.com/…"} />
        <button className="btn primary" disabled={!!p.busy || !p.path.trim() || !p.hasKey}>Continuar {Icon.arrow}</button>
      </form>
      {p.canPick && (
        <div className="or-pick"><span className="muted">ou</span>
          <button type="button" className="btn ghost" onClick={p.onChoose} disabled={!!p.busy || !p.hasKey}>{Icon.folder}Escolher pasta no computador</button>
          <span className="muted small">abre o explorador de arquivos e já segue, sem precisar digitar</span>
        </div>
      )}
      {p.busy ? <p className="busy"><span className="spin" />{p.busy}</p> : (
        <p className="hint">Quer testar? <button className="linkbtn" onClick={() => p.setPath(EXAMPLE)}>Use o Head First Design Patterns</button></p>
      )}
      <ul className="facts">
        <li>{Icon.shield}<span><b>Sem custo nesta etapa.</b> Ao continuar, o Ranger só conta os arquivos e os candidatos, sem IA.</span></li>
        <li>{Icon.files}<span><b>Amostra.</b> Os agentes leem até 30 arquivos escolhidos, não o projeto inteiro.</span></li>
        <li>{Icon.cpu}<span><b>Pode errar.</b> Um segundo agente confere cada achado, e você vê a evidência.</span></li>
      </ul>
    </section>
  );
}

// ==== Etapa 2: padrões com ícone, descrição e quantos candidatos a busca sem IA achou ====
function StepPatterns(p: { scanned: Scan; catalog: Catalog; selected: string[]; setSelected: (v: string[]) => void;
  onBack: () => void; onNext: () => void }) {
  const max = Math.max(...Object.values(p.scanned.candidates), 1);
  const toggle = (n: string) => p.setSelected(p.selected.includes(n) ? p.selected.filter((x) => x !== n)
    : p.selected.length < p.catalog.pick ? [...p.selected, n] : p.selected);
  const repoName = p.scanned.path.split(/[\\/]/).at(-1);
  return (
    <section className="page-step">
      <div className="step-head">
        <div>
          <h1>Quais padrões procurar?</h1>
          <p className="lead">Escolha até {p.catalog.pick}. Os candidatos vêm de uma busca por nomes e estrutura, sem IA: são pistas, não respostas.</p>
        </div>
        <span className="repo-chip">{Icon.folder}<b>{repoName}</b> · {fmt.format(p.scanned.files)} arquivos
          <button className="linkbtn" onClick={p.onBack}>trocar</button></span>
      </div>
      <div className="patterns">
        {p.catalog.patterns.map((pt) => {
          const on = p.selected.includes(pt.name);
          const c = p.scanned.candidates[pt.name] ?? 0;
          const full = !on && p.selected.length >= p.catalog.pick;
          return (
            <button key={pt.name} className={`pcard ${on ? "on" : ""}`} aria-pressed={on} disabled={full} onClick={() => toggle(pt.name)}>
              <span className="picon"><PatternIcon name={pt.name} /></span>
              <span className="ptext"><b>{pt.name}</b><span>{pt.summary}</span></span>
              <span className="pcount" title="arquivos que a busca sem IA apontou">
                <span className="bar"><span style={{ width: `${(c / max) * 100}%` }} /></span>{c} {c === 1 ? "candidato" : "candidatos"}
              </span>
              {on && <span className="ptick">{Icon.check}</span>}
            </button>
          );
        })}
      </div>
      <div className="actionbar">
        <div className="chosen">
          {p.selected.length ? p.selected.map((n) => <span key={n} className="tag"><PatternIcon name={n} size={16} />{n}</span>)
            : <span className="muted">Nenhum padrão escolhido</span>}
        </div>
        <button className="btn primary" disabled={!p.selected.length} onClick={p.onNext}>Revisar e iniciar {Icon.arrow}</button>
      </div>
    </section>
  );
}

// ==== Painel "Antes de começar": o contrato da execução, em números e etiquetas ====
function Contract(p: { scanned: Scan; selected: string[]; status: Status; onClose: () => void; onStart: () => void }) {
  return (
    <div className="pane">
      <div className="pane-head"><h2>Antes de começar</h2><button className="x" onClick={p.onClose} aria-label="Fechar">{Icon.close}</button></div>
      <div className="pane-body">
        <div className="kpis">
          <div className="kpi">{Icon.clock}<b>~5 min</b><span>estimativa; varia com a fila da Groq</span></div>
          <div className="kpi free">{Icon.coin}<b>Grátis</b><span>plano gratuito da Groq</span></div>
          <div className="kpi">{Icon.cpu}<b>~17 mil</b><span>tokens da cota diária de 200 mil</span></div>
        </div>
        <h3>O que vai ser analisado</h3>
        <div className="tags">
          <span className="tag">{Icon.files}até 30 de {fmt.format(p.scanned.files)} arquivos</span>
          {p.selected.map((n) => <span key={n} className="tag brand"><PatternIcon name={n} size={16} />{n}</span>)}
        </div>
        <h3>Modelos de IA</h3>
        <div className="tags">
          <span className="tag model"><b>{p.status.model}</b>forte · planner, verifier, writer, reviewer</span>
          <span className="tag model"><b>{p.status.model_fast}</b>rápido · analyzer</span>
        </div>
        <h3>Quem faz o quê</h3>
        <ol className="mini-agents">
          {STAGES.map((s) => <li key={s.node}><b>{s.name}</b><span className={`brain ${s.brain}`}>{BRAIN_LABEL[s.brain]}</span></li>)}
        </ol>
        <h3>Combinado</h3>
        <ul className="facts small">
          <li>{Icon.stop}<span>Você pode <b>cancelar</b> a qualquer momento; ele para ao fim da etapa atual.</span></li>
          <li>{Icon.shield}<span>Cada achado vem <b>confirmado</b> ou <b>possível</b>, com a evidência no código.</span></li>
        </ul>
      </div>
      <div className="pane-foot">
        <button className="btn ghost" onClick={p.onClose}>Voltar</button>
        <button className="btn primary" onClick={p.onStart}>Iniciar análise {Icon.arrow}</button>
      </div>
    </div>
  );
}

// ==== Etapa 3: os agentes trabalhando ====
function StepWork(p: { job: Job | null; states: ReturnType<typeof stageStates>; onCancel: () => void; onLog: () => void; onBack: () => void }) {
  const [now, setNow] = useState(Date.now() / 1000);
  const [cancelling, setCancelling] = useState(false);
  const active = !p.job || !FINAL.includes(p.job.status);
  useEffect(() => { if (!active) return; const t = setInterval(() => setNow(Date.now() / 1000), 500); return () => clearInterval(t); }, [active]);
  const events = p.job?.events ?? [];
  const tokens = events.reduce((n, e) => n + (e.tokens ?? 0), 0);
  const cur = STAGES.find((s) => p.states[s.node].running.length);
  const done = STAGES.filter((s) => p.states[s.node].done).length;
  const verified = events.filter((e) => e.type === "end" && e.node === "verifier").at(-1);
  const elapsed = p.job ? (p.job.finished ?? now) - p.job.started : 0;
  return (
    <section className="page-step work">
      <div className="step-head">
        <div>
          <h1>{p.job?.status === "done" ? "Tudo pronto" : p.job?.status === "cancelled" ? "Análise cancelada" : p.job?.status === "error" ? "A análise parou" : "Os agentes estão trabalhando"}</h1>
          <p className="lead">Pode trocar de aba: o título da página mostra o progresso.</p>
        </div>
        <div className="stats">
          <span className="tag">{Icon.clock}{duration(elapsed)}</span>
          <span className="tag">{Icon.cpu}{fmt.format(tokens)} tokens</span>
          <span className="tag">{done}/7 etapas</span>
        </div>
      </div>
      <Scene states={p.states} events={events} />
      <div className="nowline" aria-live="polite">
        {cur ? (<><b>{cur.name}</b><span>{p.states[cur.node].running.at(-1)?.detail || cur.does}</span></>)
          : p.job?.status === "done" ? <><b>Concluído</b><span>Abrindo o resultado…</span></>
          : <><b>Preparando</b><span>Na fila para começar…</span></>}
      </div>
      {verified && <p className="partial">{Icon.shield}<span>Resultado parcial: <b>{verified.detail}</b>. O relatório ainda está sendo escrito.</span></p>}
      {p.job?.status === "error" && <div className="alert">{Icon.alert}<span><b>{p.job.error}</b> As etapas com ✓ terminaram antes do erro.</span></div>}
      <div className="workbar">
        <button className="btn ghost" onClick={p.onLog}>{Icon.list}Registro detalhado</button>
        {active ? (
          <button className="btn danger" disabled={cancelling} onClick={() => { setCancelling(true); p.onCancel(); }}>
            {Icon.stop}{cancelling ? "Parando ao fim da etapa…" : "Cancelar"}
          </button>
        ) : p.job?.status !== "done" && <button className="btn primary" onClick={p.onBack}>Voltar aos padrões</button>}
      </div>
    </section>
  );
}

// ==== Etapa 4: resultado; os agentes viram uma linha só, que abre se a pessoa quiser ====
function StepResult(p: { job: Job; states: ReturnType<typeof stageStates>; onLog: () => void; onView: (c: Card, h: Hit) => void; onNew: () => void }) {
  const r = p.job.result!;
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<"achados" | "estudar" | "relatorio" | "custo">("achados");
  const [studyName, setStudyName] = useState(p.job.patterns[0]);
  const [copied, setCopied] = useState(false);
  const hits = r.cards.flatMap((c) => c.patterns);
  const confirmed = hits.filter((h) => h.confidence === "confirmado").length;
  const rejected = r.cards.reduce((n, c) => n + (c.rejected?.length ?? 0), 0);
  const tokens = r.usage.reduce((n, u) => n + u.input + u.output, 0);
  const pending = r.feedback.split("\n").map((l) => l.replace(/^-\s*/, "").trim()).filter(Boolean);
  async function copy() {
    try { await navigator.clipboard.writeText(r.report); setCopied(true); setTimeout(() => setCopied(false), 2000); } catch { /* sem permissão */ }
  }
  return (
    <section className="page-step">
      <div className="step-head">
        <div>
          <h1>Resultado</h1>
          <p className="lead">{p.job.patterns.join(", ")} em <b>{p.job.path.split(/[\\/]/).at(-1)}</b></p>
        </div>
        <div className="stats">
          <button className="btn ghost sm" onClick={copy}>{Icon.copy}{copied ? "Copiado" : "Copiar relatório"}</button>
          <button className="btn ghost sm" onClick={p.onNew}>{Icon.refresh}Nova análise</button>
        </div>
      </div>

      <div className={`summary ${open ? "open" : ""}`}>
        <button className="summary-head" onClick={() => setOpen(!open)} aria-expanded={open}>
          <span className="ok-dot">{Icon.check}</span>
          <b>Verificações concluídas</b>
          <span className="muted">7 agentes · {duration((p.job.finished ?? p.job.started) - p.job.started)} · {fmt.format(tokens)} tokens · {r.revision} revisões</span>
          <span className={`badge ${r.approved ? "ok" : "warn"}`}>{r.approved ? "aprovado pelo revisor" : "não aprovado"}</span>
          <span className="chev">{Icon.chevron}</span>
        </button>
        {open && (
          <ol className="agent-rows">
            {STAGES.map((s) => {
              const st = p.states[s.node];
              return (
                <li key={s.node}><span className="ok-dot sm">{Icon.check}</span><b>{s.name}</b>
                  <span className="muted">{st.last?.type === "end" ? st.last.detail : s.does}</span>
                  {st.done > 1 && <span className="tag xs">{st.done}×</span>}
                  <span className="muted right">{st.tokens ? `${fmt.format(st.tokens)} tokens` : "sem LLM"}</span></li>
              );
            })}
            <li className="logrow"><button className="linkbtn" onClick={p.onLog}>Abrir registro detalhado</button></li>
          </ol>
        )}
      </div>

      {!r.approved && pending.length > 0 && (
        <div className="alert warn">{Icon.alert}<span><b>O revisor terminou com pendências:</b> {pending.join(" · ")}</span></div>
      )}

      <Overview job={p.job} onStudy={(n) => { setStudyName(n); setTab("estudar"); }} />

      <div className="tiles">
        <div className="tile ok"><b>{confirmed}</b><span>confirmados</span></div>
        <div className="tile warn"><b>{hits.length - confirmed}</b><span>possíveis, confira</span></div>
        <div className="tile"><b>{rejected}</b><span>descartados pelo verificador</span></div>
        <div className="tile"><b>{r.cards.length}<small> de {fmt.format(r.files)}</small></b><span>arquivos lidos (amostra)</span></div>
      </div>

      <div className="tabs" role="tablist">
        {([["achados", "Achados", Icon.check], ["estudar", "Estudar", Icon.book], ["relatorio", "Relatório e UML", Icon.files], ["custo", "Custo por agente", Icon.coin]] as const).map(([id, l, ic]) => (
          <button key={id} role="tab" aria-selected={tab === id} className="tab" onClick={() => setTab(id)}>{ic}{l}</button>
        ))}
      </div>
      {tab === "achados" && <Findings job={p.job} onView={p.onView} />}
      {tab === "estudar" && <StudyTab job={p.job} name={studyName} onPick={setStudyName} />}
      {tab === "relatorio" && <ReportTab markdown={r.report} />}
      {tab === "custo" && <Cost job={p.job} />}
    </section>
  );
}

// ==== Visão geral: responde primeiro à pergunta da pessoa (achou ou não o que pedi?) ====
function instancesOf(job: Job, name: string) {
  const cards = job.result!.cards.filter((c) => c.patterns.some((h) => h.name === name));
  const folders = new Set(cards.map((c) => c.path.split("/").slice(0, -1).join("/")));
  const confirmed = cards.some((c) => c.patterns.some((h) => h.name === name && h.confidence === "confirmado"));
  return { cards, instances: folders.size, confirmed };
}

function Overview({ job, onStudy }: { job: Job; onStudy: (name: string) => void }) {
  const r = job.result!;
  const rows = job.patterns.map((name) => ({ name, ...instancesOf(job, name) }));
  const missing = rows.filter((x) => !x.cards.length);
  return (
    <section className="overview" aria-label="Visão geral">
      <h2>Visão geral</h2>
      {missing.length === rows.length && (
        <p className="ov-alert">{Icon.alert}<span><b>{rows.length === 1 ? `${rows[0].name} não foi encontrado` : "Nenhum dos padrões escolhidos foi encontrado"}</b> nos {r.cards.length} arquivos lidos de {fmt.format(r.files)}. Isso não prova que não exista no projeto: a análise lê uma amostra dos arquivos mais promissores.</span></p>
      )}
      <ul className="ov-list">
        {rows.map((x) => (
          <li key={x.name} className={x.cards.length ? "found" : "missing"}>
            <span className="picon">{<PatternIcon name={x.name} />}</span>
            <b>{x.name}</b>
            {x.cards.length ? (
              <span className={`badge ${x.confirmed ? "ok" : "warn"}`}>{x.confirmed ? "Encontrado" : "Possível"}</span>
            ) : <span className="badge off">Não encontrado</span>}
            <span className="muted">{x.cards.length ? `${x.instances} ${x.instances === 1 ? "instância" : "instâncias"} · ${x.cards.length} ${x.cards.length === 1 ? "classe" : "classes"}` : "nenhuma classe com esse papel na amostra"}</span>
            <button className="linkbtn right" onClick={() => onStudy(x.name)}>{Icon.book}Estudar</button>
          </li>
        ))}
      </ul>
    </section>
  );
}

// ==== Relatório: diagramas UML ficam fechados para quem não quer ver ====
function ReportTab({ markdown }: { markdown: string }) {
  const at = markdown.indexOf("## Diagramas UML");
  const text = at < 0 ? markdown : markdown.slice(0, at);
  const uml = at < 0 ? "" : markdown.slice(at).replace(/^## Diagramas UML\n+/, "");
  const count = (uml.match(/```mermaid/g) ?? []).length;
  return (
    <div className="report">
      <Report markdown={text} />
      {uml && (
        <details className="uml">
          <summary>{Icon.chevron}<b>Diagramas UML</b><span className="muted">{count} {count === 1 ? "diagrama" : "diagramas"} · clique para abrir</span></summary>
          <Report markdown={uml} />
        </details>
      )}
    </div>
  );
}

// ==== Estudar: o padrão explicado (slides da disciplina) com o exemplo tirado do próprio código analisado ====
function StudyTab({ job, name, onPick }: { job: Job; name: string; onPick: (n: string) => void }) {
  const s = STUDY[name];
  const { cards } = instancesOf(job, name);
  const pick = cards.find((c) => c.patterns.some((h) => h.name === name && h.role === s?.keyRole)) ?? cards[0];
  const hit = pick?.patterns.find((h) => h.name === name);
  const [code, setCode] = useState<string | null>(null);
  const [shown, setShown] = useState<Record<number, boolean>>({});
  useEffect(() => {
    setShown({});
    if (!pick) { setCode(null); return; }
    setCode("Carregando…");
    getFile(job.id, pick.path).then((f) => setCode(f.code)).catch(() => setCode(null));
  }, [job.id, name, pick?.path]);
  if (!s) return <p className="muted">Sem material de estudo para {name}.</p>;
  const roleOf = (role: string) => cards.filter((c) => c.patterns.some((h) => h.name === name && h.role === role)).map((c) => c.path.split("/").at(-1)!.replace(/\.\w+$/, ""));
  const source = code ?? s.exemploSlide;
  return (
    <div className="study">
      {job.patterns.length > 1 && (
        <div className="chips" role="tablist">
          {job.patterns.map((n) => <button key={n} role="tab" aria-selected={n === name} className="chip" onClick={() => onPick(n)}><PatternIcon name={n} size={16} />{n}</button>)}
        </div>
      )}
      <header className="study-head">
        <span className="picon big">{<PatternIcon name={name} size={32} />}</span>
        <div><h2>{name}</h2><p className="muted"><span className="tag xs">{s.tipo}</span> Fonte: {s.aula}</p></div>
      </header>
      <p className="idea">{s.ideia}</p>
      <div className="study-grid">
        <section><h3>Quando usar</h3><p>{s.quando}</p></section>
        <section><h3>Como reconhecer no código</h3><ul>{s.reconhecer.map((t) => <li key={t}>{t}</li>)}</ul></section>
      </div>
      <section>
        <h3>Papéis {cards.length ? "e quem faz cada um neste projeto" : ""}</h3>
        <table className="roles"><tbody>
          {s.papeis.map(([role, does]) => {
            const who = roleOf(role);
            return <tr key={role}><td><b>{role}</b></td><td>{does}</td>{cards.length > 0 && <td>{who.length ? who.map((w) => <code key={w}>{w}</code>) : <span className="muted">não identificado</span>}</td>}</tr>;
          })}
        </tbody></table>
      </section>
      <section>
        <h3>Exemplo no código</h3>
        <p className="muted small">{pick && code ? <>Trecho de <code>{pick.path.split("/").at(-1)}</code> ({hit?.role}), encontrado neste repositório. As linhas marcadas são as que fazem o padrão funcionar.</> : <>{name} não foi encontrado neste repositório, então o exemplo abaixo é o dos slides.</>}</p>
        <pre className="codebox study-code">{source.split("\n").map((l, i) => (
          <div key={i} className={s.marcar.test(l) ? "hit" : undefined}><span className="ln">{i + 1}</span>{l}</div>
        ))}</pre>
      </section>
      <p className="pegadinha">{Icon.alert}<span><b>Pegadinha de prova:</b> {s.pegadinha}</span></p>
      <section>
        <h3>Teste rápido</h3>
        <ol className="quiz">
          {s.quiz.map(([q, a], i) => (
            <li key={q}><b>{q}</b>
              {shown[i] ? <p>{a}</p> : <button className="btn ghost sm" onClick={() => setShown({ ...shown, [i]: true })}>Mostrar resposta</button>}
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}

function Findings({ job, onView }: { job: Job; onView: (c: Card, h: Hit) => void }) {
  const [vote, setVote] = useState<Record<string, "up" | "down">>({});
  const [why, setWhy] = useState<Record<string, string>>({});
  const cards = job.result!.cards;
  const any = cards.some((c) => c.patterns.length);
  return (
    <div className="findings">
      {any && <p className="contest-hint">{Icon.down}<span><b>Discorda de algum achado?</b> Clique no 👎 ao lado dele para contestar e diga o porquê. O achado fica marcado como contestado.</span></p>}
      {job.patterns.map((name) => {
        const rows = cards.flatMap((card) => card.patterns.filter((h) => h.name === name).map((hit) => ({ card, hit })));
        const groups = Object.entries(Object.groupBy(rows, (x) => x.card.path.split("/").slice(0, -1).join("/")));
        const dropped = cards.flatMap((card) => (card.rejected ?? []).filter((t) => t.startsWith(name)).map((text) => ({ card, text })));
        return (
          <section key={name} className="fpattern">
            <h2><span className="picon">{<PatternIcon name={name} />}</span>{name}
              <span className="muted">{groups.length ? `${groups.length} ${groups.length === 1 ? "instância" : "instâncias"}` : "nenhuma instância na amostra"}</span></h2>
            {groups.map(([folder, items]) => (
              <div key={folder} className="instance">
                <p className="folder">{folder}/</p>
                {items!.map(({ card, hit }) => {
                  const k = card.path + hit.name;
                  return (
                    <div key={k} className={`finding ${vote[k] === "down" ? "contested" : ""}`}>
                      <div className="fmain">
                        <div className="frow">
                          <code className="fname">{card.path.split("/").at(-1)}</code>
                          <span className="tag xs">{hit.role}</span>
                          <span className={`badge ${hit.confidence === "confirmado" ? "ok" : "warn"}`}>{hit.confidence === "confirmado" ? "Confirmado" : "Possível"}</span>
                          {vote[k] === "down" && <span className="badge off">você contestou</span>}
                        </div>
                        <p className="evidence"><mark>Evidência</mark> {hit.evidence}</p>
                        {vote[k] === "down" && (
                          <label className="why">Por que está errado? <span className="muted">(opcional)</span>
                            <input value={why[k] ?? ""} placeholder="Ex.: é só uma interface, não tem troca de estado" onChange={(e) => setWhy({ ...why, [k]: e.target.value })} />
                          </label>
                        )}
                      </div>
                      <div className="factions">
                        <span className="muted xs">Está certo?</span>
                        <button className={`vote ${vote[k] === "up" ? "on" : ""}`} aria-label="Sim, está certo" onClick={() => setVote({ ...vote, [k]: "up" })}>{Icon.up}</button>
                        <button className={`vote ${vote[k] === "down" ? "on" : ""}`} aria-label="Não, está errado (contestar)" title="Contestar este achado" onClick={() => setVote({ ...vote, [k]: "down" })}>{Icon.down}</button>
                        <button className="btn ghost sm" onClick={() => onView(card, hit)}>{Icon.code}Ver código</button>
                      </div>
                    </div>
                  );
                })}
              </div>
            ))}
            {dropped.length > 0 && (
              <details className="dropped"><summary>{dropped.length} {dropped.length === 1 ? "citação descartada" : "citações descartadas"} pelo verificador</summary>
                <ul>{dropped.map(({ card, text }) => <li key={card.path}><code>{card.path.split("/").at(-1)}</code> {text.slice(name.length).replace(/^:\s*/, "")}</li>)}</ul>
              </details>
            )}
          </section>
        );
      })}
    </div>
  );
}

function Cost({ job }: { job: Job }) {
  const u = job.result!.usage;
  const rows = STAGES.map((s) => { const c = u.filter((x) => x.node === s.node); return { s, n: c.length, t: c.reduce((a, b) => a + b.input + b.output, 0) }; });
  const total = rows.reduce((a, r) => a + r.t, 0) || 1;
  return (
    <div className="cost">
      {rows.map((r) => (
        <div key={r.s.node} className="crow">
          <b>{r.s.name}</b><span className={`brain ${r.s.brain}`}>{BRAIN_LABEL[r.s.brain]}</span>
          <span className="cbar"><span style={{ width: `${(r.t / total) * 100}%` }} /></span>
          <span className="num">{r.t ? `${fmt.format(r.t)} tokens · ${r.n} ${r.n === 1 ? "chamada" : "chamadas"}` : "sem LLM"}</span>
        </div>
      ))}
      <p className="muted">Total: {fmt.format(total)} tokens, dentro do plano gratuito da Groq.</p>
    </div>
  );
}

function Log({ job, onClose }: { job: Job | null; onClose: () => void }) {
  const ev = job?.events ?? [];
  return (
    <div className="pane">
      <div className="pane-head"><h2>Registro detalhado</h2><button className="x" onClick={onClose} aria-label="Fechar">{Icon.close}</button></div>
      <ol className="pane-body log">
        {ev.map((e, i) => (
          <li key={i} className={e.type}>
            <span className="t">{duration(e.at - (job?.started ?? e.at))}</span>
            <span className="n">{e.type === "start" ? "▶" : "■"} {e.node}</span>
            <span className="d">{e.detail}{e.tokens ? ` · ${fmt.format(e.tokens)} tokens` : ""}</span>
          </li>
        ))}
        {!ev.length && <li className="muted">Nada ainda.</li>}
      </ol>
    </div>
  );
}

function Code({ job, card, hit, onClose }: { job: Job; card: Card; hit: Hit; onClose: () => void }) {
  const [code, setCode] = useState<string | null>(null);
  const name = card.path.split("/").at(-1)!.replace(/\.\w+$/, "");
  useEffect(() => { getFile(job.id, card.path).then((f) => setCode(f.code)).catch(() => setCode("")); }, [job.id, card.path]);
  useEffect(() => { document.querySelector(".hit")?.scrollIntoView({ block: "center" }); }, [code]);
  const decl = new RegExp(`\\b(class|interface|enum)\\s+${name}\\b`);
  return (
    <div className="pane wide">
      <div className="pane-head"><div><h2><code>{card.path.split("/").at(-1)}</code></h2>
        <p className="muted small">{hit.name} · {hit.role} · {hit.evidence}</p></div>
        <button className="x" onClick={onClose} aria-label="Fechar">{Icon.close}</button></div>
      <pre className="pane-body codebox">{(code ?? "Carregando…").split("\n").map((l, i) => (
        <div key={i} className={decl.test(l) ? "hit" : undefined}><span className="ln">{i + 1}</span>{l}</div>
      ))}</pre>
    </div>
  );
}

function HistoryPage({ jobs, onOpen, onNew }: { jobs: JobSummary[]; onOpen: (id: string) => void; onNew: () => void }) {
  const label: Record<string, string> = { done: "concluída", error: "com erro", cancelled: "cancelada", running: "rodando" };
  return (
    <section className="page-step">
      <div className="step-head"><div><h1>Análises anteriores</h1>
        <p className="lead">Reabra um resultado sem gastar tokens de novo.</p></div>
        <button className="btn primary" onClick={onNew}>{Icon.refresh}Nova análise</button></div>
      {!jobs.length ? (
        <div className="empty">{Icon.history}<b>Nenhuma análise ainda</b><span>Quando você rodar a primeira, ela aparece aqui.</span></div>
      ) : (
        <ul className="hist">
          {jobs.map((j) => (
            <li key={j.id}>
              <div className="hicons">{j.patterns.map((n) => <span key={n} title={n}><PatternIcon name={n} size={20} /></span>)}</div>
              <div className="hmain"><b>{j.path.split(/[\\/]/).at(-1)}</b>
                <span className="muted">{new Date(j.started * 1000).toLocaleString("pt-BR")} · {j.patterns.join(", ")}</span></div>
              <span className={`badge ${j.status === "done" ? "ok" : "off"}`}>{label[j.status] ?? j.status}</span>
              <span className="muted">{fmt.format(j.tokens)} tokens</span>
              <button className="btn ghost sm" onClick={() => onOpen(j.id)}>Abrir</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function KeyPage({ status, onSaved }: { status: Status; onSaved: () => void }) {
  const [key, setKey] = useState("");
  const [err, setErr] = useState("");
  return (
    <section className="page-step narrow">
      <h1>Chave da API</h1>
      <p className="lead">Os agentes usam modelos da Groq, que tem plano gratuito. {status.online
        ? "Cada pessoa usa a própria chave: ela fica salva só neste navegador e vai junto com cada análise. O servidor não guarda."
        : "A chave fica salva só neste computador."}</p>
      <div className={`keystate ${status.has_key ? "ok" : ""}`}>
        {status.has_key ? Icon.check : Icon.key}
        <span>{status.has_key ? <>Chave configurada, termina em <code>…{status.key_hint}</code></> : "Nenhuma chave configurada ainda"}</span>
      </div>
      <form className="keyform" onSubmit={async (e) => { e.preventDefault(); setErr(""); try { await saveKey(key); setKey(""); onSaved(); } catch (x) { setErr((x as Error).message); } }}>
        <label htmlFor="k">{status.has_key ? "Trocar a chave" : "Cole sua chave"}</label>
        <div className="row"><input id="k" type="password" value={key} onChange={(e) => setKey(e.target.value)} placeholder="gsk_…" required />
          <button className="btn primary">Salvar</button></div>
        {err && <p className="err">{err}</p>}
        {status.online && status.has_key && (
          <p className="muted small"><button type="button" className="linkbtn" onClick={() => { forgetKey(); onSaved(); }}>Apagar a chave deste navegador</button></p>
        )}
        <p className="muted small">Não tem? Crie grátis em <a href="https://console.groq.com/keys" target="_blank" rel="noreferrer">console.groq.com/keys</a>.</p>
      </form>
      <h3>Modelos configurados</h3>
      <div className="tags">
        <span className="tag model"><b>{status.model}</b>forte</span>
        <span className="tag model"><b>{status.model_fast}</b>rápido</span>
        <span className="tag">via Groq</span>
      </div>
    </section>
  );
}

