package br.com.facincanitech.ftcamtv;

import android.content.Context;
import android.util.Base64;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * Login Google (pelo Supabase). Guarda e RENOVA o token sozinho: o token vale 1 hora,
 * e sem renovar o app "deslogava" calado (stream e convidados paravam).
 */
final class Conta {

    static final String SUPABASE = "https://xiomzdbvlubzygqevupc.supabase.co";
    static final String PUBLICA = "sb_publishable_wfTKS6Y6yTbyeRlLfaFKUg_HSJpURrG";  // chave pública
    // o Supabase cuida do Google e devolve pro app em ftcam://login (está nos Redirect URLs do Supabase)
    static final String AUTH_URL = SUPABASE + "/auth/v1/authorize?provider=google&redirect_to=ftcam://login";

    private Conta() { }

    /** Token válido por pelo menos mais 2 min. "" = sem login (ou o login foi cancelado no Google). */
    static synchronized String token(Context ctx) {
        Store s = new Store(ctx);
        String t = s.tokenConta();
        if (t.isEmpty()) return "";
        if (expira(t) - System.currentTimeMillis() / 1000 > 120) return t;
        String r = s.refreshConta();
        if (r.isEmpty()) return t;
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(SUPABASE + "/auth/v1/token?grant_type=refresh_token").openConnection();
            c.setRequestMethod("POST");
            c.setConnectTimeout(8000);
            c.setReadTimeout(8000);
            c.setDoOutput(true);
            c.setRequestProperty("apikey", PUBLICA);
            c.setRequestProperty("Content-Type", "application/json");
            try (OutputStream o = c.getOutputStream()) {
                o.write(new JSONObject().put("refresh_token", r).toString().getBytes("UTF-8"));
            }
            int code = c.getResponseCode();
            if (code == 200) {
                JSONObject j = new JSONObject(ler(c.getInputStream()));
                String novo = j.optString("access_token", "");
                if (!novo.isEmpty()) {
                    s.setConta(novo, j.optString("refresh_token", r));
                    return novo;
                }
            } else if (code == 400 || code == 401) {
                s.sairConta();   // renovação recusada de vez: pede pra entrar de novo
                return "";
            }
        } catch (Exception ignored) {
            // sem internet agora: devolve o que tem; tenta renovar de novo na próxima chamada
        } finally {
            if (c != null) c.disconnect();
        }
        return t;
    }

    /** Email da conta (vem dentro do próprio token). */
    static String email(Context ctx) {
        JSONObject p = payload(new Store(ctx).tokenConta());
        return p == null ? "" : p.optString("email", "");
    }

    private static long expira(String jwt) {
        JSONObject p = payload(jwt);
        return p == null ? 0 : p.optLong("exp", 0);
    }

    private static JSONObject payload(String jwt) {
        try {
            String[] partes = jwt.split("\\.");
            byte[] b = Base64.decode(partes[1], Base64.URL_SAFE | Base64.NO_PADDING | Base64.NO_WRAP);
            return new JSONObject(new String(b, "UTF-8"));
        } catch (Exception e) {
            return null;
        }
    }

    static String ler(InputStream in) throws java.io.IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
        in.close();
        return out.toString("UTF-8");
    }

    /** GET simples (ping do PC, versão nova do app). */
    static String get(String url, int timeoutMs) throws java.io.IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        try {
            c.setConnectTimeout(timeoutMs);
            c.setReadTimeout(timeoutMs);
            c.setInstanceFollowRedirects(true);
            if (c.getResponseCode() != 200) throw new java.io.IOException("HTTP " + c.getResponseCode());
            return ler(c.getInputStream());
        } finally {
            c.disconnect();
        }
    }
}
