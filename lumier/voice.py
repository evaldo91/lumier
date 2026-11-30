"""Síntese de voz: Piper (qualidade) ou espeak-ng (leve)."""
import os
import re
import shutil
import subprocess
import requests
from pathlib import Path

from .config import VOZ_DIR, MODO_VOZ_PADRAO

# Modelos Piper disponíveis
PIPER_VOICES = {
    "faber": VOZ_DIR / "pt_BR-faber-medium.onnx",      # masculino
    "jeff":  VOZ_DIR / "pt_BR-jeff-medium.onnx",       # masculino (outro timbre)
}
PIPER_DEFAULT = "faber"


def _baixar_modelo_piper(nome: str) -> Path:
    """Baixa modelo Piper PT-BR se faltar. Retorna o caminho do .onnx."""
    modelo = PIPER_VOICES.get(nome, PIPER_VOICES[PIPER_DEFAULT])
    json_path = modelo.with_suffix(".onnx.json")
    if modelo.exists() and json_path.exists():
        return modelo

    VOZ_DIR.mkdir(parents=True, exist_ok=True)
    base = (f"https://huggingface.co/rhasspy/piper-voices/resolve/main/"
            f"pt/pt_BR/{nome}/medium/pt_BR-{nome}-medium")
    for ext in (".onnx", ".onnx.json"):
        dest = modelo if ext == ".onnx" else json_path
        if dest.exists():
            continue
        with requests.get(base + ext, timeout=120, stream=True) as r:
            r.raise_for_status()
            with open(dest.with_suffix(".part"), "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
        dest.with_suffix(".part").replace(dest)
    return modelo


def _preparar_texto(txt: str) -> str:
    return " ".join(re.sub(r"[*#_`\"']", "", txt).split())


def sintetizar(texto: str, modo: str, saida_fisica: str | None, wav_path: Path,
               voz: str | None = None) -> bool:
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
        voz_nome = voz or PIPER_DEFAULT
        modelo_path = _baixar_modelo_piper(voz_nome)
        r = subprocess.run(
            [os.sys.executable, "-m", "piper", "-m", str(modelo_path), "-f", str(wav_path)],
            input=texto_limpo.encode(), capture_output=True, timeout=30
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
    def __init__(self, modo: str | None, saida_fisica: str | None, voz: str | None = None):
        self.modo = modo or MODO_VOZ_PADRAO
        self.saida_fisica = saida_fisica
        self.voz = voz
        self._wav = Path(f"/tmp/fala_pt_{os.getpid()}.wav")

    def falar(self, texto: str) -> None:
        if self.modo is None or texto.startswith("[Erro"):
            return
        try:
            sintetizar(texto, self.modo, self.saida_fisica, self._wav, self.voz)
        finally:
            if self._wav.exists():
                try:
                    self._wav.unlink()
                except OSError:
                    pass
