# Lumier — Tradutor ao Vivo (EN → PT-BR)

Tradutor ao vivo de áudio do sistema usando **Faster-Whisper** (transcrição), **Ollama** (tradução) e **Piper/espeak-ng** (síntese de voz).

## Arquitetura Modular

```
lumier/
├── lumier/              # Pacote Python
│   ├── __init__.py
│   ├── __main__.py      # Entry point: python -m lumier
│   ├── main.py          # CLI + args
│   ├── config.py        # Variáveis de ambiente (.env)
│   ├── audio.py         # PulseAudio/PipeWire: sinks, loopbacks, roteamento
│   ├── transcription.py # Faster-Whisper (CPU, INT8, VAD)
│   ├── translation.py   # Ollama API
│   ├── voice.py         # Piper (qualidade) / espeak-ng (leve)
│   ├── ui.py            # Interface Rich (painéis, status, cores)
│   ├── memory.py        # malloc_trim, RSS, gc
│   └── pipeline.py      # Orquestração: ffmpeg → Whisper → Ollama → Voz
├── install.sh           # Instalador (dnf/apt/pacman + venv + deps)
├── setup.py             # setuptools (pip install -e .)
├── pyproject.toml       # Metadados modernos
├── requirements.txt     # Dependências runtime
├── .env.example         # Template de configuração
└── README.md
```

## Requisitos do Sistema

| Distro | Comando |
|--------|---------|
| **Fedora** | `sudo dnf install ffmpeg pulseaudio-utils espeak-ng python3-pip python3-venv` |
| **Ubuntu/Debian** | `sudo apt update && sudo apt install ffmpeg pulseaudio-utils espeak-ng python3-pip python3-venv` |
| **Arch** | `sudo pacman -S ffmpeg libpulse espeak-ng python-pip python-virtualenv` |

> **Ollama** (obrigatório): instale em https://ollama.com → `ollama serve` → `ollama pull qwen2.5:1.5b`

## Instalação Rápida

```bash
cd /home/evaldo91/Projetos/lumier
bash install.sh          # instala tudo (sistema + venv + Python)
# ou modo dev:
bash install.sh --dev    # + pytest, ruff, mypy
```

O instalador:
1. Detecta o gerenciador de pacotes (dnf/apt/pacman)
2. Instala dependências do sistema
3. Cria `venv/` e instala o pacote em modo editável (`pip install -e .`)
4. Cria `.env` a partir de `.env.example`
5. Verifica se Ollama está rodando

## Uso

```bash
# Ativa o venv (ou use o entry point instalado)
source venv/bin/activate

# Modo padrão: voz Piper PT-BR (qualidade)
lumier

# Sem voz (apenas texto no terminal)
lumier --sem-voz

# Voz leve: espeak-ng (quase zero RAM extra)
lumier --voz-leve

# Modelo Ollama customizado
lumier qwen2.5:3b
lumier qwen2.5:3b --voz-leve
```

### Argumentos

| Argumento | Descrição |
|-----------|-----------|
| `modelo` (posicional) | Nome do modelo Ollama (ex: `qwen2.5:3b`, `llama3.2:1b`) |
| `--sem-voz` | Desabilita síntese de voz |
| `--voz-leve` | Usa `espeak-ng` em vez de Piper |
| `-h, --help` | Mostra ajuda |

## Configuração (`.env`)

```ini
# Áudio
LUMIER_SINK="Sink_Navegador"
LUMIER_CHUNK_SEGUNDOS="4"
LUMIER_LIMIAR="0.003"

# Whisper
WHISPER_MODEL="base.en"
WHISPER_COMPUTE_TYPE="int8"
LUMIER_THREADS="2"
LUMIER_VAD="1"

# Ollama
OLLAMA_URL="http://localhost:11434"
OLLAMA_MODEL="qwen2.5:1.5b"
OLLAMA_NUM_CTX="1024"
OLLAMA_NUM_BATCH="128"
OLLAMA_KEEP_ALIVE="10m"

# Tradução
LUMIER_MAX_PALAVRAS="18"

# Voz
LUMIER_MODO_VOZ="piper"     # piper | espeak | none
LUMIER_FILA_VOZ_MAX="2"

# Comportamento
LUMIER_MANTER_ROTA="0"
LUMIER_IGNORAR_APPS="paplay,piper,ffmpeg,python,live.py,speech-dispatcher,loopback,module-loopback,pulseaudio,pipewire,espeak"
```

## Como Funciona

1. **Áudio**: Cria sink virtual `Sink_Navegador` + loopback para saída física (você ouve o original). Move streams do navegador para o sink virtual.
2. **Captura**: `ffmpeg` grava do `Sink_Navegador.monitor` em chunks de 4s (16 kHz, mono).
3. **Transcrição**: Faster-Whisper `base.en` INT8 CPU + VAD Silero (opcional) → texto EN.
4. **Tradução**: Ollama (`qwen2.5:1.5b` padrão) com prompt estrito → PT-BR.
5. **Voz**: Piper (qualidade, ~60 MB modelo) ou espeak-ng (leve) → WAV → `paplay` na saída física.
6. **Memória**: `malloc_trim`, `gc.collect`, limites de contexto/lote no Ollama, VAD opcional.

## Estrutura de Dados (Runtime)

```
~/lumier/
├── models/whisper-base.en/   # Modelo Whisper local (opcional)
├── voz/pt_BR-faber-medium.onnx  # Modelo Piper (baixado auto)
└── transcricoes/             # Markdowns de sessão (EN + PT)
```

## Desenvolvimento

```bash
bash install.sh --dev
source venv/bin/activate

# Lint
ruff check lumier/

# Type check
mypy lumier/

# Testes
pytest
```

## Licença

MIT
