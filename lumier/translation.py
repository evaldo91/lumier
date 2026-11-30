"""Tradução via Ollama (API local)."""
import re
import requests

from .config import OLLAMA_URL, OLLAMA_MODEL, OLLAMA_NUM_CTX, OLLAMA_NUM_BATCH, OLLAMA_KEEP_ALIVE


class Tradutor:
    def __init__(self):
        self.sessao = requests.Session()
        self.url = f"{OLLAMA_URL}/api/generate"
        self.modelo = OLLAMA_MODEL

    def traduzir(self, texto: str) -> str:
        prompt = (
            "You are a translator. Translate the following English text to Portuguese (Brazil). "
            "Do not include explanations, notes, or foreign non-Portuguese characters. "
            "Output ONLY the translation:\n\n"
            f"{texto}"
        )
        payload = {
            "model": self.modelo,
            "prompt": prompt,
            "stream": False,
            "keep_alive": OLLAMA_KEEP_ALIVE,
            "options": {
                "temperature": 0.0,
                "num_predict": 160,
                "num_ctx": OLLAMA_NUM_CTX,
                "num_batch": OLLAMA_NUM_BATCH,
            },
        }
        try:
            resp = self.sessao.post(self.url, json=payload, timeout=25)
            if resp.status_code == 200:
                return self._limpar(resp.json().get("response", ""))
            return f"[Erro Ollama HTTP {resp.status_code}]"
        except Exception as e:
            return f"[Erro Ollama: {e}]"

    def _limpar(self, txt: str) -> str:
        # Remove CJK
        txt = re.sub(r"[\u4e00-\u9fff\u3040-\u30ff\uff00-\uffef]", "", txt)
        # Remove introduções/notas
        txt = re.sub(r"^(Aqui est[áa]|Esta [ée]|Tradu[çc][aã]o:).*?\n", "", txt.strip(), flags=re.IGNORECASE)
        txt = re.sub(r"\n*(Note|Nota):.*$", "", txt, flags=re.IGNORECASE | re.DOTALL).strip()
        txt = re.sub(r"[*#_`]", "", txt).strip()
        if txt.startswith('"') and txt.endswith('"'):
            txt = txt[1:-1].strip()
        return txt

    def descarregar(self) -> bool:
        """Libera o modelo da RAM do Ollama."""
        try:
            self.sessao.post(
                f"{OLLAMA_URL}/api/generate",
                json={"model": self.modelo, "keep_alive": 0},
                timeout=5,
            )
            return True
        except Exception:
            return False
