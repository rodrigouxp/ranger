from groq import Groq
import repository as tools
import json
import inspect

class Agent:
    tool_declarations = [
        {
            "type": "function",
            "function": {
                "name": "list_files",
                "description": "Lista arquivos e diretórios em um caminho do repositório",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Caminho relativo ao diretório raiz"}
                    },
                    "required": []
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": "Lê o conteúdo de um arquivo do repositório",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Caminho relativo ao arquivo"}
                    },
                    "required": ["path"]
                }
            }
        }
    ]

    def __init__(self, key: str, repository: tools.Repository, model: str):
        self.client = Groq(api_key=key)
        self.model = model
        self.repository = repository

        self.FUNCTIONS = {
            "list_files": self.repository.list_files,
            "read_file": self.repository.read_file
        }

    def run_agent(self, user_prompt: str, safety_limit: int = 100, compact_every: int = 4):
        system_instruction = (
            "Você é um agente de engenharia reversa de software. "
            "Você tem acesso a um repositório de código através das ferramentas "
            "list_files e read_file. "
            "Você NUNCA deve pedir ao usuário para colar código ou enviar arquivos. "
            "Explore a estrutura de pastas rapidamente com chamadas de list_files, "
            "e comece a ler os arquivos mais relevantes usando read_file. "
            "Não é necessário analisar tudo, escreva uma resposta rápida."
        )

        messages = [
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": user_prompt},
        ]

        summary = ""

        for turn in range(1, safety_limit + 1):

            if turn > 1 and turn % compact_every == 0:
                summary = self._summarize(messages, summary)
                messages = [
                    messages[0],
                    messages[1],
                    {"role": "user", "content": f"[PROGRESSO ATÉ AGORA]\n{summary}\n\nContinue a análise."},
                ]
                print(f"[turn {turn}] compactado ({len(summary)} chars)")

            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=self.tool_declarations,
                tool_choice="auto",
            )

            message = response.choices[0].message

            if message.tool_calls:
                for tc in message.tool_calls:
                    tc.function.name = tc.function.name.split("<|")[0]

            messages.append(message)

            if not message.tool_calls:
                return message.content

            for tool_call in message.tool_calls:
                fn_name = tool_call.function.name
                fn_args = json.loads(tool_call.function.arguments)
                print(f"[turn {turn}] chamando {fn_name}({fn_args})")

                target_fn = self.FUNCTIONS.get(fn_name)
                if target_fn is None:
                    result = {"error": f"Tool desconhecida: {fn_name}"}
                else:
                    valid_params = inspect.signature(target_fn).parameters
                    safe_args = {k: v for k, v in fn_args.items() if k in valid_params}
                    result = target_fn(**safe_args)

                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": json.dumps(result),
                })

        return "Limite de segurança atingido sem resposta final."


    def _summarize(self, messages, previous_summary: str) -> str:
        prompt = (
            "Resuma OBJETIVAMENTE o que já foi descoberto sobre este projeto, em tópicos curtos:\n"
            "- Estrutura de módulos/pastas já mapeada\n"
            "- Cada arquivo já lido: seu propósito em 1 linha\n"
            "- Relações entre módulos (quem importa quem, quem depende de quem)\n"
            "- Design patterns já identificados (com evidência: qual arquivo, qual trecho)\n"
            "- O que ainda falta explorar\n\n"
            f"Resumo anterior:\n{previous_summary or '(nenhum ainda)'}\n\n"
            "Baseado no histórico de mensagens acima, atualize esse resumo. "
            "Seja denso e direto — sem floreios, sem repetir o que já está no resumo anterior."
        )

        response = self.client.chat.completions.create(
            model=self.model,  # usa o mesmo modelo já configurado no Agent
            messages=messages + [{"role": "user", "content": prompt}],
        )
        return response.choices[0].message.content