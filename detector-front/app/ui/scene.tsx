// Linha de montagem dos 7 agentes: cada um é um bonequinho na sua mesa. Quem está trabalhando digita;
// quem terminou descansa com um ✓; a ficha (o trabalho) anda de mesa em mesa, e volta quando o revisor
// devolve o trabalho. A posição da ficha vem dos eventos reais da API, não de um temporizador.
import type { AgentEvent } from "../lib/api";
import { STAGES, type StageState } from "../lib/stages";
import { Icon } from "./icons";

const COLOR: Record<string, string> = { forte: "var(--brand)", rápido: "#2fa4e7", código: "#7a8196", misto: "#5b5fe0" };

export default function Scene({ states, events }: { states: Record<string, StageState>; events: AgentEvent[] }) {
  const running = STAGES.findIndex((s) => states[s.node].running.length);
  const lastNode = events.at(-1)?.node;
  const at = running >= 0 ? running : Math.max(0, STAGES.findIndex((s) => s.node === lastNode));
  return (
    <div className="scene" role="img" aria-label={`Agente ${STAGES[at].name} com a ficha`}>
      <div className="belt" />
      <div className="paper" style={{ left: `calc(${((at + 0.5) / STAGES.length) * 100}% - 13px)` }}>
        {Icon.files}
      </div>
      {STAGES.map((s) => {
        const st = states[s.node];
        const state = st.running.length ? "work" : st.done ? "done" : "wait";
        return (
          <div key={s.node} className={`station ${state}`}>
            <svg viewBox="0 0 64 70" className="buddy" aria-hidden="true">
              <ellipse cx="32" cy="66" rx="22" ry="3" className="shadow" />
              <g className="body">
                <rect x="17" y="30" width="30" height="26" rx="10" fill={COLOR[s.brain]} />
                <circle cx="32" cy="19" r="11" fill="#ffe2c2" stroke="#12141c" strokeWidth="1.5" />
                <path d="M21.5 16c1-6 5.5-8.5 10.5-8.5S41.5 10 42.5 16c-3-2-6-2.6-10.5-2.6S24.5 14 21.5 16Z" fill="#12141c" />
                {state === "wait" ? (
                  <path d="M26.5 21h4M33.5 21h4" stroke="#12141c" strokeWidth="1.6" strokeLinecap="round" />
                ) : (
                  <>
                    <circle cx="28.5" cy="20.5" r="1.4" fill="#12141c" />
                    <circle cx="35.5" cy="20.5" r="1.4" fill="#12141c" />
                  </>
                )}
                {state === "done" && <path d="M28.5 25c1.8 1.6 5.2 1.6 7 0" stroke="#12141c" strokeWidth="1.4" fill="none" strokeLinecap="round" />}
              </g>
              <g className="arms">
                <path d="M19 42 13 50M45 42l6 8" stroke={COLOR[s.brain]} strokeWidth="5" strokeLinecap="round" />
              </g>
              <rect x="8" y="50" width="48" height="6" rx="2" className="tbl" />
              <rect x="22" y="41" width="20" height="10" rx="1.5" className="laptop" />
            </svg>
            {state === "work" && <span className="bubble">···</span>}
            {state === "done" && <span className="tick">{Icon.check}</span>}
            {state === "wait" && <span className="zz">z</span>}
            <span className="sname">{s.name}</span>
            {st.done > 1 && <span className="again">{st.done}×</span>}
          </div>
        );
      })}
    </div>
  );
}
