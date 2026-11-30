"""Vigia do FTCam.

Roda de tempos em tempos (tarefa agendada do Windows). Se o FTCam caiu
— a porta do painel não responde — e NÃO foi o usuário que mandou sair,
abre o FTCam de novo. É a rede de segurança caso o programa feche sozinho.
"""
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parent
DADOS = AQUI / "dados"
FLAG_PARADO = DADOS / "parado.flag"      # existe = usuário clicou em "Sair"; não reabrir
CONFIG = DADOS / "config.json"


def _porta():
    try:
        c = json.loads(CONFIG.read_text(encoding="utf-8"))
        return int(c["painel"]["porta"])
    except Exception:
        return 8080


def _responde(p):
    with socket.socket() as s:
        s.settimeout(1.5)
        return s.connect_ex(("127.0.0.1", p)) == 0


def main():
    p = _porta()
    # confere algumas vezes (~18s): evita reabrir durante o reinício da atualização,
    # que leva alguns segundos com a porta fechada
    for _ in range(6):
        if _responde(p):
            return                      # FTCam de pé: nada a fazer
        time.sleep(3)
    if FLAG_PARADO.exists():
        return                          # foi o usuário que fechou de propósito
    # caiu mesmo: reabre maximizado e visível (não fullscreen)
    flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0   # DETACHED | NEW_GROUP
    try:
        subprocess.Popen(
            [sys.executable, str(AQUI / "app.py"), "--atualizado"],  # volta maximizado, não fullscreen
            cwd=str(AQUI), creationflags=flags, close_fds=True,
        )
    except Exception:
        pass


if __name__ == "__main__":
    main()
