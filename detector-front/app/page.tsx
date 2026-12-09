import Analyzer from "./analyzer";

export default function Home() {
  return (
    <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-8 sm:px-6 sm:py-12">
      <header className="mb-8">
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Detector de design patterns</h1>
        <p className="mt-2 text-muted">
          Informe a pasta de um projeto, escolha 3 patterns e os agentes geram um relatório com o papel de cada classe,
          a evidência no código e diagramas UML.
        </p>
      </header>
      <Analyzer />
    </main>
  );
}
