"""Teste da cota do Supabase (grátis: 500 mil chamadas por mês; a 1.2.3 estourou em poucos dias):
- PC parado esperando aparelhos: espera longa = poucas chamadas, sem pc_online a cada volta;
- Supabase com a função antiga (sem espera longa): não vira martelada (ritmo de antes, 1,5 s);
- cota acabou (402): espera e tenta de novo bem devagar, e anota no diário;
- presença: 1x por minuto sem o acesso de fora; com ele, só quando muda (ou a cada 15 min);
- laço travado: o vigia percebe e sobe outro sozinho (na 1.2.3 ele morria quieto).
Supabase de mentira aqui mesmo, nada sai do PC. Roda no GitHub antes de publicar:
python testes/teste_cota.py pc"""
import json
import logging
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PC = os.path.abspath(sys.argv[1])
sys.path.insert(0, PC)
os.chdir(PC)

import remoto  # noqa: E402

falhas = []
DORME = time.sleep   # o de verdade (o teste da presença troca o relógio do remoto)


def confere(nome, cond, extra=""):
    print(("ok   " if cond else "FALHOU ") + nome + (f"  [{extra}]" if extra and not cond else ""), flush=True)
    if not cond:
        falhas.append(nome)


# ------------------------------------------------------------ diário (o que o PC anota)
DIARIO = []


class Pega(logging.Handler):
    def emit(self, r):
        DIARIO.append(r.getMessage())


logging.getLogger("ftcam").addHandler(Pega())

# ------------------------------------------------------------ Supabase de mentira
CHAMADAS, TRAVA = [], threading.Lock()
MODO = {"v": "longa"}   # longa = função nova (segura a pergunta) | antiga = responde na hora | 402 = cota acabou


class Falso(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, st=200):
        b = json.dumps(obj).encode()
        self.send_response(st)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        fn = self.path.rsplit("/", 1)[-1]
        with TRAVA:
            CHAMADAS.append((time.time(), fn, b.get("acao"), b.get("sessao"), b.get("esperar")))
        if MODO["v"] == "402":
            return self._json({"message": "Service for this project is restricted"}, 402)
        if fn == "ftcam-ice":
            return self._json({"iceServers": [], "turn": False})
        if b.get("acao") == "buscar":
            if MODO["v"] == "longa":
                DORME(min(float(b.get("esperar") or 0), 55))
            return self._json({"sinais": [], "agora": "2026-01-01T00:00:00Z"})
        return self._json({"ok": True})


srv = ThreadingHTTPServer(("127.0.0.1", 0), Falso)
threading.Thread(target=srv.serve_forever, daemon=True).start()
remoto.FUNCS = f"http://127.0.0.1:{srv.server_address[1]}/f/"
remoto.identidade = lambda: {"id": "11111111-2222-4333-8444-555555555555", "segredo": "s"}
remoto.ligado_a_conta = lambda: True


def conta(acao=None, fn=None, desde=0.0):
    with TRAVA:
        return sum(1 for t, f, a, _s, _e in CHAMADAS if t >= desde and (acao is None or a == acao) and (fn is None or f == fn))


# ------------------------------------------------------------ presença (relógio de mentira)
class Relogio:
    """time do remoto com relógio próprio: 1 h de presença passa em segundos."""
    def __init__(self):
        self.t = 2_000_000_000.0
        self.fim = False

    def time(self):
        return self.t

    def sleep(self, s):
        if self.fim:
            DORME(3600)   # acabou o teste: a linha da presença fica parada
        self.t += s
        DORME(0.002)


class Cfg:
    def get(self):
        return {"cameras": [{"id": "c1", "nome": "Garagem", "ativa": True}], "painel": {"porta": 8080}}


class Worker:
    frame_t = 1e18   # câmera online


class Mgr:
    w = Worker()

    def worker(self, cid):
        return self.w


rel = Relogio()
remoto.time = rel


def ate(seg):
    alvo = rel.t + seg
    while rel.t < alvo:
        DORME(0.005)


remoto.STATE["espera_t"] = 0   # acesso de fora desligado
inicio = rel.t
remoto.iniciar_presenca(Cfg(), Mgr())
ate(600)
n = conta("pc_online")
confere("presença sem o acesso de fora: 1x por minuto (10 min = ~10)", 9 <= n <= 11, n)

remoto.STATE["espera_t"] = 1e18   # acesso de fora esperando pedidos (a espera já diz "ligado")
n0 = conta("pc_online")
ate(1800)
n = conta("pc_online") - n0
confere("com a espera longa: só a cada 15 min (30 min = ~2)", 1 <= n <= 3, n)

n0 = conta("pc_online")
Mgr.w.frame_t = 0   # câmera caiu
ate(90)
n = conta("pc_online") - n0
confere("câmera mudou: avisa logo (no máximo 1 min depois)", n == 1, n)
Mgr.w.frame_t = 1e18

MODO["v"] = "402"
ate(900)   # espera a próxima tentativa (a cada 15 min com o acesso de fora)
n0 = conta("pc_online")
ate(1200)
n = conta("pc_online") - n0
confere("cota acabou (402): presença tenta só de 5 em 5 min (20 min = ~4)", 3 <= n <= 5, n)
confere("402 anotado no diário", any("402" in m for m in DIARIO), DIARIO[-3:])
MODO["v"] = "longa"
rel.fim = True
remoto.time = time
DORME(0.3)

# ------------------------------------------------------------ laço do acesso de fora
remoto._tem_aiortc = lambda: True
remoto.ESPERA_PC = 2
remoto.LACO_TRAVADO_S = 4
remoto.VIGIA_S = 1
t0 = time.time()
remoto.start(Cfg())
DORME(10.5)
novas = sum(1 for t, f, a, s, e in CHAMADAS if t >= t0 and a == "buscar" and s == "_novas")
confere("PC parado: espera longa (10 s com espera de 2 s = ~5 perguntas)", 3 <= novas <= 7, novas)
confere("sem pc_online a cada volta (a espera já marca ligado)", conta("pc_online", desde=t0 + 1) == 0,
        conta("pc_online", desde=t0 + 1))
confere("pede o ICE só na partida", conta(fn="ftcam-ice", desde=t0) <= 2, conta(fn="ftcam-ice", desde=t0))
confere("mandou esperar na pergunta", any(e == 2 for t, f, a, s, e in CHAMADAS if t >= t0 and a == "buscar"))
confere("pronto e marcou a espera longa", remoto.STATE["pronto"] and time.time() - remoto.STATE.get("espera_t", 0) < 10)

# laço travado (algo síncrono parou o asyncio): o vigia sobe outro
loop_velho = remoto._LOOP
loop_velho.call_soon_threadsafe(DORME, 600)
DORME(0.5)
t1 = time.time()
DORME(12)
voltou = sum(1 for t, f, a, s, e in CHAMADAS if t >= t1 + 5 and a == "buscar" and s == "_novas")
confere("laço travado: o vigia sobe outro e volta a esperar aparelhos", remoto._LOOP is not loop_velho and voltou >= 1,
        (remoto._LOOP is not loop_velho, voltou))
confere("travamento anotado no diário", any("subindo outro" in m for m in DIARIO), DIARIO[-3:])
confere("continua pronto", remoto.STATE["pronto"])

# função antiga (sem espera longa): pergunta no ritmo de antes, não em rajada
MODO["v"] = "antiga"
DORME(2.5)
t2 = time.time()
DORME(6)
n = sum(1 for t, f, a, s, e in CHAMADAS if t >= t2 and a == "buscar")
confere("função antiga: ~1 pergunta a cada 1,5 s (6 s = ~4)", 2 <= n <= 6, n)

# cota acabou: espera bem
MODO["v"] = "402"
DORME(2)
t3 = time.time()
DORME(6)
n = sum(1 for t, f, a, s, e in CHAMADAS if t >= t3)
confere("cota acabou (402): para de perguntar (espera 1 min ou mais)", n <= 1, n)
confere("vigia não confunde a pausa com travamento (só 1 reinício: o do teste)",
        sum("subindo outro" in m for m in DIARIO) == 1, [m for m in DIARIO if "subindo" in m])

remoto.stop()
print("\n" + ("TUDO OK" if not falhas else f"{len(falhas)} FALHA(S): {falhas}"), flush=True)
os._exit(1 if falhas else 0)
