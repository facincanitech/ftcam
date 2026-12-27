"""FTCam Remoto — manda o ao vivo da câmera pro app de qualquer lugar, por WebRTC.

Ideia (tipo Tapo, só que grátis): o vídeo vai DIRETO do note pro celular (P2P).
O Supabase só faz o "aperto de mão" (sinalização) e guarda o pareamento.
A Cloudflare (STUN/TURN) só ajuda a furar o NAT; se não configurar TURN, usa STUN.

É uma peça OPCIONAL: só liga quando o usuário escolhe "Acesso de fora".
O aiortc é pesado, então é instalado SÓ quando liga (não entra no requirements,
pra não mexer em quem não usa nem atrapalhar a atualização do DVR).
"""
import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

from core import DATA_DIR, LOG, VERSAO

SUPABASE_URL = "https://xiomzdbvlubzygqevupc.supabase.co"
PUBLICA = "sb_publishable_wfTKS6Y6yTbyeRlLfaFKUg_HSJpURrG"  # chave pública (pode ficar no código)
FUNCS = SUPABASE_URL + "/functions/v1/"
ESTADO_PATH = DATA_DIR / "remoto.json"
MAX_SESSOES = 2            # quantos aparelhos assistindo ao mesmo tempo (protege o PC velho)
MAX_DADOS = 3              # sites abertos na lista/gravações ao mesmo tempo (só texto e arquivos)

# Cota do Supabase (grátis: 500 mil chamadas por mês). Até a 1.2.3 o PC perguntava a cada 1,5 s
# (~85 mil por dia) e estourou. Agora é "espera longa": o Supabase segura a pergunta até chegar
# algo, então o PC parado gasta ~1 chamada por minuto e o pedido chega na mesma hora.
ESPERA_PC = 50             # s: espera longa por pedidos novos
ESPERA_SESSAO = 25         # s: espera longa de uma sessão ainda conectando (ICE atrasado, tchau)
PRAZO_CONECTAR = 45        # s: aparelho que não conectou nesse tempo desistiu (antes ficava pra sempre)
ICE_RENOVA = 2 * 3600      # s: a credencial do TURN vale 6 h
PRESENCA_S = 60            # s: aviso de "ligado" com o acesso de fora desligado
PRESENCA_MAX_S = 900       # s: com o acesso de fora esperando pedidos (a espera já avisa)
LACO_TRAVADO_S = 180       # s: laço do acesso de fora sem girar = travou: o vigia sobe outro
VIGIA_S = 30               # s: de quanto em quanto o vigia confere o laço

STATE = {"ligado": False, "instalando": False, "pronto": False, "erro": "", "assistindo": 0, "conta": None}
_THREAD = None
_LOOP = None
_PARAR = None
_GER = 0                   # muda a cada "ligar": vigia velho sabe que deve parar
_MGR = None                # as câmeras (o HD e as gravações da versão web saem delas)
# linhas só pras conversas com o Supabase (espera longa ocupa uma linha por até 1 min):
# separadas das do vídeo/arquivos, pra um não travar o outro
_EXEC = ThreadPoolExecutor(max_workers=12, thread_name_prefix="ftcam-sinal")
_AVISOS = {}


def _avisa(chave, msg, cada=600):
    """Escreve no diário no máximo 1x a cada `cada` s por assunto (falha repetida não enche o log)."""
    t = time.time()
    if t - _AVISOS.get(chave, 0) >= cada:
        _AVISOS[chave] = t
        LOG.info("acesso de fora: " + msg)


def _codigo(e):
    """Código HTTP do erro (402 = cota do Supabase acabou), ou None se nem chegou lá."""
    return getattr(e, "code", None)


# ---------- pareamento (id + segredo que vão no QR) ----------
def _lan_ip():
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return ""


def identidade():
    try:
        d = json.loads(ESTADO_PATH.read_text(encoding="utf-8"))
        if d.get("id") and d.get("segredo"):
            return d
    except Exception:
        pass
    d = {"id": str(uuid.uuid4()), "segredo": secrets.token_hex(8)}
    ESTADO_PATH.write_text(json.dumps(d), encoding="utf-8")
    return d


def qr_texto():
    d = identidade()
    return f"ftcam:{d['id']}:{d['segredo']}"


CONTA_PATH = DATA_DIR / "conta.json"


def conta():
    try:
        return json.loads(CONTA_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def qr_site_png():
    try:
        import base64
        import io
        import qrcode
        img = qrcode.make("https://facincanitech.github.io/ftcam")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return ""


def sair_conta():
    try:
        CONTA_PATH.unlink(missing_ok=True)
    except Exception:
        pass
    STATE["conta"] = None


# ---------- segurança: quem pode ver (dono ou convidado) ----------
PASSE_FOLGA = 120  # tolera relógio do PC um pouco adiantado


def ligado_a_conta():
    """O PC entrou com o email (Google) e virou dono no Supabase. Sem isso o app não acha nada."""
    return bool(conta().get("token"))


def email_dono():
    """Email da conta com que ESTE PC entrou (lido do login que o próprio PC guardou).
    Separa o dono (mexe em tudo pelo app) do convidado (família: usa as câmeras, não mexe nos ajustes)."""
    t = conta().get("token") or ""
    try:
        p = t.split(".")[1]
        return (json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4))).get("email") or "").strip().lower()
    except Exception:
        return ""


def eh_dono(email):
    d = email_dono()
    return bool(d) and (email or "").strip().lower() == d


def verificar_passe(passe):
    """Confere o passe que o app pegou no Supabase (5 min, só pra ESTE PC).
    Vem assinado com o segredo do aparelho, então o PC confere sozinho, sem internet.
    Retorna (ok, email)."""
    try:
        quem, exp, sig = str(passe).rsplit("|", 2)
        if int(exp) + PASSE_FOLGA < time.time():
            return False, None
        ident = identidade()
        certo = hmac.new(ident["segredo"].encode(), f"{ident['id']}|{quem}|{exp}".encode(),
                         hashlib.sha256).hexdigest()[:32]
        return hmac.compare_digest(sig, certo), quem
    except Exception:
        return False, None


def _cameras_publicas(cfg, mgr):
    """Só o que a tela inicial do app precisa: nunca imagem nem senha."""
    out = []
    for c in cfg.get().get("cameras", []):
        if not c.get("ativa", True):
            continue
        w = mgr.worker(c["id"]) if mgr else None
        out.append({"id": c["id"], "nome": c.get("nome") or "Câmera", "modelo": c.get("modelo") or "",
                    "online": bool(w and time.time() - w.frame_t < 15)})
    return out


def iniciar_presenca(cfg, mgr):
    """Enquanto o PC estiver ligado a uma conta, avisa o Supabase que está ligado + endereço na rede
    de casa + lista de câmeras. É isso que faz as câmeras aparecerem no app (em casa ou fora).
    Cada aviso é uma chamada na cota do Supabase: manda quando algo muda e, parado, 1x por minuto.
    Com o acesso de fora esperando pedidos, a própria espera já diz "ligado": aí só manda mudança."""
    global _MGR
    _MGR = mgr
    def laco():
        ident = identidade()
        enviado, enviado_t, volta_em = None, 0.0, 0.0
        while True:
            agora = time.time()
            if ligado_a_conta() and agora >= volta_em:
                corpo = {"acao": "pc_online", "id": ident["id"], "segredo": ident["segredo"],
                         "versao": VERSAO, "lan": f"{_lan_ip()}:{cfg.get()['painel']['porta']}",
                         "cameras": _cameras_publicas(cfg, mgr)}
                espera_viva = agora - STATE.get("espera_t", 0) < 120
                prazo = PRESENCA_MAX_S if espera_viva else PRESENCA_S
                if agora - enviado_t >= prazo or (corpo != enviado and agora - enviado_t >= PRESENCA_S):
                    try:
                        _post("ftcam-sinal", corpo)
                        enviado, enviado_t = corpo, agora
                    except Exception as e:
                        if _codigo(e) in (402, 429):
                            volta_em = agora + 300
                            _avisa("cota", f"Supabase recusou o aviso de ligado ({_codigo(e)}: cota do mês acabou?)")
            time.sleep(20)
    threading.Thread(target=laco, daemon=True).start()


def pode_ver(token):
    """Pergunta ao Supabase se este token (dono ou convidado) pode ver ESTA câmera.
    Retorna (ok: bool, email: str|None)."""
    if not token:
        return False, None
    g = _PODE_VER.get(token)
    if g and time.time() - g[2] < 300:   # mesma resposta por 5 min: cada pergunta gasta cota
        return g[0], g[1]
    try:
        r = _post("ftcam-sinal", {"acao": "pode_ver", "id": identidade()["id"], "token": token})
        res = (bool(r.get("ok")), r.get("email"), time.time())
        if len(_PODE_VER) > 50:
            _PODE_VER.clear()
        _PODE_VER[token] = res
        return res[0], res[1]
    except Exception:
        return False, None


_PODE_VER = {}


def _expira(jwt):
    try:
        p = jwt.split(".")[1]
        return int(json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4))).get("exp", 0))
    except Exception:
        return 0


def token_conta():
    """Token da conta do PC, renovado se estiver vencendo. O do Supabase vale 1 h: sem renovar,
    os convidados davam "só o dono" uma hora depois do login."""
    c = conta()
    t, r = c.get("token", ""), c.get("refresh", "")
    if not t or not r or _expira(t) - time.time() > 120:
        return t
    try:
        req = urllib.request.Request(
            SUPABASE_URL + "/auth/v1/token?grant_type=refresh_token",
            data=json.dumps({"refresh_token": r}).encode(),
            headers={"Content-Type": "application/json", "apikey": PUBLICA}, method="POST")
        with urllib.request.urlopen(req, timeout=15) as resp:
            j = json.loads(resp.read().decode())
        if j.get("access_token"):
            c.update(token=j["access_token"], refresh=j.get("refresh_token") or r)
            CONTA_PATH.write_text(json.dumps(c), encoding="utf-8")
            return c["token"]
    except Exception:
        pass
    return t


def convidados_listar():
    t = token_conta()
    if not t:
        return []
    try:
        r = _post("ftcam-sinal", {"acao": "convidados", "id": identidade()["id"], "token": t})
        return r.get("convidados", [])
    except Exception:
        return []


def convidar(email):
    t = token_conta()
    if not t:
        return {"ok": False, "erro": "entre com a conta primeiro"}
    try:
        return _post("ftcam-sinal", {"acao": "convidar", "id": identidade()["id"], "token": t, "email": email})
    except Exception as e:
        return {"ok": False, "erro": e.__class__.__name__}


def remover_convidado(email):
    t = token_conta()
    if not t:
        return {"ok": False, "erro": "sem conta"}
    try:
        return _post("ftcam-sinal", {"acao": "remover_convidado", "id": identidade()["id"], "token": t, "email": email})
    except Exception as e:
        return {"ok": False, "erro": e.__class__.__name__}


def url_login(porta):
    """Link do Google (via Supabase) que volta pro próprio FTCam em http://127.0.0.1:porta/conta."""
    import urllib.parse
    redir = f"http://127.0.0.1:{porta}/conta"
    return SUPABASE_URL + "/auth/v1/authorize?provider=google&redirect_to=" + urllib.parse.quote(redir, safe="")


def vincular_conta(token, refresh=""):
    """Recebe o login (token + refresh) e amarra ESTE FTCam à conta (dono)."""
    ident = identidade()
    try:
        _post("ftcam-sinal", {"acao": "pc_online", "id": ident["id"], "segredo": ident["segredo"], "versao": VERSAO})
        r = _post("ftcam-sinal", {"acao": "reivindicar", "id": ident["id"], "segredo": ident["segredo"], "token": token})
    except Exception as e:
        return {"ok": False, "erro": f"{e.__class__.__name__}"}
    if r.get("ok"):
        try:
            CONTA_PATH.write_text(json.dumps({"token": token, "refresh": refresh, "nome": r.get("nome")}),
                                  encoding="utf-8")
        except Exception:
            pass
        STATE["conta"] = r.get("nome") or "conta"
    return r


def qr_png():
    try:
        import base64
        import io
        import qrcode
        img = qrcode.make(qr_texto())
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return ""


# ---------- instala aiortc sob demanda ----------
def _tem_aiortc():
    try:
        import aiortc  # noqa: F401
        import av  # noqa: F401
        return True
    except Exception:
        return False


def _instalar_deps():
    STATE["instalando"] = True
    STATE["erro"] = ""
    try:
        LOG.info("acesso de fora: instalando componentes (aiortc)… pode levar 1-2 min na 1ª vez")
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "aiortc", "av", "qrcode"],
            check=True, capture_output=True, timeout=600,
        )
        ok = _tem_aiortc()
        if not ok:
            STATE["erro"] = "não consegui instalar o aiortc"
        return ok
    except Exception as e:
        STATE["erro"] = f"instalação falhou ({e.__class__.__name__})"
        LOG.info(f"acesso de fora: {STATE['erro']}")
        return False
    finally:
        STATE["instalando"] = False


# ---------- chamadas às Edge Functions ----------
def _post(func, corpo, timeout=20):
    req = urllib.request.Request(
        FUNCS + func,
        data=json.dumps(corpo).encode(),
        headers={"Content-Type": "application/json", "apikey": PUBLICA,
                 "Authorization": "Bearer " + PUBLICA},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


async def _apost(corpo, timeout=20):
    """_post na ftcam-sinal sem travar o laço do WebRTC (roda nas linhas próprias do sinal)."""
    return await asyncio.get_running_loop().run_in_executor(_EXEC, lambda: _post("ftcam-sinal", corpo, timeout))


async def _dorme(parar, seg):
    """Pausa que acaba logo se mandarem parar."""
    fim = time.time() + seg
    while not parar.is_set() and time.time() < fim:
        await asyncio.sleep(min(0.5, fim - time.time()))


def ice_servers(ident, registrar=False):
    try:
        if registrar:   # só na partida: a presença já mantém o aparelho cadastrado
            _post("ftcam-ice", {"acao": "registrar", "id": ident["id"], "versao": VERSAO})
        r = _post("ftcam-ice", {"acao": "ice", "id": ident["id"]})
        return r.get("iceServers") or [{"urls": ["stun:stun.cloudflare.com:3478"]}]
    except Exception:
        return [{"urls": ["stun:stun.cloudflare.com:3478", "stun:stun.l.google.com:19302"]}]


# ---------- uma conexão (um aparelho assistindo) ----------
async def _atende(ident, cfg, sessao, oferta, ice, parar):
    from aiortc import RTCConfiguration, RTCIceServer, RTCPeerConnection, RTCSessionDescription
    from aiortc.contrib.media import MediaPlayer, MediaRelay
    import engine

    import remoto_midia

    # modo "dados" = versão web na lista/gravações (só leitura, sem vídeo); sem modo = app (ao vivo)
    dados = oferta.get("modo") == "dados"
    conta = "dados" if dados else "assistindo"
    cam_id = oferta.get("cam")
    cams = cfg.get().get("cameras", [])
    cam = next((c for c in cams if c["id"] == cam_id), (cams[0] if cams else None))
    if not cam and not dados:
        return

    conf = RTCConfiguration([
        RTCIceServer(urls=s["urls"], username=s.get("username"), credential=s.get("credential"))
        for s in ice
    ])
    pc = RTCPeerConnection(conf)
    trilhas = []
    fechado = []
    STATE[conta] = STATE.get(conta, 0) + 1

    marca = {"tipo": "aparelho"}   # "t" = quando conectou (pro diário e pra espera longa)

    async def fecha():
        if fechado:
            return
        fechado.append(1)
        try:
            # o aiortc às vezes não termina de fechar (visto em teste com o PC ocupado): com prazo,
            # senão a vaga nunca era liberada e o PC passava a responder "cheio" pra sempre
            await asyncio.wait_for(pc.close(), 15)
        except Exception as e:
            _avisa("fechar", f"conexão demorou a fechar ({e.__class__.__name__}); vaga liberada assim mesmo", 60)
        finally:
            for t in trilhas:
                try:
                    t.stop()
                except Exception:
                    pass
            STATE[conta] = max(0, STATE.get(conta, 1) - 1)
            if "t" in marca:
                LOG.info(f"acesso de fora: {marca['tipo']} encerrado ({int(time.time() - marca['t'])} s)")

    # obs: o aiortc não faz "trickle" — os candidatos do PC já vão dentro da resposta (SDP).
    # Só precisamos aplicar os candidatos que o app manda (navegador faz trickle).

    @pc.on("connectionstatechange")
    async def on_st():
        if pc.connectionState == "connected" and "t" not in marca:
            marca["t"] = time.time()
            LOG.info(f"acesso de fora: {marca['tipo']} conectado")
        if pc.connectionState in ("failed", "closed", "disconnected"):
            await fecha()

    async def conversa():
        """O meio de uma sessão: monta o que vai mandar, responde a oferta e espera acabar."""
        # HD (versão web): o vídeo original que o gravador já gera, sem recodificar. Só se a câmera
        # está em Alta no PC e o navegador aceita H.264; senão cai no leve de sempre.
        w = _MGR.worker(cam["id"]) if (_MGR and cam and not dados) else None
        hd = (oferta.get("qualidade") == "alta" and remoto_midia.hd_disponivel(w)
              and "h264" in str(oferta.get("sdp", {}).get("sdp", "")).lower())
        marca["tipo"] = "site (lista/gravações)" if dados else ("ao vivo HD" if hd else "ao vivo")
        if dados:
            @pc.on("datachannel")
            def _canal(ch):
                remoto_midia.atender_canal(ch, _MGR)
        elif hd:
            video, som = remoto_midia.trilhas_hd(w)
            trilhas.extend(t for t in (video, som) if t)
            for t in trilhas:
                pc.addTrack(t)
        else:
            # abre o stream2 da câmera e manda vídeo+som. Abrir o RTSP fica parado enquanto a câmera não
            # responde: roda fora do laço (senão trava o acesso de fora inteiro) e com prazo de 10 s.
            url = engine.rtsp_url(cam, cam.get("stream_leve", "stream2"))
            try:
                player = await asyncio.get_running_loop().run_in_executor(None, lambda: MediaPlayer(
                    url, format="rtsp", options={"rtsp_transport": "tcp", "timeout": "10000000"}))
            except Exception as e:
                LOG.info(f"acesso de fora: não abri a câmera ({e.__class__.__name__})")
                return
            trilhas.append(_PararPlayer(player))
            relay = MediaRelay()
            if player.video:
                pc.addTrack(relay.subscribe(player.video))
            if player.audio:
                pc.addTrack(relay.subscribe(player.audio))

        await pc.setRemoteDescription(RTCSessionDescription(sdp=oferta["sdp"]["sdp"], type=oferta["sdp"]["type"]))
        if hd:
            remoto_midia.preferir_h264(pc)
        answer = await pc.createAnswer()
        await pc.setLocalDescription(answer)
        await _apost({"acao": "enviar", "id": ident["id"], "segredo": ident["segredo"],
                      "sessao": sessao, "lado": "pc", "tipo": "resposta",
                      "payload": {"type": pc.localDescription.type, "sdp": pc.localDescription.sdp}})

        # aplica os ICE atrasados do app e espera o "tchau", com espera longa (o Supabase só responde
        # quando chega algo ou dá o tempo). Quem não conectou em PRAZO_CONECTAR desistiu: fecha e
        # libera a vaga (antes essa sessão ficava perguntando pra sempre).
        desde = "1970-01-01T00:00:00Z"
        comecou = time.time()
        while not parar.is_set() and pc.connectionState not in ("failed", "closed"):
            if "t" not in marca and time.time() - comecou > PRAZO_CONECTAR:
                LOG.info(f"acesso de fora: {marca['tipo']} não conectou em {PRAZO_CONECTAR} s; vaga liberada")
                return
            esperar = ESPERA_SESSAO if "t" not in marca else ESPERA_PC
            t0 = time.time()
            try:
                r = await _apost({"acao": "buscar", "id": ident["id"], "segredo": ident["segredo"],
                                  "sessao": sessao, "lado": "pc", "desde": desde, "esperar": esperar},
                                 timeout=esperar + 25)
                sinais = r.get("sinais", [])
                for s in sinais:
                    desde = s["criado_em"]
                    if s["tipo"] == "ice" and s.get("payload"):
                        from aiortc.sdp import candidate_from_sdp
                        p = s["payload"]
                        try:
                            c = candidate_from_sdp(p["candidate"].split(":", 1)[1])
                            c.sdpMid = p.get("sdpMid")
                            c.sdpMLineIndex = p.get("sdpMLineIndex")
                            await pc.addIceCandidate(c)
                        except Exception:
                            pass
                    elif s["tipo"] == "tchau":
                        return
                if not sinais and time.time() - t0 < 1:
                    # Supabase sem espera longa (função antiga): pergunta no ritmo de antes
                    await _dorme(parar, 1.2 if "t" not in marca else 10)
            except Exception:
                await _dorme(parar, 2)

    try:
        await conversa()
    except Exception as e:
        _avisa("sessao", f"sessão falhou ({e.__class__.__name__})", 60)
    finally:
        # sempre libera a vaga, até se a conversa der erro no meio (senão o PC ficava "cheio")
        await fecha()


class _PararPlayer:
    """Embrulha o player do RTSP pra ele ser parado junto com as trilhas quando a sessão fecha."""
    def __init__(self, player):
        self.player = player

    def stop(self):
        if self.player.video:
            self.player.video.stop()
        if self.player.audio:
            self.player.audio.stop()


def _quando(iso):
    """Horário que o Supabase manda (ISO) → datetime; None se não der pra ler."""
    from datetime import datetime, timezone
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


# ---------- laço principal: espera aparelhos ----------
async def _principal(cfg, parar):
    ident = identidade()
    loop = asyncio.get_running_loop()
    STATE["laco_t"] = time.time()
    ice = await loop.run_in_executor(_EXEC, ice_servers, ident, True)
    ultimo_ice = time.time()
    vistos = set()
    desde = "1970-01-01T00:00:00Z"
    erros = 0
    STATE["pronto"] = True
    LOG.info("acesso de fora: ligado e à espera de aparelhos")

    while not parar.is_set():
        STATE["laco_t"] = time.time()
        pausa = 0
        try:
            # renova o ICE de vez em quando (a credencial do TURN vale 6 h)
            if time.time() - ultimo_ice > ICE_RENOVA:
                ice = await loop.run_in_executor(_EXEC, ice_servers, ident)
                ultimo_ice = time.time()
            # espera longa por aparelhos querendo assistir (as ofertas chegam na "sala" _novas).
            # Essa espera também marca o PC como ligado no Supabase (dispensa o pc_online a cada volta).
            t0 = time.time()
            r = await _apost({"acao": "buscar", "id": ident["id"], "segredo": ident["segredo"],
                              "sessao": "_novas", "lado": "pc", "desde": desde, "esperar": ESPERA_PC},
                             timeout=ESPERA_PC + 25)
            gastou = time.time() - t0
            erros = 0
            if parar.is_set():
                break
            STATE["laco_t"] = time.time()
            if gastou > 5:
                STATE["espera_t"] = time.time()   # o Supabase segurou = tem espera longa (e marcou ligado)
            agora = _quando(r.get("agora"))
            sinais = r.get("sinais", [])
            for s in sinais:
                desde = s["criado_em"]
                if s["tipo"] == "oferta" and s.get("payload"):
                    p = s["payload"]
                    ses = p.get("sessao")
                    if not ses or ses in vistos:
                        continue
                    vistos.add(ses)
                    # FTCam acabou de abrir (ex.: atualizou) e achou pedido de minutos atrás: quem pediu
                    # já desistiu; atender só ocuparia vaga. Relógio do Supabase nos dois lados.
                    criado = _quando(s.get("criado_em"))
                    if agora and criado and (agora - criado).total_seconds() > 60:
                        continue
                    dados = p.get("modo") == "dados"
                    if STATE.get("dados" if dados else "assistindo", 0) < (MAX_DADOS if dados else MAX_SESSOES):
                        asyncio.ensure_future(_atende(ident, cfg, ses, p, ice, parar))
                    else:
                        await _apost({"acao": "enviar", "id": ident["id"], "segredo": ident["segredo"],
                                      "sessao": ses, "lado": "pc", "tipo": "tchau", "payload": {"motivo": "cheio"}})
            if not sinais and gastou < 1:
                pausa = 1.5   # Supabase sem espera longa (função antiga): pergunta no ritmo de antes
        except Exception as e:
            erros += 1
            cod = _codigo(e)
            if cod in (402, 429):
                pausa = min(600, 60 * erros)
                _avisa("cota", f"Supabase recusou ({cod}: cota do mês acabou?); tento de novo em {pausa} s")
            else:
                pausa = min(30, 2 * erros)
                _avisa("sinal", f"falha ao esperar pedidos ({cod or e.__class__.__name__})")
        if pausa:
            STATE["laco_t"] = time.time() + pausa   # pausa de propósito não é travamento (pro vigia)
            await _dorme(parar, pausa)


def _rodar(cfg, parar):
    global _LOOP
    _LOOP = asyncio.new_event_loop()
    asyncio.set_event_loop(_LOOP)
    try:
        _LOOP.run_until_complete(_principal(cfg, parar))
    except Exception as e:
        STATE["erro"] = f"parou ({e.__class__.__name__})"
        LOG.info(f"acesso de fora: o laço parou ({e.__class__.__name__}: {e})")
    finally:
        if parar is _PARAR:   # laço velho (trocado pelo vigia) não derruba o novo
            STATE["pronto"] = False


def _vigia(cfg, ger):
    """Se o laço do acesso de fora parar de girar (travou em algo), sobe outro e anota no diário.
    Na 1.2.3 ele morreu quieto e o PC sumiu pra quem estava fora até reabrir o FTCam."""
    global _THREAD, _PARAR
    falhas = 0
    while True:
        time.sleep(VIGIA_S if not falhas else min(600, VIGIA_S * 2 ** (falhas + 1)))
        if not STATE["ligado"] or ger != _GER:
            return
        parado = time.time() - STATE.get("laco_t", time.time())
        morto = _THREAD is not None and not _THREAD.is_alive()
        if parado < LACO_TRAVADO_S and not morto:
            falhas = 0
            continue
        falhas += 1
        LOG.info("acesso de fora: o laço " + ("morreu" if morto else f"parou há {int(parado)} s") + "; subindo outro")
        if _PARAR:
            _PARAR.set()
        _PARAR = threading.Event()
        STATE["laco_t"] = time.time()
        _THREAD = threading.Thread(target=_rodar, args=(cfg, _PARAR), daemon=True)
        _THREAD.start()


def start(cfg):
    """Liga o acesso de fora (instala deps se faltar e sobe o laço WebRTC)."""
    global _THREAD, _PARAR, _GER
    if STATE["ligado"]:
        return STATE
    STATE["ligado"] = True
    if not _tem_aiortc():
        if not _instalar_deps():
            STATE["ligado"] = False
            return STATE
    _PARAR = threading.Event()
    _GER += 1
    STATE["laco_t"] = time.time()
    _THREAD = threading.Thread(target=_rodar, args=(cfg, _PARAR), daemon=True)
    _THREAD.start()
    threading.Thread(target=_vigia, args=(cfg, _GER), daemon=True).start()
    return STATE


def stop():
    global _THREAD
    STATE["ligado"] = False
    STATE["pronto"] = False
    if _PARAR:
        _PARAR.set()
    _THREAD = None
    return STATE
