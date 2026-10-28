import hashlib
import json
import os

import llm


# Cache de fichas em disco: arquivo que não mudou não é reenviado ao LLM numa nova execução.
# A chave inclui versão do prompt, provedor e modelo, então mudar qualquer um invalida as fichas antigas.
class CardCache:

    def __init__(self, directory: str, prompt_version: str):
        self.directory = directory
        self.prompt_version = prompt_version
        os.makedirs(directory, exist_ok=True)

    def get(self, path: str, content: str) -> dict | None:
        file = self._file(path, content)
        if not os.path.exists(file):
            return None
        with open(file, encoding="utf-8") as f:
            return json.load(f)

    def set(self, path: str, content: str, card: dict):
        with open(self._file(path, content), "w", encoding="utf-8") as f:
            json.dump(card, f, ensure_ascii=False)

    def _file(self, path: str, content: str) -> str:
        key = f"{self.prompt_version}|{llm.PROVIDER}|{llm.MODEL_FAST}|{path}|{content}"
        return os.path.join(self.directory, hashlib.sha256(key.encode()).hexdigest() + ".json")
