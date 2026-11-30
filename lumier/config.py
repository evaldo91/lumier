"""Configuração e carregamento de variáveis de ambiente."""
import os
from pathlib import Path
from dotenv import load_dotenv


def carregar_env():
    """Carrega .env de ~/lumier/.env ou do diretório do projeto."""
    caminhos = [
        Path.home() / "lumier" / ".env",
        Path(__file__).parent.parent / ".env",
    ]
    for caminho in caminhos:
        if caminho.exists():
            load_dotenv(caminho, override=False)
            break


carregar_env()


# Diretórios
CHUNK_DIR = Path("/tmp/lumier")
VOZ_DIR = Path.home() / "lumier" / "voz"
TRANSCRICAO_DIR = Path.home() / "lumier" / "transcricoes"
MODELS_DIR = Path.home() / "lumier" / "models"

# Áudio
SINK = os.getenv("LUMIER_SINK", "Sink_Navegador")
SEGUNDOS_CHUNK = int(os.getenv("LUMIER_CHUNK_SEGUNDOS", "4"))
LIMIAR_VOLUME = float(os.getenv("LUMIER_LIMIAR", "0.003"))

# Whisper
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "base.en")
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
WHISPER_THREADS = int(os.getenv("LUMIER_THREADS", "2"))
USAR_VAD = os.getenv("LUMIER_VAD", "1") != "0"

# Ollama
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:1.5b")
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "1024"))
OLLAMA_NUM_BATCH = int(os.getenv("OLLAMA_NUM_BATCH", "128"))
OLLAMA_KEEP_ALIVE = os.getenv("OLLAMA_KEEP_ALIVE", "10m")

# Tradução
MAX_PALAVRAS = int(os.getenv("LUMIER_MAX_PALAVRAS", "18"))

# Voz
MODO_VOZ_PADRAO = os.getenv("LUMIER_MODO_VOZ", "piper")  # piper, espeak, none
VOZ_MODELO = VOZ_DIR / "pt_BR-faber-medium.onnx"
FILA_VOZ_MAX = int(os.getenv("LUMIER_FILA_VOZ_MAX", "2"))

# Comportamento
MANTER_ROTA = os.getenv("LUMIER_MANTER_ROTA") == "1"
IGNORAR_APPS = tuple(
    a.strip() for a in os.getenv(
        "LUMIER_IGNORAR_APPS",
        "paplay,piper,ffmpeg,python,live.py,speech-dispatcher,loopback,module-loopback,pulseaudio,pipewire,espeak"
    ).split(",")
)

# Alucinações conhecidas do Whisper
ALUCINACOES = {
    "thank you", "thanks for watching", "you", "bye",
    "thank you for watching", "subscribe", "laughter", "a whistle", "noise"
}

# Paleta (Tokyo Night)
CORES = {
    "ciano": "#7dcfff",
    "verde": "#9ece6a",
    "roxo": "#bb9af7",
    "cinza": "#565f89",
    "amarelo": "#e0af68",
    "vermelho": "#f7768e",
}
