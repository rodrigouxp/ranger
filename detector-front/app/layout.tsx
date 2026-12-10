import type { Metadata } from "next";
import "./ui/style.css";

export const metadata: Metadata = {
  title: "Lupa: detector de design patterns",
  description: "Sete agentes de IA leem um projeto e apontam onde aparecem os design patterns escolhidos, com evidência e UML",
};

// Fontes da identidade visual: Space Grotesk (títulos), Inter (texto) e JetBrains Mono (código)
const FONTS = "https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;600;700&family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;600&display=swap";

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="pt-BR">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="" />
        <link rel="stylesheet" href={FONTS} />
      </head>
      <body><div id="root">{children}</div></body>
    </html>
  );
}
