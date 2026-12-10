// Ícones em traço (24 px) desenhados para o Ranger: um por padrão, mais os da interface.
// Cada ícone de padrão mostra a estrutura do padrão, não um objeto qualquer: ajuda a reconhecer de relance.
import type { ReactNode } from "react";

function Svg({ children, size = 24 }: { children: ReactNode; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {children}
    </svg>
  );
}

export const PATTERN_ICONS: Record<string, ReactNode> = {
  // máquina de estados: três estados ligados em ciclo
  State: (<><circle cx="6" cy="7" r="2.6" /><circle cx="18" cy="7" r="2.6" /><circle cx="12" cy="18" r="2.6" />
    <path d="M8.8 7h6.4M16.6 9.4l-3.2 6.2M10.6 15.6 7.4 9.4" /><path d="m13.6 5.6 1.6 1.4-1.6 1.4" /></>),
  // fachada: um frontão sobre várias colunas
  Facade: (<><path d="M3 9.5 12 4l9 5.5" /><path d="M4 9.5h16" /><path d="M6 12v6M10 12v6M14 12v6M18 12v6" /><path d="M3.5 20.5h17" /></>),
  // corrente de elos
  "Chain of Responsibility": (<><rect x="2.5" y="9" width="8" height="6" rx="3" /><rect x="13.5" y="9" width="8" height="6" rx="3" /><path d="M8 12h8" /></>),
  // árvore: um nó com dois filhos e folhas
  Composite: (<><rect x="9" y="3" width="6" height="4.5" rx="1" /><rect x="3" y="16.5" width="6" height="4.5" rx="1" />
    <rect x="15" y="16.5" width="6" height="4.5" rx="1" /><path d="M12 7.5v4.5M6 16.5V12h12v4.5" /></>),
  // olho que observa
  Observer: (<><path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z" /><circle cx="12" cy="12" r="3" /></>),
  // camadas que envolvem o objeto
  Decorator: (<><rect x="3" y="3" width="18" height="18" rx="3" /><rect x="6.5" y="6.5" width="11" height="11" rx="2" /><rect x="10" y="10" width="4" height="4" rx="1" /></>),
  // caminho que se divide em algoritmos alternativos
  Strategy: (<><path d="M4 12h5" /><path d="M9 12c3 0 4-5 8-5M9 12c3 0 4 5 8 5" /><path d="m15.5 5 2 2-2 2M15.5 15l2 2-2 2" /><circle cx="4" cy="12" r="1.5" /></>),
  // tomada adaptadora
  Adapter: (<><path d="M8 3v4M16 3v4" /><path d="M5.5 7h13v4a6.5 6.5 0 0 1-13 0V7Z" /><path d="M12 17.5V21" /></>),
  // uma única instância
  Singleton: (<><circle cx="12" cy="12" r="8.5" /><path d="M10.5 9 12.5 7.5V16.5" /><path d="M10.5 16.5h4" /></>),
  // pedido virando objeto executável
  Command: (<><rect x="3" y="4" width="18" height="16" rx="3" /><path d="m7.5 9 3 3-3 3M12.5 15h4" /></>),
};

export function PatternIcon({ name, size = 24 }: { name: string; size?: number }) {
  return <Svg size={size}>{PATTERN_ICONS[name] ?? <circle cx="12" cy="12" r="8" />}</Svg>;
}

export const Icon = {
  home: <Svg><path d="M4 11 12 4l8 7" /><path d="M6 10v10h12V10" /></Svg>,
  search: <Svg><circle cx="11" cy="11" r="6.5" /><path d="m16 16 4.5 4.5" /></Svg>,
  history: <Svg><path d="M3.5 12a8.5 8.5 0 1 0 2.5-6" /><path d="M3 4v4h4" /><path d="M12 8v4l3 2" /></Svg>,
  key: <Svg><circle cx="8" cy="15" r="4" /><path d="m11 12 8-8M16 7l2 2M14 9l2 2" /></Svg>,
  folder: <Svg><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z" /></Svg>,
  github: <Svg><path d="M9 19c-4 1.3-4-2-6-2.5M15 21v-3.5a3 3 0 0 0-.9-2.3c3-.3 6-1.5 6-6.5a5 5 0 0 0-1.4-3.5 4.6 4.6 0 0 0-.1-3.5s-1.1-.3-3.6 1.4a12.4 12.4 0 0 0-6.5 0C6 1.4 4.9 1.7 4.9 1.7a4.6 4.6 0 0 0-.1 3.5A5 5 0 0 0 3.4 8.7c0 5 3 6.2 6 6.5a3 3 0 0 0-.9 2.3V21" /></Svg>,
  check: <Svg><path d="m5 12.5 4.5 4.5L19 7.5" /></Svg>,
  clock: <Svg><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /></Svg>,
  coin: <Svg><circle cx="12" cy="12" r="8.5" /><path d="M14.5 9.5c-.5-1-1.5-1.5-2.5-1.5-1.5 0-2.5.8-2.5 2s1 1.7 2.5 2 2.5.8 2.5 2-1 2-2.5 2c-1 0-2-.5-2.5-1.5M12 6.5V8M12 16v1.5" /></Svg>,
  cpu: <Svg><rect x="6" y="6" width="12" height="12" rx="2" /><rect x="9.5" y="9.5" width="5" height="5" rx="1" /><path d="M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3" /></Svg>,
  files: <Svg><path d="M8 3h7l4 4v11a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z" /><path d="M15 3v4h4" /></Svg>,
  alert: <Svg><path d="M12 4 2.8 19.5h18.4Z" /><path d="M12 10v4M12 17h.01" /></Svg>,
  list: <Svg><path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01" /></Svg>,
  close: <Svg><path d="M6 6l12 12M18 6 6 18" /></Svg>,
  copy: <Svg><rect x="8" y="8" width="12" height="12" rx="2" /><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" /></Svg>,
  up: <Svg><path d="M7 11.5V20H4v-8.5ZM7 11.5 11 4c1.5 0 2.5 1 2.2 2.5L12.5 10h5.3a2 2 0 0 1 2 2.4l-1.3 6A2 2 0 0 1 16.5 20H7" /></Svg>,
  down: <Svg><path d="M17 12.5V4h3v8.5ZM17 12.5 13 20c-1.5 0-2.5-1-2.2-2.5l.7-3.5H6.2a2 2 0 0 1-2-2.4l1.3-6A2 2 0 0 1 7.5 4H17" /></Svg>,
  code: <Svg><path d="m8 8-4 4 4 4M16 8l4 4-4 4M13.5 5l-3 14" /></Svg>,
  arrow: <Svg><path d="M5 12h14M13 6l6 6-6 6" /></Svg>,
  back: <Svg><path d="M19 12H5M11 6l-6 6 6 6" /></Svg>,
  chevron: <Svg><path d="m9 6 6 6-6 6" /></Svg>,
  stop: <Svg><rect x="6" y="6" width="12" height="12" rx="2" /></Svg>,
  refresh: <Svg><path d="M20 11.5A8 8 0 0 0 6.3 6.3L4 8.5" /><path d="M4 4v4.5h4.5" /><path d="M4 12.5a8 8 0 0 0 13.7 5.2L20 15.5" /><path d="M20 20v-4.5h-4.5" /></Svg>,
  book: <Svg><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5Z" /><path d="M4 20.5A2.5 2.5 0 0 0 6.5 23H20v-5" /></Svg>,
  shield: <Svg><path d="M12 3 4.5 6v6c0 4.5 3.2 7.8 7.5 9 4.3-1.2 7.5-4.5 7.5-9V6Z" /><path d="m9 12 2 2 4-4" /></Svg>,
};
