"""Teste da qualidade do ao vivo: quem escolheu HD (Alta) tem que continuar em HD depois de reiniciar.
O FTCam abre no leve (mais estável) e precisa voltar pro Alta sozinho.
Roda no GitHub antes de publicar: python testes/teste_hd.py pc"""
import os
import sys
import time

PC = os.path.abspath(sys.argv[1])
sys.path.insert(0, PC)
os.chdir(PC)

import core  # noqa: E402
import engine  # noqa: E402

falhas = []


def confere(nome, cond, extra=""):
    print(("ok   " if cond else "FALHOU ") + nome + (f"  [{extra}]" if extra and not cond else ""), flush=True)
    if not cond:
        falhas.append(nome)


antes = core.CONFIG_PATH.read_bytes() if core.CONFIG_PATH.exists() else None
try:
    cfg = core.Config()
    cfg.upsert_camera({"id": "hd1", "nome": "HD", "ip": "127.0.0.9", "ativa": True, "ao_vivo_alta": True})
    cfg.upsert_camera({"id": "hd2", "nome": "Trocou", "ip": "127.0.0.8", "ativa": True, "ao_vivo_alta": True})
    engine.Manager.ESPERA_ALTA = 1.5
    mgr = engine.Manager(cfg)
    mgr.sync()
    w1, w2 = mgr.workers["hd1"], mgr.workers["hd2"]
    confere("abre no leve (mais estável)", w1.cam["ao_vivo_alta"] is False)

    # o usuário trocou a hd2 pro leve antes do religar: não pode voltar pro Alta à força
    c2 = next(c for c in cfg.get()["cameras"] if c["id"] == "hd2")
    cfg.upsert_camera(dict(c2, ao_vivo_alta=False))

    time.sleep(3)
    confere("volta sozinho pro HD escolhido", w1.cam["ao_vivo_alta"] is True)
    confere("a escolha continua salva na configuração",
            next(c for c in cfg.get()["cameras"] if c["id"] == "hd1")["ao_vivo_alta"] is True)
    confere("quem trocou pro leve continua no leve", w2.cam["ao_vivo_alta"] is False)
    mgr.stop_all()
finally:
    if antes is None:
        core.CONFIG_PATH.unlink(missing_ok=True)
    else:
        core.CONFIG_PATH.write_bytes(antes)

print("\n" + ("TUDO OK" if not falhas else f"{len(falhas)} FALHA(S): {falhas}"), flush=True)
os._exit(1 if falhas else 0)  # sai na hora: as câmeras de mentira deixam threads tentando conectar
