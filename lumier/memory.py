"""Utilitários de memória: malloc trim, RSS, limpeza."""
import gc
import os
import ctypes


_libc = None
try:
    _libc = ctypes.CDLL("libc.so.6")
    _libc.mallopt(-8, 2)  # M_ARENA_MAX = 2
except Exception:
    _libc = None


def liberar_memoria() -> None:
    gc.collect()
    if _libc:
        try:
            _libc.malloc_trim(0)
        except Exception:
            pass


def _rss_mb(pid: int) -> float:
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmRSS"):
                    return int(line.split()[1]) / 1024
    except OSError:
        pass
    return 0.0


def ram_processos() -> tuple[float, float]:
    """Retorna (RAM script MB, RAM ollama MB somada)."""
    eu = _rss_mb(os.getpid())
    ollama = 0.0
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                with open(f"/proc/{d}/comm") as f:
                    if f.read().strip() == "ollama":
                        ollama += _rss_mb(int(d))
            except OSError:
                pass
    return eu, ollama
