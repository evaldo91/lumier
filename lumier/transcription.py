"""Transcrição com Faster-Whisper (CPU, INT8, VAD opcional)."""
import re
import numpy as np
from faster_whisper import WhisperModel

from .config import (
    WHISPER_MODEL, WHISPER_COMPUTE_TYPE, WHISPER_THREADS,
    USAR_VAD, LIMIAR_VOLUME, ALUCINACOES, MODELS_DIR
)


def _tem_voz(audio: np.ndarray) -> bool:
    """Gate de volume simples (RMS)."""
    if audio.size == 0:
        return False
    rms = float(np.sqrt(np.dot(audio, audio) / audio.size))
    return rms > LIMIAR_VOLUME


def _texto_valido(txt: str) -> bool:
    """Filtra alucinações e repetições do Whisper."""
    t = re.sub(r"[^\w\s]", "", txt.lower()).strip()
    if not t or len(t) < 2 or t in ALUCINACOES:
        return False
    palavras = t.split()
    if len(palavras) >= 4 and len(set(palavras)) <= len(palavras) // 3:
        return False
    return True


def _limpar_repeticoes(txt: str) -> str:
    """Remove loops tipo 'word word word...' ou 'S-S-S-S...'."""
    txt = re.sub(r"(\b\w+[\-\s]?)\1{4,}", "", txt)
    txt = re.sub(r"\[.*?\]|\(.*?\)", "", txt).strip()
    return txt


class Transcritor:
    def __init__(self):
        self.model: WhisperModel | None = None
        self._model_path = MODELS_DIR / f"whisper-{WHISPER_MODEL}"

    def carregar(self) -> None:
        origem = str(self._model_path) if self._model_path.is_dir() else WHISPER_MODEL
        self.model = WhisperModel(
            origem,
            device="cpu",
            compute_type=WHISPER_COMPUTE_TYPE,
            cpu_threads=WHISPER_THREADS,
            num_workers=1,
        )

    def transcrever(self, audio: np.ndarray) -> str:
        if not _tem_voz(audio):
            return ""
        if self.model is None:
            raise RuntimeError("Modelo Whisper não carregado")

        segments, _ = self.model.transcribe(
            audio,
            language="en",
            vad_filter=USAR_VAD,
            vad_parameters=dict(
                min_speech_duration_ms=250,
                min_silence_duration_ms=400,
                speech_pad_ms=150,
            ) if USAR_VAD else None,
            condition_on_previous_text=False,
            beam_size=1,
            temperature=0.0,
            compression_ratio_threshold=2.0,
            no_speech_threshold=0.6,
            without_timestamps=True,
        )
        txt = " ".join(s.text.strip() for s in segments
                       if s.no_speech_prob < 0.60 and s.text.strip())
        txt = _limpar_repeticoes(txt)
        return txt if _texto_valido(txt) else ""
