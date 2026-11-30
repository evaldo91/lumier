"""Gerenciamento de áudio: PulseAudio/PipeWire, sinks, loopbacks, roteamento."""
import json
import subprocess
import threading
import time
from pathlib import Path

from .config import SINK, IGNORAR_APPS, MANTER_ROTA


def _pactl(*args: str) -> str:
    return subprocess.run(["pactl", *args], capture_output=True, text=True).stdout


def obter_saida_fisica() -> str | None:
    """Retorna o sink físico padrão (não o SINK virtual)."""
    def_sink = _pactl("get-default-sink").strip()
    if def_sink and def_sink != SINK:
        return def_sink
    for line in _pactl("list", "short", "sinks").splitlines():
        if "\t" in line:
            nome = line.split("\t")[1]
            if nome != SINK:
                return nome
    return None


def garantir_sink_virtual() -> None:
    """Cria o sink null (Sink_Navegador) se não existir."""
    nomes = [l.split("\t")[1] for l in _pactl("list", "short", "sinks").splitlines() if "\t" in l]
    if SINK not in nomes:
        _pactl("load-module", "module-null-sink", f"sink_name={SINK}",
               f"sink_properties=device.description={SINK}")


def descarregar_loopbacks() -> None:
    """Remove loopbacks apontando para o SINK.monitor."""
    for line in _pactl("list", "short", "modules").splitlines():
        if "module-loopback" in line and f"source={SINK}.monitor" in line:
            _pactl("unload-module", line.split("\t")[0])


def criar_loopback_saida(saida_fisica: str) -> None:
    """Cria loopback do SINK.monitor para a saída física (você ouve o original)."""
    _pactl("load-module", "module-loopback", f"source={SINK}.monitor",
           f"sink={saida_fisica}", "latency_msec=40")


def rotear_streams_para_sink(saida_fisica: str, stop_event: threading.Event) -> None:
    """Move streams de apps do navegador para o SINK virtual (loop contínuo)."""
    while not stop_event.is_set():
        try:
            raw_inputs = _pactl("-f", "json", "list", "sink-inputs")
            raw_sinks = _pactl("-f", "json", "list", "sinks")
            inputs = json.loads(raw_inputs) if raw_inputs.strip() else []
            sinks = json.loads(raw_sinks) if raw_sinks.strip() else []

            destino = next((s["index"] for s in sinks if s.get("name") == SINK), None)
            if destino is None:
                time.sleep(1.0)
                continue

            for inp in inputs:
                props = inp.get("properties", {})
                app = (props.get("application.name", "") or "").lower()
                binary = (props.get("application.process.binary", "") or "").lower()
                media = (props.get("media.name", "") or "").lower()
                node = (props.get("node.name", "") or "").lower()

                if any(ign in app or ign in binary or ign in media or ign in node
                       for ign in IGNORAR_APPS):
                    continue

                if inp.get("sink") != destino:
                    _pactl("move-sink-input", str(inp["index"]), SINK)
        except Exception:
            pass
        stop_event.wait(1.0)


def restaurar_roteamento(saida_fisica: str) -> None:
    """Devolve streams para a saída física e remove loopbacks ao encerrar."""
    if MANTER_ROTA or not saida_fisica:
        return
    try:
        raw_inputs = _pactl("-f", "json", "list", "sink-inputs")
        raw_sinks = _pactl("-f", "json", "list", "sinks")
        inputs = json.loads(raw_inputs) if raw_inputs.strip() else []
        sinks = json.loads(raw_sinks) if raw_sinks.strip() else []

        destino = next((s["index"] for s in sinks if s.get("name") == SINK), None)
        if destino:
            for inp in inputs:
                if inp.get("sink") == destino:
                    _pactl("move-sink-input", str(inp["index"]), saida_fisica)
    except Exception:
        pass
    descarregar_loopbacks()


def configurar_audio() -> str | None:
    """Configuração completa: sink virtual + loopback saída + roteamento."""
    garantir_sink_virtual()
    saida_fisica = obter_saida_fisica()
    descarregar_loopbacks()
    if saida_fisica:
        criar_loopback_saida(saida_fisica)
    return saida_fisica
