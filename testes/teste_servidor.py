"""Teste do acesso ao servidor do FTCam (passe da conta, PC sem conta, site malicioso no PC).
Roda no GitHub antes de publicar: python testes/teste_servidor.py pc"""
import hashlib
import hmac
import json
import os
import sys
import time

PC = os.path.abspath(sys.argv[1])
sys.path.insert(0, PC)
os.chdir(PC)

import core  # noqa: E402
import engine  # noqa: E402
import remoto  # noqa: E402
import web  # noqa: E402

cfg = core.Config()
mgr = engine.Manager(cfg)
app = web.create_app(cfg, mgr)
c = app.test_client()
REDE = {"REMOTE_ADDR": "192.168.1.50"}
LOCAL = {"REMOTE_ADDR": "127.0.0.1"}
falhas = []


def confere(nome, cond, extra=""):
    print(("ok   " if cond else "FALHOU ") + nome + (f"  [{extra}]" if extra and not cond else ""), flush=True)
    if not cond:
        falhas.append(nome)


def passe(quem="dono@gmail.com", exp=None, ident=None):
    ident = ident or remoto.identidade()
    exp = int(time.time()) + 300 if exp is None else exp
    sig = hmac.new(ident["segredo"].encode(), f"{ident['id']}|{quem}|{exp}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"{quem}|{exp}|{sig}"


remoto.CONTA_PATH.unlink(missing_ok=True)

r = c.get("/api/ping", environ_base=REDE)
confere("ping responde pela rede sem login", r.status_code == 200 and r.json["id"] == remoto.identidade()["id"])

confere("PC local abre o estado", c.get("/api/estado", environ_base=LOCAL).status_code == 200)

r = c.get("/api/ping", environ_base=LOCAL, headers={"Host": "127.0.0.1:8080"})
confere("cão de guarda consegue perguntar ao próprio PC (/api/ping)", r.status_code == 200)

r = c.post("/api/config", json={"webhook_alerta": "https://mal.example/x"}, environ_base=LOCAL,
           headers={"Origin": "https://mal.example"})
confere("site malicioso no PC NÃO muda config", r.status_code == 403)
confere("webhook continua vazio", cfg.get()["webhook_alerta"] == "")

r = c.post("/api/config", data=json.dumps({"dias_guardar": 0}), content_type="text/plain",
           environ_base=LOCAL, headers={"Origin": "null"})
confere("POST text/plain de origem null bloqueado", r.status_code == 403)

r = c.post("/api/log", json={"msg": "teste"}, environ_base=LOCAL, headers={"Origin": "http://127.0.0.1:8080"})
confere("a própria tela do PC continua podendo salvar", r.status_code == 200)

r = c.get("/api/estado", environ_base=LOCAL, headers={"Host": "mal.example:8080"})
confere("DNS rebinding (Host estranho) bloqueado", r.status_code == 403)

r = c.post("/api/conta", json={"token": "x"}, environ_base=LOCAL, headers={"Origin": "https://mal.example"})
confere("site malicioso NÃO consegue vincular conta", r.status_code == 403)

r = c.get("/api/estado", environ_base=REDE)
confere("pela rede, PC sem conta = bloqueado", r.status_code == 403 and "ligado a uma conta" in r.get_data(True))

def jwt_falso(email):
    import base64
    b = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    return b({"alg": "HS256"}) + "." + b({"email": email, "exp": int(time.time()) + 3600}) + ".assinatura"


# o PC entrou com a conta do dono (o email vem do login que o PC guardou)
remoto.CONTA_PATH.write_text(json.dumps({"token": jwt_falso("Dono@gmail.com"), "nome": "Casa"}), encoding="utf-8")

r = c.get("/api/estado", environ_base=REDE)
confere("pela rede, sem passe = bloqueado", r.status_code == 403)

r = c.get("/api/estado?passe=" + passe(), environ_base=REDE)
confere("passe válido entra", r.status_code == 200, r.status_code)
confere("passe válido grava cookie", "ftok=" in (r.headers.get("Set-Cookie") or ""))

c2 = app.test_client()
c2.get("/api/estado?passe=" + passe(), environ_base=REDE)
confere("cookie do passe vale nas próximas chamadas", c2.get("/api/config", environ_base=REDE).status_code == 200)

c3 = app.test_client()
confere("passe vencido = bloqueado",
        c3.get("/api/estado?passe=" + passe(exp=int(time.time()) - 600), environ_base=REDE).status_code == 403)
p = passe()
confere("passe adulterado (outro email) = bloqueado",
        c3.get("/api/estado?passe=" + p.replace("dono@", "outro@"), environ_base=REDE).status_code == 403)
outro = {"id": "00000000-0000-0000-0000-000000000000", "segredo": "abc"}
confere("passe de OUTRO PC = bloqueado",
        c3.get("/api/estado?passe=" + passe(ident=outro), environ_base=REDE).status_code == 403)
r = c3.get("/api/foto/naoexiste?passe=" + passe(), environ_base=REDE)
confere("foto pela rede com passe (Início do app)", r.status_code == 404)
confere("foto pela rede: o app consegue ler (até o 404, pra saber que está em casa)",
        r.headers.get("Access-Control-Allow-Origin") == "*")
r = app.test_client().get("/api/foto/naoexiste", environ_base=REDE)
confere("foto pela rede sem login continua bloqueada", r.status_code == 403)
r = c.get("/api/foto/naoexiste", environ_base=LOCAL, headers={"Host": "127.0.0.1:8080"})
confere("no próprio PC a foto NÃO libera leitura pra outro site",
        "Access-Control-Allow-Origin" not in r.headers, dict(r.headers))
confere("largura inválida não derruba", c3.get("/api/foto/naoexiste?larg=abc&passe=" + passe(),
                                                environ_base=REDE).status_code in (400, 404))

# quadro pequeno do Início: diminui, reaproveita e não serve imagem velha
import threading as _th, types as _ty  # noqa: E401,E402
import numpy as _np  # noqa: E402
_w = _ty.SimpleNamespace(_previa=(None, 0, None), frame_lock=_th.Lock(),
                         frame=_np.zeros((1080, 1920, 3), _np.uint8), frame_t=time.time())
_j = engine.CameraWorker.jpeg_previa(_w, 480)
import cv2  # noqa: E402
_img = cv2.imdecode(_np.frombuffer(_j, _np.uint8), cv2.IMREAD_COLOR) if _j else None
confere("prévia do Início sai com 480 px", _img is not None and _img.shape[1] == 480 and _img.shape[0] == 270,
        None if _img is None else _img.shape)
confere("prévia reaproveitada no mesmo quadro", engine.CameraWorker.jpeg_previa(_w, 480) is _j)
_w.frame_t = time.time() - 60
confere("câmera parada: sem prévia velha", engine.CameraWorker.jpeg_previa(_w, 480) is None)

# ---- dono x convidado (família, ex.: a mãe) pela rede ----
vf = set(app.view_functions)
confere("lista 'só no PC' só tem rotas que existem (nome errado = proteção calada)",
        app.config["FT_SO_NO_PC"] <= vf, app.config["FT_SO_NO_PC"] - vf)
confere("lista 'família pode' só tem rotas que existem", app.config["FT_FAMILIA_PODE"] <= vf,
        app.config["FT_FAMILIA_PODE"] - vf)
dono = app.test_client()
r = dono.get("/api/estado?passe=" + passe("dono@gmail.com"), environ_base=REDE)
confere("dono: estado diz que pode mexer", r.status_code == 200 and r.json.get("pode_mexer") is True)
mae = app.test_client()
r = mae.get("/api/estado?passe=" + passe("mae@gmail.com"), environ_base=REDE)
confere("família entra e vê as câmeras", r.status_code == 200)
confere("família: estado diz que não mexe nos ajustes (a tela esconde o ícone)", r.json.get("pode_mexer") is False)
r = mae.post("/api/config", json={"dias_guardar": 1}, environ_base=REDE)
confere("família NÃO muda os ajustes", r.status_code == 403 and "dono" in r.get_data(True), r.status_code)
confere("família NÃO mexe nas câmeras",
        mae.post("/api/cameras", json={"nome": "x"}, environ_base=REDE).status_code == 403)
# 404 = passou da trava e só não achou a câmera de mentira
confere("família troca HD/leve",
        mae.post("/api/cameras/naoexiste/qualidade", json={"alta": True}, environ_base=REDE).status_code == 404)
confere("família liga luz/sirene/noturno",
        mae.post("/api/cameras/naoexiste/tapo", json={"acao": "led", "valor": 1}, environ_base=REDE).status_code == 404)
confere("família NÃO liga a privacidade (desliga a gravação)",
        mae.post("/api/cameras/naoexiste/tapo", json={"acao": "privacidade", "valor": 1}, environ_base=REDE).status_code == 403)
dias = cfg.get()["dias_guardar"]; porta = cfg.get()["painel"]["porta"]
r = dono.post("/api/config", json={"dias_guardar": dias + 1, "painel": {"porta": 9999}}, environ_base=REDE)
confere("dono muda ajuste pelo app", r.status_code == 200 and cfg.get()["dias_guardar"] == dias + 1, r.status_code)
confere("...mas não a porta do painel (trancaria o PC pra fora)", cfg.get()["painel"]["porta"] == porta)
cfg.update_global({"dias_guardar": dias})
confere("dono NÃO apaga alertas pelo app (só no PC)",
        dono.delete("/api/alertas", json={"ids": []}, environ_base=REDE).status_code == 403)
confere("dono NÃO apaga câmera pelo app (só no PC)",
        dono.delete("/api/cameras/naoexiste", environ_base=REDE).status_code == 403)
r = c.post("/api/config", json={"dias_guardar": dias}, environ_base=LOCAL, headers={"Origin": "http://127.0.0.1:8080"})
confere("no próprio PC continua mexendo em tudo", r.status_code == 200)

# ---- adicionar câmera pelo app: o APK leva o pedido com o passe no cabeçalho, sem cookie ----
app_dono = {"X-FTPasse": passe("dono@gmail.com")}
app_mae = {"X-FTPasse": passe("mae@gmail.com")}
nova = {"nome": "Portão", "ip": "192.168.1.77", "usuario": "u", "senha": "s", "ativa": False}  # desligada: não abre câmera
r = app.test_client().post("/api/cameras", json=nova, environ_base=REDE, headers=app_dono)
cid = (r.get_json(silent=True) or {}).get("camera", {}).get("id")
confere("dono adiciona câmera pelo app (passe no cabeçalho)", r.status_code == 200 and cid and
        any(x["id"] == cid and x["ip"] == "192.168.1.77" for x in cfg.get()["cameras"]), r.status_code)
confere("...e a resposta não devolve a senha", (r.get_json(silent=True) or {}).get("camera", {}).get("senha") == "••••••")
cam = next(x for x in app.test_client().get("/api/config", environ_base=REDE, headers=app_dono).json["cameras"] if x["id"] == cid)
cam["nome"] = "Portão da frente"
r = app.test_client().post("/api/cameras", json=cam, environ_base=REDE, headers=app_dono)
salva = next((x for x in cfg.get()["cameras"] if x["id"] == cid), {})
confere("dono renomeia pelo app e a senha mascarada continua a mesma",
        r.status_code == 200 and salva.get("nome") == "Portão da frente" and salva.get("senha") == "s", salva)
confere("família NÃO adiciona câmera pelo app",
        app.test_client().post("/api/cameras", json=nova, environ_base=REDE, headers=app_mae).status_code == 403)
confere("família NÃO manda o PC procurar câmeras",
        app.test_client().post("/api/descobrir", json={}, environ_base=REDE, headers=app_mae).status_code == 403)
confere("família NÃO testa câmera (mandaria senha de câmera pelo PC)",
        app.test_client().post("/api/cameras/testar", json=nova, environ_base=REDE, headers=app_mae).status_code == 403)
confere("sem passe ninguém adiciona", app.test_client().post("/api/cameras", json=nova, environ_base=REDE).status_code == 403)
antes = len(cfg.get()["cameras"])
r = app.test_client().post("/api/cameras", json={**nova, "senha": "outra"}, environ_base=REDE, headers=app_dono)
salva = next((x for x in cfg.get()["cameras"] if x["id"] == cid), {})
confere("adicionar a MESMA câmera de novo atualiza a que existe (não vira 14 câmeras)",
        r.status_code == 200 and len(cfg.get()["cameras"]) == antes and r.json["camera"]["id"] == cid
        and salva.get("senha") == "outra", (len(cfg.get()["cameras"]), antes))
r = app.test_client().post("/api/cameras", json={**nova, "stream_gravacao": "canal2"}, environ_base=REDE, headers=app_dono)
cid2 = r.json["camera"]["id"]
confere("mesmo IP com outro canal (gravador NVR) continua sendo câmera separada", cid2 != cid and len(cfg.get()["cameras"]) == antes + 1)
cfg.remove_camera(cid2)
cfg.remove_camera(cid)

remoto.CONTA_PATH.unlink(missing_ok=True)
print("\n" + ("TUDO OK" if not falhas else f"{len(falhas)} FALHA(S): {falhas}"), flush=True)
os._exit(1 if falhas else 0)  # sai na hora: o gerente das câmeras deixa threads rodando
