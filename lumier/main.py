#!/usr/bin/env python3
"""
Lumier — Tradutor ao vivo EN → PT-BR
Faster-Whisper + Ollama + Piper/espeak

Uso:
  python -m lumier                    # padrão (voz Piper, voz Faber)
  python -m lumier --sem-voz          # apenas texto
  python -m lumier --voz-leve         # voz espeak-ng
  python -m lumier --voz jeff         # voz Piper 'jeff' (masculino)
  python -m lumier qwen2.5:3b         # modelo Ollama customizado
  python -m lumier --voz jeff qwen2.5:3b  # voz + modelo
"""
import sys
import argparse

from .pipeline import run_pipeline
from .config import MODO_VOZ_PADRAO


def parse_args() -> tuple[str | None, str | None, str | None]:
    parser = argparse.ArgumentParser(description="Lumier - Tradutor ao vivo EN→PT-BR",
                                     add_help=False)
    parser.add_argument("modelo", nargs="?", help="Modelo Ollama (ex: qwen2.5:3b)")
    parser.add_argument("--sem-voz", action="store_true", help="Desabilita síntese de voz")
    parser.add_argument("--voz-leve", action="store_true", help="Usa espeak-ng (baixo RAM)")
    parser.add_argument("--voz", choices=["faber", "jeff"], help="Voz Piper: faber (padrão) ou jeff")
    parser.add_argument("-h", "--help", action="help", help="Mostra esta ajuda")

    args = parser.parse_args()

    modo_voz = None if args.sem_voz else ("espeak" if args.voz_leve else MODO_VOZ_PADRAO)
    voz_piper = args.voz if modo_voz == "piper" else None
    return modo_voz, args.modelo, voz_piper


def main() -> None:
    modo_voz, modelo, voz = parse_args()
    try:
        run_pipeline(modo_voz, modelo, voz)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
