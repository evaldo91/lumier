#!/usr/bin/env bash
# Instalador do Lumier — Tradutor ao vivo EN → PT-BR
# Fedora (dnf) | Ubuntu/Debian (apt) | Arch (pacman)
# Uso: bash install.sh [--dev]

set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log() { echo -e "${BLUE}[lumier]${NC} $*"; }
ok() { echo -e "${GREEN}[ok]${NC} $*"; }
warn() { echo -e "${YELLOW}[aviso]${NC} $*"; }
err() { echo -e "${RED}[erro]${NC} $*"; }

DEV_MODE=false
[[ "${1:-}" == "--dev" ]] && DEV_MODE=true

PROJETO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$PROJETO_DIR/venv"
DOTENV="$PROJETO_DIR/.env"

# 1. Detecta gerenciador de pacotes
detectar_pkg() {
    if command -v dnf &>/dev/null; then
        PKG="dnf"
        PKG_INSTALL="dnf install -y"
        PKGS="ffmpeg pulseaudio-utils espeak-ng python3-pip python3-venv"
    elif command -v apt &>/dev/null; then
        PKG="apt"
        PKG_INSTALL="apt update && apt install -y"
        PKGS="ffmpeg pulseaudio-utils espeak-ng python3-pip python3-venv"
    elif command -v pacman &>/dev/null; then
        PKG="pacman"
        PKG_INSTALL="pacman -S --noconfirm"
        PKGS="ffmpeg libpulse espeak-ng python-pip python-virtualenv"
    else
        err "Gerenciador de pacotes não suportado (dnf/apt/pacman). Instale manualmente:"
        err "  ffmpeg, pulseaudio-utils, espeak-ng, python3-pip, python3-venv"
        exit 1
    fi
}

# 2. Instala dependências do sistema
instalar_sistema() {
    log "Instalando dependências do sistema ($PKG)..."
    if $PKG_INSTALL $PKGS; then
        ok "Dependências do sistema instaladas"
    else
        err "Falha ao instalar dependências do sistema"
        exit 1
    fi
}

# 3. Cria venv e instala pacotes Python
instalar_python() {
    log "Criando ambiente virtual em $VENV_DIR..."
    python3 -m venv "$VENV_DIR"
    source "$VENV_DIR/bin/activate"
    pip install --upgrade pip setuptools wheel
    log "Instalando pacotes Python..."
    pip install -e "$PROJETO_DIR${DEV_MODE:+[dev]}"
    ok "Pacotes Python instalados"
}

# 4. Configura .env
configurar_env() {
    if [[ -f "$DOTENV" ]]; then
        warn ".env já existe — mantendo o atual"
        return
    fi
    if [[ -f "$PROJETO_DIR/.env.example" ]]; then
        cp "$PROJETO_DIR/.env.example" "$DOTENV"
        ok "Arquivo .env criado a partir de .env.example"
        log "Edite $DOTENV se precisar ajustar:"
        log "  OLLAMA_URL, OLLAMA_MODEL, WHISPER_MODEL, etc."
    else
        warn ".env.example não encontrado — crie .env manualmente"
    fi
}

# 5. Verifica Ollama
verificar_ollama() {
    if command -v ollama &>/dev/null; then
        ok "Ollama encontrado: $(ollama --version)"
        if ! curl -sf http://localhost:11434/api/tags &>/dev/null; then
            warn "Ollama não está rodando. Inicie com: ollama serve"
            warn "E puxe o modelo: ollama pull qwen2.5:1.5b"
        fi
    else
        warn "Ollama NÃO encontrado. Instale em: https://ollama.com"
        warn "Depois: ollama serve && ollama pull qwen2.5:1.5b"
    fi
}

# 6. Resumo final
resumo() {
    echo
    echo -e "${GREEN}═══════════════════════════════════════${NC}"
    echo -e "${GREEN}  Lumier instalado com sucesso!${NC}"
    echo -e "${GREEN}═══════════════════════════════════════${NC}"
    echo
    echo "Ativar ambiente:"
    echo "  source $VENV_DIR/bin/activate"
    echo
    echo "Executar:"
    echo "  lumier                    # padrão (voz Piper)"
    echo "  lumier --sem-voz          # apenas texto no terminal"
    echo "  lumier --voz-leve         # voz espeak-ng (baixo RAM)"
    echo "  lumier qwen2.5:3b         # modelo Ollama customizado"
    echo
    echo "Configuração: $DOTENV"
    echo "Logs/Transcrições: ~/lumier/transcricoes/"
    echo
}

main() {
    log "Iniciando instalação do Lumier..."
    detectar_pkg
    instalar_sistema
    instalar_python
    configurar_env
    verificar_ollama
    resumo
}

main "$@"
