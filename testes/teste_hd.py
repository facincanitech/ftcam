"""Teste da qualidade do ao vivo: quem escolheu HD (Alta) tem que continuar em HD depois de reiniciar.
O FTCam abre direto na qualidade salva (antes abria no leve e o dono trocava na mão toda vez).
Roda no GitHub antes de publicar: python testes/teste_hd.py pc"""
import os
import sys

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
    cfg.upsert_camera({"id": "lv1", "nome": "Leve", "ip": "127.0.0.8", "ativa": True, "ao_vivo_alta": False})
    mgr = engine.Manager(cfg)
    mgr.sync()
    w1, w2 = mgr.workers["hd1"], mgr.workers["lv1"]
    confere("câmera salva em HD abre direto em HD", w1.cam["ao_vivo_alta"] is True)
    confere("o painel já mostra Alta ao abrir", w1.status()["qualidade"] == "alta")
    confere("câmera salva no leve abre no leve", w2.cam["ao_vivo_alta"] is False)
    confere("a escolha continua salva na configuração",
            next(c for c in cfg.get()["cameras"] if c["id"] == "hd1")["ao_vivo_alta"] is True)
    # reiniciar o FTCam (fechar e abrir de novo): continua em HD
    mgr.stop_all()
    mgr2 = engine.Manager(cfg)
    mgr2.sync()
    confere("depois de reiniciar continua em HD", mgr2.workers["hd1"].cam["ao_vivo_alta"] is True)
    mgr2.stop_all()
finally:
    if antes is None:
        core.CONFIG_PATH.unlink(missing_ok=True)
    else:
        core.CONFIG_PATH.write_bytes(antes)

print("\n" + ("TUDO OK" if not falhas else f"{len(falhas)} FALHA(S): {falhas}"), flush=True)
os._exit(1 if falhas else 0)  # sai na hora: as câmeras de mentira deixam threads tentando conectar
