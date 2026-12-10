import type { AgentEvent } from "./api";

// Os 7 agentes do grafo (analyze-repo/graph.py), na ordem em que rodam pela primeira vez.
// "brain" diz se o nó usa LLM: o usuário entende onde está o custo e onde pode haver erro de modelo.
export type Stage = { node: string; name: string; does: string; brain: "forte" | "rápido" | "código" | "misto" };

export const STAGES: Stage[] = [
  { node: "scanner", name: "Scanner", does: "Lista os arquivos e marca candidatos por nome e estrutura", brain: "código" },
  { node: "planner", name: "Planner", does: "Escolhe até 30 arquivos para ler", brain: "forte" },
  { node: "analyzer", name: "Analyzer", does: "Lê os arquivos em lotes e preenche uma ficha por arquivo", brain: "rápido" },
  { node: "verifier", name: "Verifier", does: "Relê o código e confirma, rebaixa ou descarta cada padrão", brain: "forte" },
  { node: "writer", name: "Writer", does: "Escreve o relatório a partir das fichas verificadas", brain: "forte" },
  { node: "reviewer", name: "Reviewer", does: "Confere o relatório; pode pedir mais arquivos ou reescrita", brain: "misto" },
  { node: "diagrammer", name: "Diagrammer", does: "Desenha um diagrama de classes por instância", brain: "código" },
];

export const BRAIN_LABEL: Record<Stage["brain"], string> = {
  forte: "modelo forte",
  rápido: "modelo rápido",
  código: "sem LLM",
  misto: "código + modelo forte",
};

export type StageState = {
  running: AgentEvent[];   // tarefas começadas e ainda não terminadas (o analyzer roda em lotes)
  done: number;            // quantas vezes terminou (o reviewer pode fazer o grafo voltar)
  tokens: number;
  last?: AgentEvent;       // último evento, para a frase de status
};

// Junta os eventos da API num estado por agente
export function stageStates(events: AgentEvent[]): Record<string, StageState> {
  const states: Record<string, StageState> = {};
  for (const s of STAGES) states[s.node] = { running: [], done: 0, tokens: 0 };
  for (const e of events) {
    const st = states[e.node];
    if (!st) continue;
    if (e.type === "start") st.running.push(e);
    else {
      st.running = st.running.filter((r) => r.task !== e.task);
      st.done += 1;
      st.tokens += e.tokens ?? 0;
    }
    st.last = e;
  }
  return states;
}

export const fmt = new Intl.NumberFormat("pt-BR");

export function duration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`;
}
