package br.com.facincanitech.ftcamtv;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.UiModeManager;
import android.Manifest;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.content.res.Configuration;
import android.media.AudioManager;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;
import android.webkit.HttpAuthHandler;
import android.webkit.PermissionRequest;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;
import android.widget.Toast;

/**
 * Repete a tela do FTCam que roda no notebook (igual abrir no navegador): o notebook continua
 * sendo a estação principal, o app só assiste ao vivo, liga o som e vê as gravações.
 *
 * Na TV box (controle remoto):
 *   setas       escolhem a câmera; ← na primeira câmera abre as gravações
 *   OK          tela cheia com som / liga e desliga o som / assiste a gravação / pausa
 *   Voltar      volta (vídeo → lista → câmeras); na grade, 2x pra sair
 *   Menu / ⚙    ajustes do app (endereço do notebook, abrir ao ligar)
 * No celular/tablet abre o layout normal de toque do FTCam (o FTCam-Celular.apk é sempre assim).
 */
public class MainActivity extends Activity {

    private final Handler ui = new Handler(Looper.getMainLooper());
    private Store store;
    private WebView web;
    private TextView aviso;
    private boolean tv;
    private int falhas = 0;
    private int senhaTentativas = 0;
    private boolean procurando = false;
    private String carregado = "";
    private boolean modoLocal = false;  // celular logado: true = painel local; false = câmeras da conta
    private boolean modoLocalSessao = false;  // escolheu "conexão direta" na tela de login (só nesta sessão, não salva)
    /** a última carga deu erro (não deixa o onPageFinished esconder o aviso) */
    private boolean erroNaCarga = false;
    /** o FTCam pediu senha e a nossa está vazia/errada: para de tentar até o usuário arrumar */
    private boolean precisaSenha = false;

    private final Runnable recarregar = this::carregar;

    /** vigia: se a página não estiver viva, recarrega */
    private final Runnable vigia = new Runnable() {
        @Override public void run() {
            if ("remoto".equals(carregado)) { ui.postDelayed(this, 30000); return; }
            if (web != null && aviso.getVisibility() != View.VISIBLE) {
                web.evaluateJavascript("(typeof S!=='undefined'&&!!S.estado)?'ok':'no'", r -> {
                    if (r == null || !r.contains("ok")) carregar();
                });
            }
            ui.postDelayed(this, 30000);
        }
    };

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        setVolumeControlStream(AudioManager.STREAM_MUSIC);   // botões de volume mexem no som do vídeo
        store = new Store(this);
        tv = ehTv();

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        web = new WebView(this);
        web.setBackgroundColor(Color.BLACK);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);                 // lembra grade/volume como no navegador
        s.setMediaPlaybackRequiresUserGesture(false); // som e vídeo tocam sem precisar tocar na tela
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onPermissionRequest(final PermissionRequest request) {
                runOnUiThread(() -> request.grant(request.getResources()));  // câmera pro QR do pareamento
            }
        });
        web.setWebViewClient(new WebViewClient() {
            @Override public void onPageFinished(WebView v, String url) {
                if (!url.startsWith("about:") && !erroNaCarga && !precisaSenha) {
                    aviso.setVisibility(View.GONE);
                    falhas = 0;
                    senhaTentativas = 0;
                }
            }
            @Override public void onReceivedError(WebView v, WebResourceRequest req, WebResourceError err) {
                if (req.isForMainFrame()) falhou("Não achei o FTCam em " + store.endereco());
            }
            // Android 5.1 (Fire TV antigo) só chama esta versão
            @SuppressWarnings("deprecation")
            @Override public void onReceivedError(WebView v, int code, String desc, String url) {
                if (android.os.Build.VERSION.SDK_INT < 23) falhou("Não achei o FTCam em " + store.endereco());
            }
            @Override public void onReceivedHttpError(WebView v, WebResourceRequest req, WebResourceResponse resp) {
                // servidor ainda sem a tela nova (/casa): volta pro painel sozinho
                if (req.isForMainFrame() && req.getUrl().toString().contains("/casa") && resp.getStatusCode() == 404) {
                    String u = carregado;
                    if (store.logado()) u += (u.contains("?") ? "&" : "?") + "tk=" + Uri.encode(store.tokenConta());
                    v.loadUrl(u);
                }
            }
            @Override public void onReceivedHttpAuthRequest(WebView v, HttpAuthHandler h, String host, String realm) {
                if (!store.senha().isEmpty() && senhaTentativas < 1) {
                    senhaTentativas++;
                    h.proceed("ftcam", store.senha());
                } else {
                    h.cancel();
                    pedirSenha(store.senha().isEmpty()
                            ? "O FTCam do notebook tem senha."
                            : "A senha salva no app está errada.");
                }
            }
        });
        root.addView(web, new FrameLayout.LayoutParams(-1, -1));

        aviso = new TextView(this);
        aviso.setTextColor(Color.WHITE);
        aviso.setTextSize(20);
        aviso.setGravity(Gravity.CENTER);
        aviso.setBackgroundColor(0xEE0B1118);
        aviso.setPadding(60, 60, 60, 60);
        // no celular: tocar no aviso abre os ajustes
        aviso.setOnClickListener(v -> abrirMenu());
        root.addView(aviso, new FrameLayout.LayoutParams(-1, -1));

        if (!tv) {   // celular: botão de ajustes/ver-de-fora sempre à mão
            android.widget.TextView cfg = new android.widget.TextView(this);
            cfg.setText("\u2699");          // engrenagem
            cfg.setTextColor(Color.WHITE);
            cfg.setTextSize(22);
            cfg.setBackgroundColor(0xAA0B1118);
            cfg.setPadding(22, 14, 22, 14);
            cfg.setOnClickListener(v -> abrirMenu());  // menu: ajustes, ver de fora, sair da conta
            FrameLayout.LayoutParams clp = new FrameLayout.LayoutParams(-2, -2);
            clp.gravity = Gravity.BOTTOM | Gravity.END;
            clp.bottomMargin = 40; clp.rightMargin = 28;
            root.addView(cfg, clp);
        }
        setContentView(root);
    }

    /** TV box: modo TV do aparelho ou sem tela de toque. */
    private boolean ehTv() {
        if (BuildConfig.CELULAR) return false;   // APK do celular: sempre layout de toque
        UiModeManager um = (UiModeManager) getSystemService(UI_MODE_SERVICE);
        if (um != null && um.getCurrentModeType() == Configuration.UI_MODE_TYPE_TELEVISION) return true;
        return !getPackageManager().hasSystemFeature(PackageManager.FEATURE_TOUCHSCREEN);
    }

    @Override
    protected void onNewIntent(Intent i) { super.onNewIntent(i); setIntent(i); tratarLogin(i); }

    @Override
    protected void onStart() {
        super.onStart();
        if (tv) hideSystemBars();

        if (tratarLogin(getIntent())) return;   // voltou do login do Google

        if (getIntent() != null && getIntent().getBooleanExtra("remoto", false)) {
            getIntent().removeExtra("remoto");
            abrirRemoto();
            agendaVigia();
            return;
        }

        // escolheu "conexão direta (rede local)" na tela de login: usa o modo local só nesta sessão
        if (getIntent() != null && getIntent().getBooleanExtra("local", false)) {
            getIntent().removeExtra("local");
            modoLocalSessao = true;
        }

        // login é SEMPRE a porta de entrada quando não está logado no Google;
        // quem só usa em casa escolhe "conexão direta" lá na tela de login
        if (!store.logado() && !modoLocalSessao) {
            startActivity(new Intent(this, LoginActivity.class));
            return;
        }

        // tela de boas-vindas: só abre o painel quando o usuário toca em "Abrir painel".
        // o pedido fica SALVO (store), não depende de extra de intent — a tela singleTask
        // perdia esse extra no 1º toque e voltava pra boas-vindas.
        // no celular a tela 1 é o próprio launcher Tapo (/casa), então pula a tela de boas-vindas
        // e já conecta. Na TV continua a tela de boas-vindas.
        if (!store.abrirPedido() && !BuildConfig.CELULAR) {
            startActivity(new Intent(this, WelcomeActivity.class));
            return;
        }

        precisaSenha = false;

        // usuário forçou "painel completo (rede de casa)" pelo menu
        if (modoLocal) {
            if (store.endereco().isEmpty()) { procurarRede(); return; }
            if (!store.url(tv).equals(carregado) || erroNaCarga) carregar();
            agendaVigia();
            return;
        }

        // "Abrir painel" = DETECTOR (igual ao botão do config): acha a câmera na rede e abre
        // o painel local. Só roda quando não há nada carregado ainda.
        if (carregado.isEmpty()) {
            if (naRedeLocal()) {
                if (!store.endereco().isEmpty()) carregar();  // já tem IP salvo → abre direto (rápido)
                else procurarRede();                          // detector (scan da rede) só quando não tem IP
            } else if (store.logado()) {
                abrirRemoto();                                 // fora da rede local (5G/4G) e logado → stream
            } else {
                naoAchei();                                    // sem rede local e sem conta → digitar IP na mão
            }
        }
        agendaVigia();
    }

    private void agendaVigia() {
        ui.removeCallbacks(vigia);
        ui.postDelayed(vigia, 30000);
    }

    /** Modo local sem IP salvo: procura o FTCam na rede sozinho; só pede pra configurar se não achar. */
    private void procurarRede() {
        if (procurando) return;
        procurando = true;
        mostrar("Procurando o FTCam na rede…");
        new Thread(() -> {
            final String achou = Finder.find(this);
            ui.post(() -> {
                procurando = false;
                if (achou != null) {
                    store.setEndereco(achou);
                    Toast.makeText(this, "Achei o FTCam em " + achou, Toast.LENGTH_LONG).show();
                    carregado = "";
                    carregar();
                    agendaVigia();
                } else {
                    naoAchei();
                }
            });
        }).start();
    }

    /** Detector não achou a câmera: oferece digitar o IP na mão (e, logado, ver de fora). */
    private void naoAchei() {
        AlertDialog.Builder b = new AlertDialog.Builder(this)
            .setTitle("Não achei o FTCam na rede")
            .setMessage("Confere se o aparelho está no Wi-Fi da mesma rede do computador — ou coloque o endereço na mão.")
            .setPositiveButton("Digitar IP e porta", (d, w) ->
                startActivity(new Intent(this, SettingsActivity.class)));
        if (store.logado())
            b.setNegativeButton("Ver de fora (stream)", (d, w) -> { carregado = ""; abrirRemoto(); });
        else
            b.setNegativeButton("Cancelar", null);
        b.setCancelable(false);
        b.show();
    }

    /** Voltou do login do Google (deep link ftcam://login#access_token=...). Guarda a sessão. */
    private boolean tratarLogin(Intent intent) {
        Uri d = intent != null ? intent.getData() : null;
        if (d == null || !"ftcam".equals(d.getScheme())) return false;
        String frag = d.getFragment();
        if (frag == null) frag = d.getEncodedQuery();
        if (frag == null) return false;
        String acc = null, ref = null;
        for (String kv : frag.split("&")) {
            int i = kv.indexOf('=');
            if (i < 0) continue;
            String k = kv.substring(0, i), val = Uri.decode(kv.substring(i + 1));
            if (k.equals("access_token")) acc = val;
            else if (k.equals("refresh_token")) ref = val;
        }
        if (intent != null) intent.setData(null);
        if (acc == null || acc.isEmpty()) return false;
        store.setConta(acc, ref);
        Toast.makeText(this, "Conectado à sua conta \u2713", Toast.LENGTH_SHORT).show();
        modoLocal = false;
        carregado = "";
        store.setAbrirPedido(false);   // depois de logar, mostra as boas-vindas (espera o "Abrir painel")
        startActivity(new Intent(this, WelcomeActivity.class));
        return true;
    }

    @Override
    protected void onStop() {
        super.onStop();
        ui.removeCallbacks(vigia);
        ui.removeCallbacks(recarregar);
        // para o vídeo e o som quando sai do app (economiza dados/bateria) — mas NÃO desconecta:
        // o "pedido" fica salvo, então ao voltar/reabrir ele cai direto na câmera (sem boas-vindas/detector)
        carregado = "";
        web.loadUrl("about:blank");
    }

    private void carregar() {
        ui.removeCallbacks(recarregar);
        carregado = store.url(tv);
        if (carregado.isEmpty()) return;
        erroNaCarga = false;
        senhaTentativas = 0;
        mostrar("Conectando no FTCam…\n" + store.endereco());
        // manda o token da conta pro PC conferir quem pode ver (dono ou convidado)
        String urlCarga = carregado;
        // tela 1 (estilo Tapo): o celular abre no launcher /casa; tocar numa câmera abre o painel
        if (!tv) urlCarga = urlCarga.replace("/?ver=1", "/casa");
        if (store.logado()) urlCarga += (urlCarga.contains("?") ? "&" : "?") + "tk=" + Uri.encode(store.tokenConta());
        web.loadUrl(urlCarga);
        web.requestFocus();
    }

    /** Menu do celular: ajustes do app, ver de fora, ou voltar pro FTCam de casa. */
    private void abrirMenu() {
        if (tv) { startActivity(new Intent(this, SettingsActivity.class)); return; }
        boolean emRemoto = "remoto".equals(carregado);
        final java.util.ArrayList<String> ops = new java.util.ArrayList<>();
        if (store.logado()) {
            ops.add(emRemoto ? "Painel completo (rede de casa)" : "Minhas câmeras (de fora)");
            ops.add("Configurar endereço do FTCam");
            ops.add("Sair da conta");
        } else {
            ops.add("Entrar com a conta (Google)");
            ops.add("Configurar endereço do FTCam");
            ops.add(emRemoto ? "Voltar pro FTCam de casa" : "Ver de fora / parear");
        }
        final String[] arr = ops.toArray(new String[0]);
        new AlertDialog.Builder(this).setItems(arr, (d, w) -> {
            String op = arr[w];
            if (op.startsWith("Entrar com a conta")) {
                startActivity(new Intent(this, LoginActivity.class));
            } else if (op.startsWith("Configurar")) {
                startActivity(new Intent(this, SettingsActivity.class));
            } else if (op.startsWith("Painel completo") || op.equals("Voltar pro FTCam de casa")) {
                modoLocal = true; carregado = ""; carregar();
            } else if (op.startsWith("Minhas câmeras") || op.startsWith("Ver de fora")) {
                abrirRemoto();
            } else if (op.startsWith("Sair da conta")) {
                store.sairConta(); store.setPulouLogin(false);
                startActivity(new Intent(this, LoginActivity.class)); finish();
            }
        }).show();
    }

    /** Player de "ver de fora" (WebRTC) — funciona longe de casa, sem abrir porta. */
    private void abrirRemoto() {
        // só precisa da câmera pra ler QR no pareamento (sem conta). Logado não usa QR.
        if (!store.logado() && Build.VERSION.SDK_INT >= 23
                && checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.CAMERA}, 42);
        }
        erroNaCarga = false;
        precisaSenha = false;
        aviso.setVisibility(View.GONE);
        modoLocal = false;
        carregado = "remoto";
        String u = "file:///android_asset/remoto.html";
        if (store.logado()) u += "?token=" + Uri.encode(store.tokenConta());
        // abrirRemoto agora é só stream: a detecção local é feita antes, pelo detector (Finder)
        u += (u.contains("?") ? "&" : "?") + "wifi=0";
        if (tv) u += "&tv=1";   // se cair no painel local, abre o layout de controle remoto
        web.loadUrl(u);
        web.requestFocus();
    }

    /** Está numa rede local (Wi-Fi ou cabo), onde faz sentido tentar o painel local? 5G/4G = não. */
    private boolean naRedeLocal() {
        try {
            android.net.ConnectivityManager cm =
                    (android.net.ConnectivityManager) getSystemService(CONNECTIVITY_SERVICE);
            if (cm == null) return false;
            if (Build.VERSION.SDK_INT >= 23) {
                android.net.Network n = cm.getActiveNetwork();
                android.net.NetworkCapabilities c = n != null ? cm.getNetworkCapabilities(n) : null;
                return c != null && (c.hasTransport(android.net.NetworkCapabilities.TRANSPORT_WIFI)
                        || c.hasTransport(android.net.NetworkCapabilities.TRANSPORT_ETHERNET));
            } else {
                android.net.NetworkInfo ni = cm.getActiveNetworkInfo();
                return ni != null && (ni.getType() == android.net.ConnectivityManager.TYPE_WIFI
                        || ni.getType() == 9 /* TYPE_ETHERNET */);
            }
        } catch (Exception e) { return false; }
    }

    /** Não conectou: tenta de novo pra sempre; depois de algumas falhas, procura o notebook na rede. */
    private void falhou(String msg) {
        if (precisaSenha) return;   // esperando a senha: não fica tentando e piscando
        erroNaCarga = true;
        falhas++;
        mostrar(msg + "\n\nTentando de novo…");
        ui.removeCallbacks(recarregar);
        ui.postDelayed(recarregar, 5000);
        if (falhas >= 3 && !procurando) {
            procurando = true;
            mostrar(msg + "\n\nProcurando o FTCam na rede…");
            new Thread(() -> {
                String achou = Finder.find(this);
                ui.post(() -> {
                    procurando = false;
                    if (achou != null && !achou.equals(store.endereco())) {
                        store.setEndereco(achou);
                        Toast.makeText(this, "Achei o FTCam em " + achou, Toast.LENGTH_LONG).show();
                        carregar();
                    }
                });
            }).start();
        }
    }

    /** Para o laço de tentativas, deixa o aviso fixo e abre os ajustes pra colocar a senha. */
    private void pedirSenha(String motivo) {
        precisaSenha = true;
        erroNaCarga = true;
        ui.removeCallbacks(recarregar);
        final android.widget.EditText in = new android.widget.EditText(this);
        in.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        in.setHint("senha do painel");
        if (!store.senha().isEmpty()) in.setText(store.senha());
        new AlertDialog.Builder(this)
            .setTitle("Senha do painel")
            .setMessage(motivo)
            .setView(in)
            .setCancelable(false)
            .setPositiveButton("Entrar", (d, w) -> {
                store.setSenha(in.getText().toString());
                senhaTentativas = 0;
                precisaSenha = false;
                erroNaCarga = false;
                carregado = "";
                carregar();
            })
            .setNegativeButton("Cancelar", (d, w) -> precisaSenha = false)
            .show();
    }

    private void mostrar(String msg) {
        aviso.setText(msg);
        aviso.setVisibility(View.VISIBLE);
    }

    /** Voltar (flecha/físico) na raiz: vai pra tela de boas-vindas (de lá, voltar sai do app). */
    private void irParaBoasVindas() {
        store.setAbrirPedido(false);
        carregado = "";
        if (web != null) web.loadUrl("about:blank");
        startActivity(new Intent(this, WelcomeActivity.class));
    }

    @Override
    public boolean dispatchKeyEvent(KeyEvent e) {
        int code = e.getKeyCode();
        if (e.getAction() == KeyEvent.ACTION_DOWN && e.getRepeatCount() == 0) {
            switch (code) {
                case KeyEvent.KEYCODE_MENU:
                case KeyEvent.KEYCODE_SETTINGS:
                case KeyEvent.KEYCODE_INFO:
                    startActivity(new Intent(this, SettingsActivity.class));
                    return true;
                case KeyEvent.KEYCODE_DPAD_CENTER:
                case KeyEvent.KEYCODE_ENTER:
                    if (aviso.getVisibility() == View.VISIBLE) {
                        startActivity(new Intent(this, SettingsActivity.class));
                        return true;
                    }
                    break;
                case KeyEvent.KEYCODE_BACK:
                    if (aviso.getVisibility() == View.VISIBLE) { irParaBoasVindas(); return true; }
                    if (tv) {
                        // a página volta sozinha (vídeo → lista → câmeras); se já está na grade, vai pras boas-vindas
                        web.evaluateJavascript("window.tvBack?String(window.tvBack()):'false'", r -> {
                            if (r == null || !r.contains("true")) irParaBoasVindas();
                        });
                    } else if (web.canGoBack()) {
                        web.goBack();   // no celular o FTCam já fecha telas internas pelo "voltar"
                    } else {
                        irParaBoasVindas();   // já na raiz: voltar leva pra tela de boas-vindas
                    }
                    return true;
            }
        }
        if (code == KeyEvent.KEYCODE_BACK) return true;
        if (tv && (code == KeyEvent.KEYCODE_VOLUME_UP || code == KeyEvent.KEYCODE_VOLUME_DOWN
                || code == KeyEvent.KEYCODE_VOLUME_MUTE || code == KeyEvent.KEYCODE_MUTE)) {
            if (e.getAction() == KeyEvent.ACTION_DOWN) volume(code);
            return true;
        }
        // o OK do controle vira Enter pra página
        if (tv && (code == KeyEvent.KEYCODE_DPAD_CENTER || code == KeyEvent.KEYCODE_NUMPAD_ENTER)) {
            KeyEvent enter = new KeyEvent(e.getDownTime(), e.getEventTime(), e.getAction(),
                    KeyEvent.KEYCODE_ENTER, e.getRepeatCount(), e.getMetaState());
            return web.dispatchKeyEvent(enter);
        }
        return super.dispatchKeyEvent(e);
    }

    /**
     * Volume pelo controle da TV box. Sobe primeiro o volume do aparelho; quando ele já está no
     * máximo, sobe o amplificador do FTCam (até 300%). Pra baixar, faz o caminho de volta.
     * Mudo liga/desliga o som da câmera. A página mostra o aviso com o volume.
     */
    private void volume(int code) {
        AudioManager am = (AudioManager) getSystemService(AUDIO_SERVICE);
        int cur = am.getStreamVolume(AudioManager.STREAM_MUSIC);
        int max = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC);
        if (code == KeyEvent.KEYCODE_VOLUME_MUTE || code == KeyEvent.KEYCODE_MUTE) {
            web.evaluateJavascript("(function(){try{var id=S.sound;if(!id){var t=document.querySelectorAll('#grid > .tile')[S.layout==='1'?0:(S.tvSel||0)];"
                    + "id=t&&t.id?t.id.replace('t-',''):null}if(id){toggleSound(id);toast(S.sound?'Som ligado':'Som desligado (mudo)','info')}"
                    + "else toast('Escolha uma câmera pra ouvir','info')}catch(x){}})()", null);
            return;
        }
        boolean up = code == KeyEvent.KEYCODE_VOLUME_UP;
        if (up && cur < max) {
            am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_RAISE, 0);
            avisoVolume(Math.round((cur + 1) * 100f / max));
        } else if (!up) {
            // baixa primeiro o amplificador do FTCam (se passou de 100%), depois o do aparelho
            web.evaluateJavascript("(typeof volPct==='function'&&volPct()>100)?(setVol(volPct()-20),'amp'):'sys'", r -> {
                if (r != null && r.contains("amp")) {
                    web.evaluateJavascript("toast('Volume '+volPct()+'% (amplificado)','info')", null);
                } else if (cur > 0) {
                    am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_LOWER, 0);
                    avisoVolume(Math.round((cur - 1) * 100f / max));
                } else {
                    avisoVolume(0);
                }
            });
        } else {
            // aparelho no máximo: amplifica no FTCam
            web.evaluateJavascript("typeof volPct==='function'&&(setVol(Math.min(300,volPct()+20)),toast('Volume '+volPct()+'% (amplificado)','info'))", null);
        }
    }

    private void avisoVolume(int pct) {
        web.evaluateJavascript("typeof toast==='function'&&toast('" + (pct == 0 ? "Volume 0% (mudo)" : "Volume " + pct + "%")
                + "'+(S.sound?'':' · aperte OK numa câmera pra ouvir'),'info')", null);
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus && tv) hideSystemBars();
    }

    private void hideSystemBars() {
        getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
    }
}
