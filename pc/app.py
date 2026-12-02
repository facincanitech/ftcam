"""FTCam — DVR para câmeras IP (Tapo e qualquer câmera RTSP/ONVIF).

Uso:
  FTCam.exe               abre a janela
  FTCam.exe --minimizado  começa escondido na bandeja (usado no 'iniciar com o Windows')
  python app.py --sem-janela   só o servidor (Linux/note sem tela); acesse pelo navegador
"""
import argparse
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from core import DATA_DIR, FROZEN, LOG, RES_DIR, VERSAO, Config, shutdown

FLAG_PARADO = DATA_DIR / "parado.flag"  # existe = usuario mandou sair; o vigia nao reabre
_NO_WIN = 0x08000000  # CREATE_NO_WINDOW


def _garantir_vigia(ligar=True):
    """Cria (ou remove) a tarefa do Windows que reabre o FTCam se ele cair."""
    if os.name != "nt" or FROZEN:
        return
    try:
        if not ligar:
            subprocess.run(["schtasks", "/delete", "/tn", "FTCamVigia", "/f"],
                           capture_output=True, creationflags=_NO_WIN)
            return
        q = subprocess.run(["schtasks", "/query", "/tn", "FTCamVigia"],
                           capture_output=True, creationflags=_NO_WIN)
        if q.returncode == 0:
            return  # ja existe
        vigia = str(Path(__file__).resolve().parent / "vigia.py")
        subprocess.run(["schtasks", "/create", "/tn", "FTCamVigia",
                        "/tr", f'"{sys.executable}" "{vigia}"',
                        "/sc", "minute", "/mo", "2", "/f"],
                       capture_output=True, creationflags=_NO_WIN)
        LOG.info("vigia ligado: reabre o FTCam sozinho se ele cair")
    except Exception:
        pass


def port_free(port, host):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


_LOCK_FH = None


def _ja_subindo():
    """Trava de arquivo atômica contra duas cópias subindo juntas numa corrida de reinício
    (o teste de porta sozinho tem brecha). Fail-open: qualquer erro na trava → deixa rodar."""
    global _LOCK_FH
    try:
        fh = open(DATA_DIR / "ftcam.lock", "a+")
    except Exception:
        return False
    try:
        try:
            import msvcrt
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        except ImportError:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return True  # outra instância segura a trava
    except Exception:
        return False  # fail-open: na dúvida, deixa rodar
    _LOCK_FH = fh  # segura a trava pela vida do processo
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minimizado", action="store_true")  # nome antigo do --inicio (mantido pra quem já instalou)
    ap.add_argument("--inicio", action="store_true", help="aberto pelo 'iniciar com o Windows'")
    ap.add_argument("--sem-janela", action="store_true")
    ap.add_argument("--esperar", action="store_true", help="reinício da atualização: espera o FTCam antigo fechar")
    ap.add_argument("--bandeja", action="store_true", help="abre escondido na bandeja")
    ap.add_argument("--atualizado", action="store_true", help="reinício após atualizar: volta aberto e maximizado")
    args = ap.parse_args()

    cfg = Config()
    c = cfg.get()
    port = int(c["painel"]["porta"])
    host = "0.0.0.0" if c["painel"].get("acesso_rede", True) else "127.0.0.1"
    url = f"http://127.0.0.1:{port}/"

    if args.esperar:  # veio da atualização automática: espera o antigo liberar a porta
        for _ in range(40):
            if port_free(port, host):
                break
            time.sleep(1)
        time.sleep(2.5)  # folga pro WebView2 do antigo soltar a pasta dados/webview (senão a janela nova não abre)

    # Launches automáticos (vigia a cada 2 min, autostart, reinício da atualização) NUNCA
    # devem abrir uma janela quando o FTCam já está de pé — era isso que empilhava janelas
    # WebView2 até estourar a memória (OutOfMemory). Só um duplo-clique do usuário abre janela.
    automatico = (args.atualizado or args.esperar or args.inicio
                  or args.minimizado or args.bandeja or args.sem_janela)

    if not port_free(port, host):
        # já tem um FTCam servindo a porta
        LOG.info("FTCam já está rodando; " + ("saindo" if automatico else "abrindo a interface"))
        if not automatico:
            _open_window_only(url)
        return

    if _ja_subindo():
        # Alguém segura a trava de partida. Numa corrida real de reinício essa cópia começa
        # a servir a porta em poucos segundos. Se a porta continuar morta, o dono travou com
        # a trava presa: assumimos o lugar — em vez de relançar janela a cada 2 min (o vigia).
        for _ in range(8):
            time.sleep(1)
            if not port_free(port, host):
                LOG.info("outra instância assumiu o FTCam; saindo sem abrir janela")
                return
        LOG.info("trava presa (instância anterior travada); assumindo o FTCam")
        # segue adiante e sobe o backend normalmente

    try:
        FLAG_PARADO.unlink(missing_ok=True)  # vamos rodar: cancela o "parado pelo usuario"
    except Exception:
        pass

    # se este processo congelar, anota onde travou e fecha pro vigia reabrir (ver guarda.py)
    import guarda
    guarda.ligar(port)

    import engine
    import web

    mgr = engine.Manager(cfg)
    mgr.sync()
    app = web.create_app(cfg, mgr)
    threading.Thread(
        target=lambda: app.run(host=host, port=port, threaded=True, use_reloader=False),
        daemon=True,
    ).start()
    LOG.info(f"FTCam {VERSAO} rodando em http://{host}:{port}")
    _garantir_vigia(c.get("vigiar", True))
    vis = {"oculta": args.bandeja}
    import updater
    restart_args = lambda: ["--bandeja"] if vis["oculta"] else []
    web.UPD["restart_args"] = restart_args
    updater.start_auto(cfg, mgr, restart_args)
    import remoto
    remoto.iniciar_presenca(cfg, mgr)  # PC logado na conta: as câmeras aparecem no app
    if c.get("remoto_ligado"):  # acesso de fora (opcional)
        # espera a janela e as câmeras subirem: o aiortc carrega as DLLs do FFmpeg e não
        # convém disputar com o .NET/WebView2 e o OpenCL bem na partida
        def _remoto():
            time.sleep(30)
            remoto.start(cfg)
        threading.Thread(target=_remoto, daemon=True).start()

    if args.sem_janela:
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
        mgr.stop_all()
        return

    try:
        import webview
    except Exception:
        LOG.info("pywebview indisponível; abrindo no navegador")
        import webbrowser
        webbrowser.open(url)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
        mgr.stop_all()
        return

    state = {"sair": False}
    # ligou o PC: abre do jeito escolhido nos ajustes (padrão: câmeras em tela cheia)
    modo = c.get("abrir_ao_ligar", "tela_cheia") if (args.inicio or args.minimizado) else "janela"
    if args.bandeja:
        modo = "bandeja"
    if args.atualizado:   # acabou de atualizar: volta visível, pra pessoa ver que voltou
        modo = "janela"
    cheia = modo == "tela_cheia"
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("FacincaniTech.FTCam")
        except Exception:
            pass
        # libera o áudio tocar sozinho (senão o som automático só começa depois de um clique)
        os.environ.setdefault("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "--autoplay-policy=no-user-gesture-required")
    opcoes = dict(width=1400, height=860, min_size=(960, 600), background_color="#0b1118",
                  hidden=modo == "bandeja", fullscreen=cheia)
    titulo_url = ("FTCam", url + ("?cheia=1" if cheia else ""))
    try:
        # depois de atualizar, já nasce maximizada. Antes uma thread chamava show()/maximize()
        # 1,5 s depois, com a janela ainda nascendo: uma corrida a menos na partida.
        window = webview.create_window(*titulo_url, maximized=bool(args.atualizado), **opcoes)
    except TypeError:  # pywebview antigo, sem 'maximized'
        window = webview.create_window(*titulo_url, **opcoes)
    web.WIN.update(w=window, cheia=cheia)

    def on_closing():
        if state["sair"] or tray is None:
            return True
        window.hide()  # fechar = minimizar pra bandeja; gravação continua
        vis["oculta"] = True
        try:
            window.evaluate_js("window.__ftHidden=true")  # tela para de pedir imagem (economiza CPU)
        except Exception:
            pass
        return False

    window.events.closing += on_closing

    def on_shown():   # troca o icone da janela/taskbar (senao fica o do Python)
        ico = RES_DIR / "icon.ico"
        try:
            from System.Drawing import Icon  # backend EdgeChromium do pywebview (pythonnet)
            window.native.Icon = Icon(str(ico))
        except Exception:
            pass

    window.events.shown += on_shown

    tray = _make_tray(window, state, mgr, vis)

    def _abrir_janela():
        webview.start(private_mode=False, storage_path=str(DATA_DIR / "webview"))

    try:
        _abrir_janela()
    except Exception as e:
        LOG.info(f"a janela não abriu ({e.__class__.__name__}); tentando de novo em 3s")
        time.sleep(3)
        try:
            _abrir_janela()
        except Exception as e2:
            LOG.info(f"a janela falhou 2x ({e2.__class__.__name__}); abro no navegador pra não ficar sem nada")
            import webbrowser
            webbrowser.open(url)
            try:
                while True:
                    time.sleep(3600)
            except KeyboardInterrupt:
                pass
    state["sair"] = True
    if tray:
        tray.stop()
    shutdown(mgr)


def _make_tray(window, state, mgr, vis):
    try:
        import pystray
        from PIL import Image
    except Exception:
        return None
    icon_path = RES_DIR / "icon.png"
    img = Image.open(icon_path) if icon_path.exists() else Image.new("RGB", (64, 64), "#3fa9f5")

    def show(icon=None, item=None):
        vis["oculta"] = False
        window.show()
        window.restore()
        try:
            window.evaluate_js("window.__ftHidden=false")
        except Exception:
            pass

    def quit_(icon, item):
        state["sair"] = True
        try:
            FLAG_PARADO.write_text("1")  # foi o usuario; o vigia respeita e nao reabre
        except Exception:
            pass
        icon.stop()
        # sai de vez mesmo se a janela não fechar direito (e leva os ffmpeg junto)
        threading.Thread(target=shutdown, args=(mgr,), daemon=True).start()
        try:
            window.destroy()
        except Exception:
            pass

    tray = pystray.Icon(
        "FTCam", img, "FTCam — gravando",
        menu=pystray.Menu(
            pystray.MenuItem("Abrir FTCam", show, default=True),
            pystray.MenuItem("Sair (para de gravar)", quit_),
        ),
    )
    threading.Thread(target=tray.run, daemon=True).start()
    return tray


def _open_window_only(url):
    try:
        import webview
        webview.create_window("FTCam", url, width=1400, height=860, background_color="#0b1118")
        webview.start()
    except Exception:
        import webbrowser
        webbrowser.open(url)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        LOG.exception("erro fatal")
        raise
    sys.exit(0)
