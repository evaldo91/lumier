#!/usr/bin/env python3
r"""
Lumier — tradutor ao vivo (modo econômico de RAM):
  Navegador -> Sink_Navegador --(Loopback)--> Saída Física (você escuta o original)
                             \--(ffmpeg)----> Faster-Whisper -> Ollama -> voz -> Saída Física
Uso: python live.py [modelo_ollama] [--sem-voz | --voz-leve]
"""
import ctypes
import gc, glob, json, os, queue, re, shutil, subprocess, sys, threading, time, wave
from datetime import datetime

# Limita as "arenas" do malloc (threads do Whisper/numpy fragmentam muito a RAM).
try:
    _libc = ctypes.CDLL("libc.so.6")
    _libc.mallopt(-8, 2)  # M_ARENA_MAX = 2
except Exception:
    _libc = None

import numpy as np
import requests
from rich import box
from rich.console import Console, Group
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text


def carregar_env():
    """Lê ~/lumier/.env. Variáveis já definidas no terminal têm prioridade."""
    for path in [os.path.expanduser("~/lumier/.env")]:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        os.environ.setdefault(k.strip(), v.strip().strip('"\''))


carregar_env()

CHUNK_DIR = "/tmp/lumier"
SINK = os.environ.get("LUMIER_SINK", "Sink_Navegador")
VOZ_DIR = os.path.expanduser("~/lumier/voz")
VOZ_MODELO = os.path.join(VOZ_DIR, "pt_BR-faber-medium.onnx")

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:1.5b")
WHISPER_NOME_MODELO = os.environ.get("WHISPER_MODEL", "base.en")
MODEL_PATH = os.path.expanduser(f"~/lumier/models/whisper-{WHISPER_NOME_MODELO}")

THREADS = int(os.environ.get("LUMIER_THREADS", "2"))
USAR_VAD = os.environ.get("LUMIER_VAD", "1") != "0"        # LUMIER_VAD=0 poupa ~35 MB (Silero/onnxruntime)
LIMIAR_VOLUME = float(os.environ.get("LUMIER_LIMIAR", "0.003"))
MANTER_ROTA = os.environ.get("LUMIER_MANTER_ROTA") == "1"  # 1 = não desfaz o roteamento ao sair
TRANSCRICAO_DIR = os.path.expanduser("~/lumier/transcirca")
SEGUNDOS_CHUNK = 4
MAX_PALAVRAS = 18
FILA_VOZ_MAX = 2
MODO_VOZ = "piper"  # "piper", "espeak" ou None (definido pelos argumentos)

IGNORAR_APPS = (
    "paplay", "piper", "ffmpeg", "python", "live.py",
    "speech-dispatcher", "loopback", "module-loopback",
    "pulseaudio", "pipewire", "espeak"
)

ALUCINACOES = {
    "thank you", "thanks for watching", "you", "bye",
    "thank you for watching", "subscribe", "laughter", "a whistle", "noise"
}

# Paleta (Tokyo Night)
C_CIANO = "#7dcfff"
C_VERDE = "#9ece6a"
C_ROXO = "#bb9af7"
C_CINZA = "#565f89"
C_AMARELO = "#e0af68"
C_VERMELHO = "#f7768e"

console = Console(highlight=False)
historico_en, historico_pt = [], []
sessao = requests.Session()
saida_fisica_global = None
estado = {"traduzindo": False, "falando": False}
ram = {"txt": ""}


# ---------------------------------------------------------------- Memória

def liberar_memoria():
    gc.collect()
    if _libc:
        try:
            _libc.malloc_trim(0)
        except Exception:
            pass


def rss_mb(pid):
    try:
        with open(f"/proc/{pid}/status") as f:
            for linha in f:
                if linha.startswith("VmRSS"):
                    return int(linha.split()[1]) / 1024
    except OSError:
        pass
    return 0.0


def ram_processos():
    """(MB do próprio script, MB somados dos processos do Ollama)."""
    ollama = 0.0
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                with open(f"/proc/{d}/comm") as f:
                    if f.read().strip() == "ollama":
                        ollama += rss_mb(d)
            except OSError:
                pass
    return rss_mb(os.getpid()), ollama


# ---------------------------------------------------------------- Interface

def ok(msg):
    console.print(Text.assemble(("  ✔ ", f"bold {C_VERDE}"), (msg, C_CINZA)))


def info(msg):
    console.print(Text.assemble(("  • ", C_CINZA), (msg, C_CINZA)))


def nome_voz():
    if MODO_VOZ == "piper":
        return f"Piper · {os.path.basename(VOZ_MODELO).replace('.onnx', '')}"
    return "espeak-ng · voz leve" if MODO_VOZ == "espeak" else "desligada"


def mostrar_cabecalho():
    console.clear()
    titulo = Text("LUMIER  ·  EN → PT-BR", style=f"bold {C_ROXO}", justify="center")
    t = Table.grid(padding=(0, 2))
    t.add_column(style=C_CINZA, justify="right")
    t.add_column(style="white")
    t.add_row("Transcrição", f"Faster-Whisper · {WHISPER_NOME_MODELO} · int8 · VAD {'on' if USAR_VAD else 'off'}")
    t.add_row("Tradução", f"Ollama · {OLLAMA_MODEL}")
    t.add_row("Voz", nome_voz())
    t.add_row("Entrada", f"{SINK}.monitor")
    t.add_row("Saída", str(saida_fisica_global))
    t.add_row("Chunk", f"{SEGUNDOS_CHUNK}s · envio com {MAX_PALAVRAS}+ palavras")
    console.print(Panel(Group(titulo, Rule(style=C_CINZA), t),
                        box=box.ROUNDED, border_style=C_ROXO, padding=(1, 3)))
    console.print()


def mostrar_traducao(en, pt, duracao, t_trad):
    erro = pt.startswith("[Erro")
    cor_pt = C_VERMELHO if erro else C_VERDE
    corpo = Group(
        Text("EN", style=f"bold {C_CIANO}"),
        Text(en, style=C_CIANO),
        Text(""),
        Text("PT", style=f"bold {cor_pt}"),
        Text(pt, style=cor_pt),
    )
    titulo = Text.assemble((f" #{len(historico_pt) + 1} ", f"bold {C_ROXO}"),
                           (datetime.now().strftime("%H:%M:%S "), C_CINZA))
    sub = Text(f" {duracao:.1f}s áudio · {len(en.split())}→{len(pt.split())} palavras · "
               f"tradução {t_trad:.1f}s ", style=C_AMARELO)
    console.print(Panel(corpo, title=titulo, title_align="left", subtitle=sub,
                        subtitle_align="right", box=box.ROUNDED,
                        border_style=C_VERMELHO if erro else C_CINZA, padding=(1, 2)))


def linha_status(buffer_en, ouviu_algo, inicio, passo):
    if estado["traduzindo"]:
        icone, msg, cor = "◆", f"Traduzindo com {OLLAMA_MODEL}", C_AMARELO
    elif estado["falando"]:
        icone, msg, cor = "♪", "Falando em português", C_VERDE
    elif not ouviu_algo and time.time() - inicio > 25:
        icone, msg, cor = "!", "Aguardando áudio do navegador/vídeo", C_AMARELO
    else:
        icone, msg, cor = "●", "Escutando o áudio do sistema", C_CIANO
    t = Text.assemble((f" {icone} ", f"bold {cor}"), (msg, cor))
    if buffer_en.strip():
        prev = buffer_en.strip()
        prev = ("…" + prev[-60:]) if len(prev) > 60 else prev
        t.append(f"   {prev}", style=f"italic {C_CINZA}")
    if ram["txt"]:
        t.append(f"   {ram['txt']}", style=C_CINZA)
    return t


# ---------------------------------------------------------------- Lógica

def texto_valido(txt):
    t = re.sub(r"[^\w\s]", "", txt.lower()).strip()
    if not t or len(t) < 2 or t in ALUCINACOES:
        return False
    palavras = t.split()
    if len(palavras) >= 4 and len(set(palavras)) <= len(palavras) // 3:
        return False
    return True


def tem_voz(audio):
    """Portão de volume barato: pula trechos silenciosos sem acionar o Whisper."""
    return audio.size > 0 and float(np.sqrt(np.dot(audio, audio) / audio.size)) > LIMIAR_VOLUME


def deve_enviar(buffer, chunks_sem_fala):
    if not buffer:
        return False
    termina_frase = bool(re.search(r"[.!?]$", buffer.strip()))
    return ((chunks_sem_fala >= 1 and termina_frase)
            or len(buffer.split()) >= MAX_PALAVRAS
            or chunks_sem_fala >= 2)


def limpar_traducao(txt):
    # Remove caracteres CJK (Chinês, Japonês, Coreano) se o LLM gerar por erro
    txt = re.sub(r"[一-鿿぀-ヿ＀-￯]", "", txt)
    # Remove introduções e notas que o LLM tenta adicionar no final
    txt = re.sub(r"^(Aqui está|Esta é|Tradução:).*?\n", "", txt.strip(), flags=re.IGNORECASE)
    txt = re.sub(r"\n*(Note|Nota):.*$", "", txt, flags=re.IGNORECASE | re.DOTALL).strip()
    txt = re.sub(r"[*#_`]", "", txt).strip()
    if txt.startswith('"') and txt.endswith('"'):
        txt = txt[1:-1].strip()
    return txt


def preparar_voz(txt):
    return " ".join(re.sub(r"[*#_`\"']", "", txt).split())


def enfileirar_voz(fila, texto):
    while True:
        try:
            fila.put_nowait(texto)
            return
        except queue.Full:
            try:
                fila.get_nowait()
            except queue.Empty:
                pass


def pactl(*args):
    return subprocess.run(["pactl", *args], capture_output=True, text=True).stdout


def obter_saida_fisica():
    def_sink = pactl("get-default-sink").strip()
    if def_sink and def_sink != SINK:
        return def_sink
    for l in pactl("list", "short", "sinks").splitlines():
        if "\t" in l:
            nome = l.split("\t")[1]
            if nome != SINK:
                return nome
    return None


def garantir_voz():
    """Baixa a voz Piper se faltar. Grava direto no disco (sem segurar 60 MB na RAM)."""
    os.makedirs(VOZ_DIR, exist_ok=True)
    base_url = "https://huggingface.co/rhasspy/piper-voices/resolve/main/pt/pt_BR/faber/medium/"
    faltando = [ext for ext in (".onnx", ".onnx.json")
                if not os.path.exists(VOZ_MODELO if ext == ".onnx" else VOZ_MODELO + ".json")]
    if not faltando:
        return
    with console.status(Text("Baixando modelo de voz Piper PT-BR (Faber Medium)...", style=C_CINZA),
                        spinner="dots", spinner_style=C_ROXO):
        for ext in faltando:
            dest = VOZ_MODELO if ext == ".onnx" else VOZ_MODELO + ".json"
            with requests.get(base_url + "pt_BR-faber-medium" + ext, timeout=60, stream=True) as r:
                r.raise_for_status()
                with open(dest + ".part", "wb") as f:
                    for pedaco in r.iter_content(1 << 20):
                        f.write(pedaco)
            os.replace(dest + ".part", dest)
    ok("Modelo de voz instalado")


def descarregar_loopbacks():
    for m in pactl("list", "short", "modules").splitlines():
        if "module-loopback" in m and f"source={SINK}.monitor" in m:
            pactl("unload-module", m.split("\t")[0])


def garantir_audio_setup():
    global saida_fisica_global
    nomes_sinks = [l.split("\t")[1] for l in pactl("list", "short", "sinks").splitlines() if "\t" in l]

    if SINK not in nomes_sinks:
        pactl("load-module", "module-null-sink", f"sink_name={SINK}",
              f"sink_properties=device.description={SINK}")

    saida_fisica_global = obter_saida_fisica()
    descarregar_loopbacks()
    if saida_fisica_global:
        pactl("load-module", "module-loopback", f"source={SINK}.monitor",
              f"sink={saida_fisica_global}", "latency_msec=40")


def restaurar_audio():
    """Ao sair: devolve os apps para a saída física e remove o loopback (senão o navegador ficaria mudo)."""
    if MANTER_ROTA or not saida_fisica_global:
        return
    try:
        inputs = json.loads(pactl("-f", "json", "list", "sink-inputs") or "[]")
        sinks = json.loads(pactl("-f", "json", "list", "sinks") or "[]")
        destino = next((s["index"] for s in sinks if s.get("name") == SINK), None)
        for i in inputs:
            if i.get("sink") == destino:
                pactl("move-sink-input", str(i["index"]), saida_fisica_global)
    except Exception:
        pass
    descarregar_loopbacks()


def escolher_streams_audio(inputs, sinks, nome_sink):
    destino = next((s["index"] for s in sinks if s.get("name") == nome_sink), None)
    if destino is None:
        return []
    ids = []
    for i in inputs:
        app = (i.get("properties", {}).get("application.name", "") or "").lower()
        binary = (i.get("properties", {}).get("application.process.binary", "") or "").lower()
        media_name = (i.get("properties", {}).get("media.name", "") or "").lower()
        node_name = (i.get("properties", {}).get("node.name", "") or "").lower()

        if any(ign in app or ign in binary or ign in media_name or ign in node_name for ign in IGNORAR_APPS):
            continue

        if i.get("sink") != destino:
            ids.append(i["index"])
    return ids


def rotear_audio_loop(parar):
    while not parar.is_set():
        try:
            raw_inputs = pactl("-f", "json", "list", "sink-inputs")
            raw_sinks = pactl("-f", "json", "list", "sinks")
            inputs = json.loads(raw_inputs) if raw_inputs.strip() else []
            sinks = json.loads(raw_sinks) if raw_sinks.strip() else []

            for idx in escolher_streams_audio(inputs, sinks, SINK):
                pactl("move-sink-input", str(idx), SINK)
        except Exception:
            pass
        parar.wait(1.0)


def carregar_audio(caminho):
    with wave.open(caminho, "rb") as wf:
        n, taxa = wf.getnframes(), wf.getframerate()
        audio = np.frombuffer(wf.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
        return audio, round(n / float(taxa), 1)


def transcrever(model, audio):
    if not tem_voz(audio):
        return ""
    segs, _ = model.transcribe(
        audio,
        language="en",
        vad_filter=USAR_VAD,
        vad_parameters=dict(
            min_speech_duration_ms=250,
            min_silence_duration_ms=400,
            speech_pad_ms=150
        ) if USAR_VAD else None,
        condition_on_previous_text=False,
        beam_size=1,
        temperature=0.0,
        compression_ratio_threshold=2.0,
        no_speech_threshold=0.6,
        without_timestamps=True,
        initial_prompt=None
    )
    txt = " ".join(s.text.strip() for s in segs if s.no_speech_prob < 0.60 and s.text.strip())
    # Trunca loops de repetição do Whisper (como 8-8-8-8... ou S-S-S-S...)
    txt = re.sub(r"(\b\w+[\-\s]?)\1{4,}", "", txt)
    txt = re.sub(r"\[.*?\]|\(.*?\)", "", txt).strip()
    return txt if texto_valido(txt) else ""


def traduzir_ollama(txt):
    url = f"{OLLAMA_URL}/api/generate"
    prompt = (
        "You are a translator. Translate the following English text to Portuguese (Brazil). "
        "Do not include explanations, notes, or foreign non-Portuguese characters. "
        "Output ONLY the translation:\n\n"
        f"{txt}"
    )

    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "keep_alive": "10m",
        "options": {
            "temperature": 0.0,
            "num_predict": 160,
            # trechos curtos: contexto e lote pequenos reduzem o cache e os buffers do modelo
            "num_ctx": 1024,
            "num_batch": 128,
        }
    }
    try:
        r = sessao.post(url, json=payload, timeout=25)
        if r.status_code == 200:
            res = r.json().get("response", "")
            return limpar_traducao(res)
        return f"[Erro Ollama HTTP {r.status_code}]"
    except Exception as e:
        return f"[Erro Ollama: {e}]"


def descarregar_modelo():
    """Tira o modelo da RAM assim que a sessão termina (em vez de esperar o keep_alive)."""
    try:
        sessao.post(f"{OLLAMA_URL}/api/generate", json={"model": OLLAMA_MODEL, "keep_alive": 0}, timeout=5)
        return True
    except Exception:
        return False


def tocar(wav):
    cmd_play = ["paplay", wav]
    if saida_fisica_global:
        cmd_play.extend(["-d", saida_fisica_global])
    subprocess.run(cmd_play, timeout=30)


def worker_voz(fila):
    wav = f"/tmp/fala_pt_{os.getpid()}.wav"
    while True:
        texto = fila.get()
        if texto is None:
            return
        if texto.startswith("[Erro"):
            continue
        try:
            estado["falando"] = True
            texto_limpo = preparar_voz(texto)
            if MODO_VOZ == "espeak":      # voz robótica, quase sem RAM
                r = subprocess.run(["espeak-ng", "-v", "pt-br", "-s", "165", "-w", wav, "--", texto_limpo],
                                   capture_output=True, timeout=20)
                if r.returncode == 0 and os.path.exists(wav) and os.path.getsize(wav) > 500:
                    tocar(wav)
            elif os.path.exists(VOZ_MODELO):  # Piper: sobe só para falar e libera a RAM ao terminar
                r = subprocess.run([sys.executable, "-m", "piper", "-m", VOZ_MODELO, "-f", wav],
                                   input=texto_limpo.encode(), capture_output=True, timeout=20)
                if r.returncode == 0 and os.path.exists(wav) and os.path.getsize(wav) > 500:
                    tocar(wav)
        except Exception:
            pass
        finally:
            estado["falando"] = False
            if os.path.exists(wav):
                try:
                    os.remove(wav)
                except OSError:
                    pass


def worker_traducao(fila_trad, fila_voz):
    while True:
        item = fila_trad.get()
        if item is None:
            fila_trad.task_done()
            return
        en, duracao = item
        estado["traduzindo"] = True
        t0 = time.time()
        pt = traduzir_ollama(en)
        t_trad = time.time() - t0
        estado["traduzindo"] = False
        mostrar_traducao(en, pt, duracao, t_trad)
        historico_en.append(en)
        historico_pt.append(pt)
        if fila_voz is not None and not pt.startswith("[Erro"):
            enfileirar_voz(fila_voz, pt)
        fila_trad.task_done()
        liberar_memoria()


def salvar_md():
    data = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    os.makedirs(TRANSCRICAO_DIR, exist_ok=True)
    for lista, nome, titulo in ((historico_en, "EN", "Transcrição em Inglês"),
                                (historico_pt, "PT", "Transcrição Traduzida (Português)")):
        if lista:
            caminho = os.path.join(TRANSCRICAO_DIR, f"transcricao_{nome}_{data}.md")
            with open(caminho, "w", encoding="utf-8") as f:
                f.write(f"# {titulo}\n\n" + "\n\n".join(lista))
            ok(f"Arquivo salvo: {caminho}")


def main():
    global MODO_VOZ, OLLAMA_MODEL
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if args:
        OLLAMA_MODEL = args[0]
    if "--sem-voz" in sys.argv:
        MODO_VOZ = None
    elif "--voz-leve" in sys.argv:
        MODO_VOZ = "espeak"

    from faster_whisper import WhisperModel

    console.clear()
    console.print(Text("\n  Iniciando…\n", style=f"bold {C_ROXO}"))

    if MODO_VOZ == "espeak" and not shutil.which("espeak-ng"):
        info("espeak-ng não encontrado (sudo dnf install espeak-ng); seguindo sem voz.")
        MODO_VOZ = None
    if MODO_VOZ == "piper":
        garantir_voz()
    garantir_audio_setup()

    os.makedirs(CHUNK_DIR, exist_ok=True)
    for velho in glob.glob(f"{CHUNK_DIR}/*.wav"):
        try:
            os.remove(velho)
        except OSError:
            pass

    mostrar_cabecalho()

    parar = threading.Event()
    t_rota = threading.Thread(target=rotear_audio_loop, args=(parar,), daemon=True)
    t_rota.start()

    ffmpeg = subprocess.Popen(
        ["ffmpeg", "-nostdin", "-loglevel", "quiet", "-y", "-f", "pulse", "-i", f"{SINK}.monitor",
         "-ac", "1", "-ar", "16000", "-f", "segment", "-segment_time", str(SEGUNDOS_CHUNK),
         "-strftime", "1", f"{CHUNK_DIR}/audio_%Y%m%d_%H%M%S.wav"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    fila_trad = queue.Queue()
    fila_voz = queue.Queue(maxsize=FILA_VOZ_MAX) if MODO_VOZ else None
    if fila_voz is not None:
        threading.Thread(target=worker_voz, args=(fila_voz,), daemon=True).start()
    threading.Thread(target=worker_traducao, args=(fila_trad, fila_voz), daemon=True).start()

    origem = MODEL_PATH if os.path.isdir(MODEL_PATH) else WHISPER_NOME_MODELO
    with console.status(Text(f"Carregando Faster-Whisper ({WHISPER_NOME_MODELO} / INT8)…", style=C_CINZA),
                        spinner="dots", spinner_style=C_ROXO):
        model = WhisperModel(origem, device="cpu", compute_type="int8", cpu_threads=THREADS, num_workers=1)
    liberar_memoria()
    ok("Pipeline pronto. Dê play no vídeo. Ctrl+C para encerrar.")
    console.print()

    buffer_en, tempo_buffer, sem_fala, passo = "", 0.0, 0, 0
    inicio, ouviu_algo = time.time(), False
    ultimo_ram, ultimo_trim = 0.0, time.time()
    feitos = set()

    def enviar():
        nonlocal buffer_en, tempo_buffer, sem_fala
        fila_trad.put((buffer_en.strip(), tempo_buffer))
        buffer_en, tempo_buffer, sem_fala = "", 0.0, 0

    def encerrar():
        parar.set()
        ffmpeg.terminate()
        t_rota.join(timeout=3)
        if buffer_en.strip():
            enviar()
        console.print()
        console.print(Rule(Text(" Encerrando ", style=f"bold {C_ROXO}"), style=C_CINZA))
        with console.status(Text("Finalizando traduções e síntese de voz pendentes…", style=C_CINZA),
                            spinner="dots", spinner_style=C_AMARELO):
            fim = time.time() + 30
            while fila_trad.unfinished_tasks and time.time() < fim:
                time.sleep(0.3)
            if fila_voz is not None:
                fila_voz.put(None)
        salvar_md()
        if descarregar_modelo():
            ok(f"Modelo '{OLLAMA_MODEL}' descarregado da RAM")
        restaurar_audio()
        for f in glob.glob(f"{CHUNK_DIR}/*.wav"):
            try:
                os.remove(f)
            except OSError:
                pass
        duracao_total = int(time.time() - inicio)
        resumo = Table.grid(padding=(0, 2))
        resumo.add_column(style=C_CINZA, justify="right")
        resumo.add_column(style="white")
        resumo.add_row("Trechos traduzidos", str(len(historico_pt)))
        resumo.add_row("Tempo de sessão", f"{duracao_total // 60}min {duracao_total % 60}s")
        console.print(Panel(resumo, title=Text(" Resumo ", style=f"bold {C_VERDE}"),
                            box=box.ROUNDED, border_style=C_CINZA, padding=(1, 3), expand=False))

    status = console.status(linha_status("", False, inicio, 0), spinner="dots", spinner_style=C_CIANO)
    status.start()
    try:
        while True:
            todos = sorted(glob.glob(f"{CHUNK_DIR}/audio_*.wav"))
            novos = [f for f in todos[:-1] if f not in feitos]
            for f in novos:
                feitos.add(f)
                try:
                    audio, dur = carregar_audio(f)
                    txt = transcrever(model, audio)
                    del audio
                except Exception:
                    txt, dur = "", SEGUNDOS_CHUNK
                finally:
                    try:
                        os.remove(f)
                    except OSError:
                        pass
                if txt:
                    ouviu_algo = True
                    buffer_en += (" " if buffer_en else "") + txt
                    tempo_buffer += dur
                    sem_fala = 0
                else:
                    sem_fala += 1
                if deve_enviar(buffer_en, sem_fala):
                    enviar()
                status.update(linha_status(buffer_en, ouviu_algo, inicio, passo))
            feitos &= set(todos)
            if not novos:
                agora = time.time()
                if agora - ultimo_ram > 3:
                    eu, oll = ram_processos()
                    ram["txt"] = f"RAM script {eu:.0f} MB · ollama {oll:.0f} MB"
                    ultimo_ram = agora
                if agora - ultimo_trim > 60:
                    liberar_memoria()
                    ultimo_trim = agora
                status.update(linha_status(buffer_en, ouviu_algo, inicio, passo))
                passo += 1
                time.sleep(0.4)
    except KeyboardInterrupt:
        pass
    finally:
        status.stop()
        encerrar()


if __name__ == "__main__":
    main()
