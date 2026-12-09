"use client";

import { useEffect, useId, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

// Relatório em Markdown; blocos ```mermaid viram diagramas
export default function Report({ markdown }: { markdown: string }) {
  return (
    <article className="report">
      <Markdown
        remarkPlugins={[remarkGfm]}
        components={{
          code({ className, children }) {
            const code = String(children).trim();
            if (className === "language-mermaid") return <Diagram chart={code} />;
            return <code className={className}>{children}</code>;
          },
          // tabelas largas rolam na horizontal em telas pequenas
          table: ({ children }) => (
            <div className="overflow-x-auto">
              <table>{children}</table>
            </div>
          ),
        }}
      >
        {markdown}
      </Markdown>
    </article>
  );
}

function Diagram({ chart }: { chart: string }) {
  const id = "d" + useId().replace(/[^\w]/g, "");
  const [svg, setSvg] = useState("");

  useEffect(() => {
    let active = true;
    import("mermaid").then(async ({ default: mermaid }) => {
      const dark = window.matchMedia("(prefers-color-scheme: dark)").matches;
      mermaid.initialize({ startOnLoad: false, theme: dark ? "dark" : "default" });
      try {
        const { svg } = await mermaid.render(id, chart);
        if (active) setSvg(svg);
      } catch {
        if (active) setSvg(`<pre>${chart.replace(/</g, "&lt;")}</pre>`);   // diagrama inválido: mostra o código
      }
    });
    return () => {
      active = false;
    };
  }, [id, chart]);

  // span: o bloco de código do Markdown vem dentro de <pre>, que não aceita <div>
  return <span className="diagram" dangerouslySetInnerHTML={{ __html: svg }} />;
}
