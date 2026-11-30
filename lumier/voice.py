"""Síntese de voz: Piper (qualidade) ou espeak-ng (leve)."""
import re
import os
import shutil
import subprocess
import requests
from pathlib import Path

from .config import VOZ_MODELO, VOZ_DIR, MODO_VOZ_PADRAO


def _baixar_modelo_piper() -> None:
    """Baixa modelo Piper PT-BR Faber Medium se faltar."""
    VOZ_DIR.mkdir(parents=True, exist_ok=True)
    base = ("https://huggingface.co/rhasspy/piper-voices/resolve/main/"
            "pt/pt_BR/faber/medium/pt_BR-faber-medium")
    for ext in (".onnx", ".onnx.json"):
        dest = VOZ_MODELO if ext == ".onnx" else VOZ_MODELO.with_suffix(".onnx.json")
        if dest.exists():
            continue
        with requests.get(base + ext, timeout=60, stream=True) as r:
            r.raise_for_status()
            with open(dest.with_suffix(".part"), "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
        dest.with_suffix(".part").replace(dest)


def _preparar_texto(txt: str) -> str:
    return " ".join(re.sub(r"[*#_`\"']", "", txt).split())


def sintetizar(texto: str, modo: str, saida_fisica: str | None, wav_path: Path) -> bool:
    """
    Gera WAV e toca na saída física.
    Retorna True se sucesso.
    """
    texto_limpo = _preparar_texto(texto)

    if modo == "espeak":
        if not shutil.which("espeak-ng"):
            return False
        r = subprocess.run(
            ["espeak-ng", "-v", "pt-br", "-s", "165", "-w", str(wav_path), "--", texto_limpo],
            capture_output=True, timeout=20
        )
        if r.returncode != 0 or not wav_path.exists() or wav_path.stat().st_size < 500:
            return False

    elif modo == "piper":
        if not VOZ_MODELO.exists():
            _baixar_modelo_piper()
        r = subprocess.run(
            [os.sys.executable, "-m", "piper", "-m", str(VOZ_MODELO), "-f", str(wav_path)],
            input=texto_limpo.encode(), capture_output=True, timeout=20
        )
        if r.returncode != 0 or not wav_path.exists() or wav_path.stat().st_size < 500:
            return False

    else:
        return False

    # Toca
    cmd = ["paplay", str(wav_path)]
    if saida_fisica:
        cmd.extend(["-d", saida_fisica])
    subprocess.run(cmd, timeout=30)
    return True


class SintetizadorVoz:
    def __init__(self, modo: str | None, saida_fisica: str | None):
        self.modo = modo or MODO_VOZ_PADRAO
        self.saida_fisica = saida_fisica
        self._wav = Path(f"/tmp/fala_pt_{os.getpid()}.wav")

    def falar(self, texto: str) -> None:
        if self.modo is None or texto.startswith("[Erro"):
            return
        try:
            sintetizar(texto, self.modo, self.saida_fisica, self._wav)
        finally:
            if self._wav.exists():
                try:
                    self._wav.unlink()
                except OSError:
                    pass
