"""Pipeline principal: ffmpeg → Whisper → Ollama → Voz."""
from rich.text import Text
from rich.rule import Rule
import glob
import queue
import threading
import time
import wave
from pathlib import Path

import numpy as np
def _cor(nome):
    from .config import CORES
    return CORES.get(nome, "white")

from .config import (
    CHUNK_DIR, SINK, SEGUNDOS_CHUNK, MAX_PALAVRAS, FILA_VOZ_MAX,
    TRANSCRICAO_DIR,
)
from .audio import configurar_audio, rotear_streams_para_sink, restaurar_roteamento
from .transcription import Transcritor
from .translation import Tradutor
from .voice import SintetizadorVoz
from .memory import liberar_memoria, ram_processos
from .ui import (mostrar_cabecalho, mostrar_traducao, linha_status, mostrar_resumo,
                 ok, info, console)


import re


def _carregar_audio(caminho: Path) -> tuple[np.ndarray, float]:
    with wave.open(str(caminho), "rb") as wf:
        n = wf.getnframes()
        taxa = wf.getframerate()
        audio = np.frombuffer(wf.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
        return audio, round(n / float(taxa), 1)


def _deve_enviar(buffer: str, chunks_sem_fala: int) -> bool:
    if not buffer:
        return False
    termina_frase = bool(re.search(r"[.!?]$", buffer.strip()))
    return ((chunks_sem_fala >= 1 and termina_frase)
            or len(buffer.split()) >= MAX_PALAVRAS
            or chunks_sem_fala >= 2)


def _salvar_transcricoes(historico_en: list[str], historico_pt: list[str]) -> None:
    data = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    TRANSCRICAO_DIR.mkdir(parents=True, exist_ok=True)
    for lista, nome, titulo in ((historico_en, "EN", "Transcrição em Inglês"),
                                (historico_pt, "PT", "Transcrição Traduzida (Português)")):
        if lista:
            caminho = TRANSCRICAO_DIR / f"transcricao_{nome}_{data}.md"
            caminho.write_text(f"# {titulo}\n\n" + "\n\n".join(lista), encoding="utf-8")
            ok(f"Arquivo salvo: {caminho}")


from datetime import datetime


def run_pipeline(modo_voz: str | None, modelo_ollama: str | None, voz_piper: str | None = None) -> None:
    """Executa o pipeline completo."""
    # Override do modelo Ollama se passado
    if modelo_ollama:
        import os
        os.environ["OLLAMA_MODEL"] = modelo_ollama

    # Configuração de áudio
    saida_fisica = configurar_audio()

    # Limpa chunks antigos
    CHUNK_DIR.mkdir(parents=True, exist_ok=True)
    for velho in glob.glob(str(CHUNK_DIR / "*.wav")):
        try:
            Path(velho).unlink()
        except OSError:
            pass

    # UI
    from .config import USAR_VAD, WHISPER_THREADS, WHISPER_MODEL, OLLAMA_MODEL
    mostrar_cabecalho(SINK, saida_fisica, modo_voz, USAR_VAD, WHISPER_THREADS,
                      SEGUNDOS_CHUNK, MAX_PALAVRAS)

    # Componentes
    transcritor = Transcritor()
    tradutor = Tradutor()
    voz = SintetizadorVoz(modo_voz, saida_fisica, voz_piper)

    with console.status(Text(f"Carregando Faster-Whisper ({WHISPER_MODEL} / INT8)…", style=_cor('cinza')),
                        spinner="dots", spinner_style=_cor('roxo')):
        transcritor.carregar()
    liberar_memoria()
    ok("Pipeline pronto. Dê play no vídeo. Ctrl+C para encerrar.")
    console.print()

    # ffmpeg captura
    import subprocess
    ffmpeg = subprocess.Popen(
        ["ffmpeg", "-nostdin", "-loglevel", "quiet", "-y", "-f", "pulse", "-i", f"{SINK}.monitor",
         "-ac", "1", "-ar", "16000", "-f", "segment", "-segment_time", str(SEGUNDOS_CHUNK),
         "-strftime", "1", f"{CHUNK_DIR}/audio_%Y%m%d_%H%M%S.wav"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # Roteamento contínuo
    parar_rota = threading.Event()
    t_rota = threading.Thread(target=rotear_streams_para_sink, args=(saida_fisica, parar_rota), daemon=True)
    t_rota.start()

    # Filas e workers
    fila_trad = queue.Queue()
    fila_voz = queue.Queue(maxsize=FILA_VOZ_MAX) if modo_voz else None

    estado = {"traduzindo": False, "falando": False}

    def worker_voz():
        while True:
            texto = fila_voz.get()
            if texto is None:
                return
            if texto.startswith("[Erro"):
                continue
            estado["falando"] = True
            try:
                voz.falar(texto)
            finally:
                estado["falando"] = False

    def worker_traducao():
        while True:
            item = fila_trad.get()
            if item is None:
                fila_trad.task_done()
                return
            en, duracao = item
            estado["traduzindo"] = True
            t0 = time.time()
            pt = tradutor.traduzir(en)
            t_trad = time.time() - t0
            estado["traduzindo"] = False
            mostrar_traducao(en, pt, duracao, t_trad)
            historico_en.append(en)
            historico_pt.append(pt)
            if fila_voz is not None and not pt.startswith("[Erro"):
                try:
                    fila_voz.put_nowait(pt)
                except queue.Full:
                    pass
            fila_trad.task_done()
            liberar_memoria()

    historico_en, historico_pt = [], []

    if fila_voz is not None:
        threading.Thread(target=worker_voz, daemon=True).start()
    threading.Thread(target=worker_traducao, daemon=True).start()

    # Loop principal
    buffer_en, tempo_buffer = "", 0.0
    sem_fala = 0
    inicio = time.time()
    ouviu_algo = False
    ultimo_ram = 0.0
    ultimo_trim = time.time()
    feitos = set()
    ram_txt = ""

    def enviar():
        nonlocal buffer_en, tempo_buffer, sem_fala
        fila_trad.put((buffer_en.strip(), tempo_buffer))
        buffer_en, tempo_buffer, sem_fala = "", 0.0, 0

    def encerrar():
        nonlocal ouviu_algo
        parar_rota.set()
        ffmpeg.terminate()
        t_rota.join(timeout=3)
        if buffer_en.strip():
            enviar()
        console.print()
        console.print(Rule(Text(" Encerrando ", style=f"bold {_cor('roxo')}"), style=_cor('cinza')))
        with console.status(Text("Finalizando traduções e síntese de voz pendentes…", style=_cor('cinza')),
                            spinner="dots", spinner_style=_cor('amarelo')):
            fim = time.time() + 30
            while fila_trad.unfinished_tasks and time.time() < fim:
                time.sleep(0.3)
            if fila_voz is not None:
                fila_voz.put(None)
        _salvar_transcricoes(historico_en, historico_pt)
        if tradutor.descarregar():
            ok(f"Modelo '{OLLAMA_MODEL}' descarregado da RAM")
        restaurar_roteamento(saida_fisica)
        for f in glob.glob(str(CHUNK_DIR / "*.wav")):
            try:
                Path(f).unlink()
            except OSError:
                pass
        duracao_total = int(time.time() - inicio)
        mostrar_resumo(len(historico_pt), duracao_total)

    # Status line

    status = console.status(linha_status("", False, False, False, inicio, ""), spinner="dots", spinner_style=_cor('ciano'))
    status.start()
    try:
        passo = 0
        while True:
            todos = sorted(glob.glob(str(CHUNK_DIR / "audio_*.wav")))
            novos = [f for f in todos[:-1] if f not in feitos]
            for f in novos:
                feitos.add(f)
                try:
                    audio, dur = _carregar_audio(Path(f))
                    txt = transcritor.transcrever(audio)
                    del audio
                except Exception:
                    txt, dur = "", SEGUNDOS_CHUNK
                finally:
                    try:
                        Path(f).unlink()
                    except OSError:
                        pass
                if txt:
                    ouviu_algo = True
                    buffer_en += (" " if buffer_en else "") + txt
                    tempo_buffer += dur
                    sem_fala = 0
                else:
                    sem_fala += 1
                if _deve_enviar(buffer_en, sem_fala):
                    enviar()
                status.update(linha_status(buffer_en, estado["traduzindo"], estado["falando"],
                                           ouviu_algo, inicio, ram_txt))
            feitos &= set(todos)
            if not novos:
                agora = time.time()
                if agora - ultimo_ram > 3:
                    eu, oll = ram_processos()
                    ram_txt = f"RAM script {eu:.0f} MB · ollama {oll:.0f} MB"
                    ultimo_ram = agora
                if agora - ultimo_trim > 60:
                    liberar_memoria()
                    ultimo_trim = agora
                status.update(linha_status(buffer_en, estado["traduzindo"], estado["falando"],
                                           ouviu_algo, inicio, ram_txt))
                passo += 1
                time.sleep(0.4)
    except KeyboardInterrupt:
        pass
    finally:
        status.stop()
        encerrar()
