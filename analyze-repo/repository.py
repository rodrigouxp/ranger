import os

IGNORE_DIRS = {".git", "node_modules", "__pycache__", "target", "dist", "build"}
CODE_EXTENSIONS = (".java", ".py", ".js", ".ts", ".xml", ".yml", ".yaml")

class Repository:

    def __init__(self, root_dir: str):
        self.root_dir = root_dir

    # lista todos os arquivos e diretórios no repositório
    def list_files(self, path: str = "."):
        full_path = os.path.join(self.root_dir, path)
        
        if not os.path.exists(full_path):
            return {"error": f"Path not found: {path}"}

        entries = []
        for dirpath, dirnames, filenames in os.walk(full_path):
            dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS]
            rel_dir = os.path.relpath(dirpath, self.root_dir)
            for fname in filenames:
                entries.append(os.path.normpath(os.path.join(rel_dir, fname)))

        return {"path": path, "entries": entries}

    # le o conteúdo de um arquivo
    def read_file(self, path: str):
        full_path = os.path.join(self.root_dir, path)
        if not os.path.exists(full_path):
            return {"error": f"File not found: {path}"}

        with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()

        return {"path": path, "content": content}