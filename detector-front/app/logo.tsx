// Marca Ranger, logo "Trilha": três classes em UML subindo como pegadas, ligadas por um rastro pontilhado.
// A última, preenchida, é onde o rastro leva: o padrão encontrado.
export default function Logo({ size = 40 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" role="img" aria-label="Ranger" fill="none"
      stroke="var(--ink-logo)" strokeWidth="2.6" strokeLinejoin="round" strokeLinecap="round">
      <path d="M20 45l5.5-6.5M41 25l5.5-6.5" strokeDasharray="0.1 4" />
      <rect x="3" y="46" width="15" height="12" rx="1.6" /><path d="M3 50h15" />
      <rect x="24.5" y="26" width="15" height="12" rx="1.6" /><path d="M24.5 30h15" />
      <rect x="46" y="6" width="15" height="12" rx="1.6" fill="var(--ink-logo)" />
    </svg>
  );
}
