import Analyzer from "./analyzer";
import { BRAIN_LABEL, STAGES } from "./lib/stages";
import Logo from "./logo";

export default function Home() {
  return (
    <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-8 sm:px-6 sm:py-12">
      <header className="mb-8">
        <div className="flex items-center gap-3">
          <Logo size={48} />
          <div>
            <h1 className="font-display text-3xl font-bold tracking-tight sm:text-4xl">Lupa</h1>
            <p className="text-sm text-muted">Detector de design patterns com agentes de IA</p>
          </div>
        </div>
        <p className="mt-4 text-muted">
          Sete agentes leem um projeto e apontam onde aparecem os design patterns que você escolher, com o papel de cada
          classe, a evidência no código e diagramas UML. Cada achado vem com o recibo, para você conferir.
        </p>

        {/* capacidades e limites, antes do primeiro uso (Microsoft HAX, diretrizes 1 e 2) */}
        <details className="mt-4 rounded-xl border border-border bg-surface p-4 text-sm">
          <summary className="cursor-pointer font-medium">Como funciona e o que ele não faz</summary>
          <ol className="mt-3 grid gap-2 sm:grid-cols-2">
            {STAGES.map((s, i) => (
              <li key={s.node} className="flex gap-2">
                <span className="text-muted">{i + 1}.</span>
                <span>
                  <b>{s.name}</b> <span className="text-xs text-muted">({BRAIN_LABEL[s.brain]})</span>: {s.does}.
                </span>
              </li>
            ))}
          </ol>
          <ul className="mt-3 list-disc pl-5 text-muted">
            <li>Lê uma amostra de até 30 arquivos, não o projeto inteiro: o resultado diz quantos leu.</li>
            <li>Só procura os 10 padrões do catálogo, até 3 por vez (limite da cota gratuita da Groq).</li>
            <li>Pode errar. Um segundo agente confere cada achado, e você vê a evidência para conferir também.</li>
          </ul>
        </details>
      </header>
      <Analyzer />
    </main>
  );
}
