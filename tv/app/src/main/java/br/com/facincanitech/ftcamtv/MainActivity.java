package br.com.facincanitech.ftcamtv;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.UiModeManager;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.graphics.Color;
import android.media.AudioManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;
import android.webkit.HttpAuthHandler;
import android.webkit.JavascriptInterface;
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

import org.json.JSONObject;

/**
 * Casca do app (celular e TV box). Fluxo:
 *   tela 0  LoginActivity (Google) — sem login não tem onde conectar
 *   tela 1  inicio.html (dentro do APK): as câmeras da conta, em casa ou fora
 *   tocar numa câmera: em casa abre o painel do PC direto pela rede; fora, o stream (remoto.html)
 *
 * Na TV box (controle remoto): setas navegam, OK abre, Voltar volta, Menu abre os ajustes.
 */
public class MainActivity extends Activity {

    private static final String INICIO = "file:///android_asset/inicio.html";
    private static final String ASSETS = "file:///android_asset/";

    private final Handler ui = new Handler(Looper.getMainLooper());
    private Store store;
    private WebView web;
    private TextView aviso;
    private boolean tv;
    /** a página aberta é do próprio APK? Só elas usam a ponte (login, favoritos). O painel do PC não. */
    private volatile boolean paginaDoApp = false;
    private boolean naInicio = false;
    /** mostrando "voltando pras câmeras": o aviso fica até a tela 1 abrir */
    private boolean voltando = false;

    private final Runnable voltaInicio = this::abrirInicio;

    /** vigia: painel do PC parado (sem estado) → recarrega; se o acesso caiu, volta pra tela 1 */
    private final Runnable vigia = new Runnable() {
        @Override public void run() {
            if (web != null && !paginaDoApp && aviso.getVisibility() != View.VISIBLE) {
                web.evaluateJavascript("(typeof S!=='undefined'&&!!S.estado)?'ok':'no'", r -> {
                    if (r == null || !r.contains("ok")) web.reload();
                });
            }
            ui.postDelayed(this, 30000);
        }
    };

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        setVolumeControlStream(AudioManager.STREAM_MUSIC);   // botões de volume mexem no som do vídeo
        store = new Store(this);
        tv = ehTv();

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        // APK de teste (debug): deixa inspecionar a tela pelo PC via adb. O APK publicado não liga isso.
        if ((getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0) WebView.setWebContentsDebuggingEnabled(true);
        web = new WebView(this);
        web.setBackgroundColor(0xFF0A0F16);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);                 // o painel lembra grade/volume como no navegador
        s.setMediaPlaybackRequiresUserGesture(false); // som e vídeo tocam sem precisar tocar na tela
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);
        // sem onPermissionRequest: nenhuma página ganha câmera/microfone do aparelho
        web.setWebChromeClient(new WebChromeClient());
        web.addJavascriptInterface(new Ponte(), "FTApp");
        web.setWebViewClient(new WebViewClient() {
            @Override public void onPageStarted(WebView v, String url, android.graphics.Bitmap f) {
                paginaDoApp = url != null && url.startsWith(ASSETS);
                naInicio = url != null && url.startsWith(INICIO);
            }
            @Override public void onPageFinished(WebView v, String url) {
                if (url != null && !url.startsWith("about:") && !voltando) aviso.setVisibility(View.GONE);
            }
            @Override public void onReceivedError(WebView v, WebResourceRequest req, WebResourceError err) {
                if (req.isForMainFrame() && !paginaDoApp) falhou("Perdi a conexão com o FTCam de casa.");
            }
            // Android 5.1 (Fire TV antigo) só chama esta versão
            @SuppressWarnings("deprecation")
            @Override public void onReceivedError(WebView v, int code, String desc, String url) {
                if (Build.VERSION.SDK_INT < 23 && url != null && !url.startsWith(ASSETS))
                    falhou("Perdi a conexão com o FTCam de casa.");
            }
            @Override public void onReceivedHttpError(WebView v, WebResourceRequest req, WebResourceResponse resp) {
                if (req.isForMainFrame() && resp.getStatusCode() == 403)
                    falhou("O FTCam de casa não liberou esta conta.");
            }
            @Override public void onReceivedHttpAuthRequest(WebView v, HttpAuthHandler h, String host, String realm) {
                h.cancel();   // o acesso agora é pela conta, não por senha do painel
            }
        });
        root.addView(web, new FrameLayout.LayoutParams(-1, -1));

        aviso = new TextView(this);
        aviso.setTextColor(Color.WHITE);
        aviso.setTextSize(20);
        aviso.setGravity(Gravity.CENTER);
        aviso.setBackgroundColor(0xEE0B1118);
        aviso.setPadding(60, 60, 60, 60);
        aviso.setVisibility(View.GONE);
        aviso.setOnClickListener(v -> abrirInicio());
        root.addView(aviso, new FrameLayout.LayoutParams(-1, -1));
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
    protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        setIntent(i);
        tratarLogin(i);
    }

    @Override
    protected void onStart() {
        super.onStart();
        if (tv) hideSystemBars();
        if (tratarLogin(getIntent())) return;   // voltou do login do Google
        if (!store.logado()) {
            startActivity(new Intent(this, LoginActivity.class));
            finish();
            return;
        }
        String u = web.getUrl();
        if (u == null || u.startsWith("about:")) abrirInicio();
        Atualizacao.conferir(this, false);
        ui.removeCallbacks(vigia);
        ui.postDelayed(vigia, 30000);
    }

    @Override
    protected void onStop() {
        super.onStop();
        ui.removeCallbacks(vigia);
        ui.removeCallbacks(voltaInicio);
        // para vídeo e som ao sair do app (economiza dados/bateria); ao voltar, abre a tela 1
        web.loadUrl("about:blank");
    }

    /** Voltou do login do Google (deep link ftcam://login#access_token=...). Guarda a sessão. */
    private boolean tratarLogin(Intent intent) {
        Uri d = intent != null ? intent.getData() : null;
        if (d == null || !"ftcam".equals(d.getScheme())) return false;
        String frag = d.getFragment();
        if (frag == null) frag = d.getEncodedQuery();
        intent.setData(null);
        if (frag == null) return false;
        String acc = null, ref = null;
        for (String kv : frag.split("&")) {
            int i = kv.indexOf('=');
            if (i < 0) continue;
            String k = kv.substring(0, i), val = Uri.decode(kv.substring(i + 1));
            if (k.equals("access_token")) acc = val;
            else if (k.equals("refresh_token")) ref = val;
        }
        if (acc == null || acc.isEmpty()) return false;
        store.setConta(acc, ref);
        Toast.makeText(this, "Conectado à sua conta ✓", Toast.LENGTH_SHORT).show();
        abrirInicio();
        return true;
    }

    private void abrirInicio() {
        ui.removeCallbacks(voltaInicio);
        voltando = false;
        aviso.setVisibility(View.GONE);
        web.loadUrl(INICIO + (tv ? "?tv=1" : ""));
        web.requestFocus();
    }

    /** O painel do PC caiu ou recusou: avisa e volta pra tela 1 (que testa casa/fora de novo). */
    private void falhou(String msg) {
        mostrar(msg + "\n\nVoltando pras câmeras…");
        voltando = true;
        ui.removeCallbacks(voltaInicio);
        ui.postDelayed(voltaInicio, 2500);
    }

    private void mostrar(String msg) {
        aviso.setText(msg);
        aviso.setVisibility(View.VISIBLE);
    }

    private void sairDaConta() {
        store.sairConta();
        startActivity(new Intent(this, LoginActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TASK | Intent.FLAG_ACTIVITY_NEW_TASK));
        finish();
    }

    private void abrirFora(String url) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
        } catch (Exception e) {
            Toast.makeText(this, "Não consegui abrir o navegador", Toast.LENGTH_SHORT).show();
        }
    }

    /** Wi-Fi ou cabo: só aí vale testar se o PC está na mesma rede (no 4G/5G nem tenta). */
    private boolean temRedeLocal() {
        try {
            android.net.ConnectivityManager cm =
                    (android.net.ConnectivityManager) getSystemService(CONNECTIVITY_SERVICE);
            if (cm == null) return false;
            if (Build.VERSION.SDK_INT >= 23) {
                android.net.NetworkCapabilities c = cm.getNetworkCapabilities(cm.getActiveNetwork());
                return c != null && (c.hasTransport(android.net.NetworkCapabilities.TRANSPORT_WIFI)
                        || c.hasTransport(android.net.NetworkCapabilities.TRANSPORT_ETHERNET));
            }
            android.net.NetworkInfo ni = cm.getActiveNetworkInfo();
            return ni != null && (ni.getType() == android.net.ConnectivityManager.TYPE_WIFI
                    || ni.getType() == 9 /* TYPE_ETHERNET */);
        } catch (Exception e) {
            return false;
        }
    }

    /**
     * Ponte JS → app, só pras páginas do próprio APK (tela 1 e stream). Cada método confere
     * paginaDoApp: se o WebView estiver no painel do PC (ou num aparelho falso na rede), não entrega nada.
     */
    private final class Ponte {
        @JavascriptInterface public String token() { return paginaDoApp ? Conta.token(MainActivity.this) : ""; }
        @JavascriptInterface public String email() { return paginaDoApp ? Conta.email(MainActivity.this) : ""; }
        @JavascriptInterface public boolean tv() { return tv; }
        @JavascriptInterface public String versao() { return BuildConfig.APK_VERSAO; }
        @JavascriptInterface public String favoritos() { return paginaDoApp ? store.favoritos() : "[]"; }
        @JavascriptInterface public void salvarFavoritos(String json) { if (paginaDoApp) store.setFavoritos(json); }

        /** O PC da conta responde nesta rede? Confere o id (não abre outro FTCam/aparelho qualquer). */
        @JavascriptInterface public boolean emCasa(String lan, String id) {
            if (!paginaDoApp || lan == null || id == null || !lan.matches("^[0-9.]+:\\d{2,5}$") || !temRedeLocal())
                return false;
            try {
                JSONObject j = new JSONObject(Conta.get("http://" + lan + "/api/ping", 1500));
                return j.optBoolean("ftcam") && id.equals(j.optString("id"));
            } catch (Exception e) {
                return false;
            }
        }

        @JavascriptInterface public void ajustes() {
            if (paginaDoApp) ui.post(() -> startActivity(new Intent(MainActivity.this, SettingsActivity.class)));
        }
        // a aba Ajustes da tela 1 mostra esses ajustes ali mesmo (sem abrir outra tela)
        @JavascriptInterface public void procurarVersao() {
            if (paginaDoApp) ui.post(() -> Atualizacao.conferir(MainActivity.this, true));
        }
        @JavascriptInterface public boolean abrirAoLigar() { return paginaDoApp && store.abrirAoLigar(); }
        @JavascriptInterface public void setAbrirAoLigar(boolean ligar) { if (paginaDoApp && tv) store.setAbrirAoLigar(ligar); }
        @JavascriptInterface public void permissaoAbrirSozinho() {
            if (paginaDoApp && tv) ui.post(MainActivity.this::pedirSobreposicao);
        }
        @JavascriptInterface public void sair() { if (paginaDoApp) ui.post(MainActivity.this::sairDaConta); }
        /** TV box: o OK do controle vira Enter e não abre o teclado sozinho num campo de texto. */
        @JavascriptInterface public void teclado() {
            if (paginaDoApp) ui.post(() -> {
                android.view.inputmethod.InputMethodManager im =
                        (android.view.inputmethod.InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
                if (im != null) im.showSoftInput(web, 0);   // 0 = pedido explícito (o IMPLICIT a TV ignora)
            });
        }
        @JavascriptInterface public void site(String url) {
            if (paginaDoApp && url != null && url.startsWith("https://")) ui.post(() -> abrirFora(url));
        }

        /**
         * Adicionar/editar câmera pelo app: o celular só leva o pedido pro FTCam do PC (em casa, pela rede);
         * quem procura, testa e salva a câmera é o PC. A página do APK não lê resposta de outro endereço
         * (CORS), então o pedido sai daqui e a resposta volta em pcResposta(n, status, texto).
         * Só os caminhos de câmera: a ponte não vira porta pra outras coisas do PC.
         */
        @JavascriptInterface public void pc(int n, String metodo, String lan, String caminho, String passe, String corpo) {
            if (!paginaDoApp || lan == null || !lan.matches("^[0-9.]+:\\d{2,5}$") || caminho == null
                    || !caminho.matches("^/api/(descobrir|config|cameras|cameras/testar)$")
                    || !("GET".equals(metodo) || "POST".equals(metodo))) {
                devolvePc(n, 0, "");
                return;
            }
            new Thread(() -> {
                int code = 0;
                String texto = "";
                java.net.HttpURLConnection c = null;
                try {
                    c = (java.net.HttpURLConnection) new java.net.URL("http://" + lan + caminho).openConnection();
                    c.setConnectTimeout(4000);
                    c.setReadTimeout(caminho.endsWith("testar") ? 45000 : 20000);  // testar abre a câmera
                    c.setRequestMethod(metodo);
                    if (passe != null && !passe.isEmpty()) c.setRequestProperty("X-FTPasse", passe);
                    if ("POST".equals(metodo)) {
                        byte[] b = (corpo == null ? "" : corpo).getBytes("UTF-8");
                        c.setDoOutput(true);
                        c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                        c.setFixedLengthStreamingMode(b.length);
                        c.getOutputStream().write(b);
                    }
                    code = c.getResponseCode();
                    java.io.InputStream in = code >= 400 ? c.getErrorStream() : c.getInputStream();
                    texto = in != null ? Conta.ler(in) : "";
                } catch (Exception e) {
                    code = 0;   // não achou o PC (fora de casa, PC desligado) ou demorou demais
                } finally {
                    if (c != null) c.disconnect();
                }
                devolvePc(n, code, texto);
            }, "ftcam-pc").start();
        }
    }

    private void devolvePc(int n, int code, String texto) {
        // U+2028/2029 quebram string de JS em WebView antigo (Android 5.1)
        String t = JSONObject.quote(texto == null ? "" : texto).replace("\u2028", "\\u2028").replace("\u2029", "\\u2029");
        ui.post(() -> {
            if (paginaDoApp) web.evaluateJavascript("window.pcResposta&&pcResposta(" + n + "," + code + "," + t + ")", null);
        });
    }

    /** Algumas TV box (Android 10+) só deixam o app abrir sozinho ao ligar com esta permissão. */
    private void pedirSobreposicao() {
        try {
            startActivity(new Intent(android.provider.Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                    Uri.parse("package:" + getPackageName())));
        } catch (Exception e) {
            Toast.makeText(this, "Esta TV box não tem essa tela (normalmente já abre sozinho).", Toast.LENGTH_LONG).show();
        }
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
                case KeyEvent.KEYCODE_BACK:
                    voltar();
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
     * Voltar: primeiro a própria página fecha o que tiver aberto (menu, vídeo, lista);
     * depois volta pra tela 1; na tela 1, sai do app (fica em segundo plano).
     */
    private void voltar() {
        if (aviso.getVisibility() == View.VISIBLE) { abrirInicio(); return; }
        String js = naInicio ? "window.voltar?String(window.voltar()):'false'"
                : (tv && !paginaDoApp) ? "window.tvBack?String(window.tvBack()):'false'" : "'false'";
        web.evaluateJavascript(js, r -> {
            if (r != null && r.contains("true")) return;
            if (naInicio) moveTaskToBack(true);
            else if (web.canGoBack()) web.goBack();
            else abrirInicio();
        });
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
