import type { Metadata } from "next";
import "./ui/style.css";

export const metadata: Metadata = {
  title: "Ranger: detector de design patterns",
  description: "Sete agentes de IA leem um projeto e apontam onde aparecem os design patterns escolhidos, com evidência e UML",
};

// Fontes da identidade visual: IBM Plex Sans Condensed (títulos), Inter (texto) e IBM Plex Mono (código)
const FONTS = "https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+Condensed:wght@500;600;700&family=Inter:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500;600&display=swap";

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
