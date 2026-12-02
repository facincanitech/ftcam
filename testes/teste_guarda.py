"""Teste do cão de guarda (pc/guarda.py).
1) servidor respondendo: o guarda NÃO pode derrubar o processo;
2) Python congelado com o GIL preso (igual ao travamento de dez/2026): o guarda tem
   que anotar a pilha e encerrar sozinho.
Roda no GitHub antes de publicar: python testes/teste_guarda.py pc"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PC = os.path.abspath(sys.argv[1])

FILHO = r'''
import ctypes, http.server, sys, threading, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import guarda
arq, caso = Path(sys.argv[2]), sys.argv[3]

if caso == "vivo":
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path == "/api/ping" else 404)
            self.end_headers()
        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    guarda.ligar(srv.server_address[1], arq=arq, prazo_inicio=3, prazo=3, intervalo=1)
    time.sleep(8)
    print("vivo", flush=True)
else:
    guarda.ligar(1, arq=arq, prazo_inicio=3, prazo=3, intervalo=1)
    def congela_com_gil():
        # sleep do sistema chamado SEGURANDO o GIL: nenhuma thread Python anda mais
        if sys.platform == "win32":
            ctypes.PyDLL("kernel32").Sleep(60000)
        else:
            ctypes.PyDLL(None).sleep(60)
    congela_com_gil()
    print("nao devia chegar aqui", flush=True)
'''

falhas = []


def confere(nome, cond, extra=""):
    print(("ok   " if cond else "FALHOU ") + nome + (f"  [{extra}]" if extra and not cond else ""), flush=True)
    if not cond:
        falhas.append(nome)


tmp = Path(tempfile.mkdtemp(prefix="ftcam_guarda_"))
script = tmp / "filho.py"
script.write_text(FILHO, encoding="utf-8")


def roda(caso, arq):
    t = time.time()
    p = subprocess.run([sys.executable, str(script), PC, str(arq), caso],
                       capture_output=True, text=True, timeout=40, cwd=PC)
    return p, time.time() - t


arq = tmp / "vivo.txt"
p, _ = roda("vivo", arq)
confere("servidor respondendo: guarda não derruba", p.returncode == 0 and "vivo" in p.stdout,
        f"rc={p.returncode} {p.stderr[-300:]}")
confere("servidor respondendo: nada anotado", not arq.exists() or arq.stat().st_size == 0)

arq = tmp / "travou.txt"
p, dt = roda("travado", arq)
pilha = arq.read_text(encoding="utf-8", errors="replace") if arq.exists() else ""
confere("congelado com GIL preso: processo encerrado", p.returncode == 1 and "nao devia" not in p.stdout,
        f"rc={p.returncode}")
confere("congelado: encerrou no prazo (não ficou preso)", dt < 20, f"{dt:.1f}s")
confere("congelado: pilha anotada mostra onde travou", "congela_com_gil" in pilha, pilha[-300:])

print("\n" + ("TUDO OK" if not falhas else f"{len(falhas)} FALHA(S): {falhas}"), flush=True)
sys.exit(1 if falhas else 0)
