"""Interface Rich: cabeçalho, painéis de tradução, status, resumo."""
import time
from datetime import datetime
from rich import box
from rich.console import Console, Group
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from .config import CORES, WHISPER_MODEL, OLLAMA_MODEL


console = Console(highlight=False)


def _cor(nome: str) -> str:
    return CORES.get(nome, "white")


def ok(msg: str) -> None:
    console.print(Text.assemble(("  ✔ ", f"bold {_cor('verde')}"), (msg, _cor('cinza'))))


def info(msg: str) -> None:
    console.print(Text.assemble(("  • ", _cor('cinza')), (msg, _cor('cinza'))))


def nome_voz(modo: str | None) -> str:
    if modo == "piper":
        return "Piper · pt_BR-faber-medium"
    if modo == "espeak":
        return "espeak-ng · voz leve"
    return "desligada"


def mostrar_cabecalho(sink: str, saida_fisica: str | None, modo_voz: str | None,
                      usar_vad: bool, threads: int, chunk_seg: int, max_palavras: int) -> None:
    console.clear()
    titulo = Text("LUMIER  ·  EN → PT-BR", style=f"bold {_cor('roxo')}", justify="center")
    t = Table.grid(padding=(0, 2))
    t.add_column(style=_cor('cinza'), justify="right")
    t.add_column(style="white")
    t.add_row("Transcrição", f"Faster-Whisper · {WHISPER_MODEL} · int8 · VAD {'on' if usar_vad else 'off'}")
    t.add_row("Tradução", f"Ollama · {OLLAMA_MODEL}")
    t.add_row("Voz", nome_voz(modo_voz))
    t.add_row("Entrada", f"{sink}.monitor")
    t.add_row("Saída", str(saida_fisica))
    t.add_row("Chunk", f"{chunk_seg}s · envio com {max_palavras}+ palavras")
    console.print(Panel(Group(titulo, Rule(style=_cor('cinza')), t),
                        box=box.ROUNDED, border_style=_cor('roxo'), padding=(1, 3)))
    console.print()


def mostrar_traducao(en: str, pt: str, duracao: float, t_trad: float) -> None:
    erro = pt.startswith("[Erro")
    cor_pt = _cor('vermelho') if erro else _cor('verde')
    corpo = Group(
        Text("EN", style=f"bold {_cor('ciano')}"),
        Text(en, style=_cor('ciano')),
        Text(""),
        Text("PT", style=f"bold {cor_pt}"),
        Text(pt, style=cor_pt),
    )
    titulo = Text.assemble((f" #{len(en) + 1} ", f"bold {_cor('roxo')}"),
                           (datetime.now().strftime("%H:%M:%S "), _cor('cinza')))
    sub = Text(f" {duracao:.1f}s áudio · {len(en.split())}→{len(pt.split())} palavras · "
               f"tradução {t_trad:.1f}s ", style=_cor('amarelo'))
    console.print(Panel(corpo, title=titulo, title_align="left", subtitle=sub,
                        subtitle_align="right", box=box.ROUNDED,
                        border_style=_cor('vermelho') if erro else _cor('cinza'),
                        padding=(1, 2)))


def linha_status(buffer_en: str, traduzindo: bool, falando: bool,
                 ouviu_algo: bool, inicio: float, ram_txt: str) -> Text:
    if traduzindo:
        icone, msg, cor = "◆", f"Traduzindo com {OLLAMA_MODEL}", _cor('amarelo')
    elif falando:
        icone, msg, cor = "♪", "Falando em português", _cor('verde')
    elif not ouviu_algo and time.time() - inicio > 25:
        icone, msg, cor = "!", "Aguardando áudio do navegador/vídeo", _cor('amarelo')
    else:
        icone, msg, cor = "●", "Escutando o áudio do sistema", _cor('ciano')
    t = Text.assemble((f" {icone} ", f"bold {cor}"), (msg, cor))
    if buffer_en.strip():
        prev = buffer_en.strip()
        prev = ("…" + prev[-60:]) if len(prev) > 60 else prev
        t.append(f"   {prev}", style=f"italic {_cor('cinza')}")
    if ram_txt:
        t.append(f"   {ram_txt}", style=_cor('cinza'))
    return t


def mostrar_resumo(total_traduzidos: int, duracao_total: int) -> None:
    resumo = Table.grid(padding=(0, 2))
    resumo.add_column(style=_cor('cinza'), justify="right")
    resumo.add_column(style="white")
    resumo.add_row("Trechos traduzidos", str(total_traduzidos))
    resumo.add_row("Tempo de sessão", f"{duracao_total // 60}min {duracao_total % 60}s")
    console.print(Panel(resumo, title=Text(" Resumo ", style=f"bold {_cor('verde')}"),
                        box=box.ROUNDED, border_style=_cor('cinza'), padding=(1, 3), expand=False))
