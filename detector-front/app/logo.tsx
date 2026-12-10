// Marca Lupa: uma lente sobre um pequeno diagrama de classes (3 caixas ligadas), com a caixa achada marcada
// pela cor de marca-texto, a mesma que destaca a classe no "Ver código".
export default function Logo({ size = 40 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" role="img" aria-label="Lupa">
      <circle cx="20" cy="20" r="15" fill="var(--lens)" stroke="var(--brand)" strokeWidth="4" />
      <rect x="15" y="9.5" width="10" height="7" rx="1.5" fill="var(--mark)" stroke="var(--ink-logo)" strokeWidth="1.6" />
      <rect x="9" y="23.5" width="9" height="6.5" rx="1.5" fill="none" stroke="var(--ink-logo)" strokeWidth="1.6" />
      <rect x="22" y="23.5" width="9" height="6.5" rx="1.5" fill="none" stroke="var(--ink-logo)" strokeWidth="1.6" />
      <path d="M20 16.5v3.5M13.5 20h13M13.5 20v3.5M26.5 20v3.5" fill="none" stroke="var(--ink-logo)" strokeWidth="1.6" />
      <path d="M31 31l10 10" stroke="var(--brand)" strokeWidth="6" strokeLinecap="round" />
    </svg>
  );
}
