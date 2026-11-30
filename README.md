# Lumier — Tradutor ao Vivo (EN → PT-BR)

Tradutor ao vivo de áudio do sistema com Faster-Whisper, Ollama e síntese de voz.

## Requisitos do Sistema (Fedora)
```bash
sudo dnf install ffmpeg pulseaudio-utils espeak-ng python3-pip
```

## Instalação
```bash
cd /home/evaldo91/Projetos/lumier
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

## Uso
```bash
# Modo padrão (com voz Piper PT-BR)
python live.py

# Modo sem voz (apenas texto no terminal)
python live.py --sem-voz

# Modo voz leve (espeak-ng)
python live.py --voz-leve
```
