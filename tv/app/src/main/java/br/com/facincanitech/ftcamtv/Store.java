package br.com.facincanitech.ftcamtv;

import android.content.Context;
import android.content.SharedPreferences;

/** Ajustes do app, guardados no próprio aparelho. */
public class Store {

    private final SharedPreferences p;

    public Store(Context ctx) {
        p = ctx.getSharedPreferences("ftcamtv", Context.MODE_PRIVATE);
    }

    /** TV box: abrir as câmeras sozinho quando ligar. */
    public boolean abrirAoLigar() { return p.getBoolean("boot", false); }
    public void setAbrirAoLigar(boolean v) { p.edit().putBoolean("boot", v).apply(); }

    /** Conta (login Google via Supabase): token de acesso + refresh (o Conta renova sozinho). */
    public String tokenConta() { return p.getString("conta_token", ""); }
    public String refreshConta() { return p.getString("conta_refresh", ""); }
    public void setConta(String token, String refresh) {
        p.edit().putString("conta_token", token == null ? "" : token)
                .putString("conta_refresh", refresh == null ? "" : refresh).apply();
    }
    public void sairConta() { p.edit().remove("conta_token").remove("conta_refresh").apply(); }
    public boolean logado() { return !tokenConta().isEmpty(); }

    /** Câmeras favoritas da tela inicial: JSON com "idDoPC:idDaCamera". */
    public String favoritos() { return p.getString("favoritos", "[]"); }
    public void setFavoritos(String json) { p.edit().putString("favoritos", json).apply(); }

    /** Última vez que conferiu se tem APK novo. */
    public long ultimaConferencia() { return p.getLong("upd_em", 0); }
    public void setUltimaConferencia(long t) { p.edit().putLong("upd_em", t).apply(); }
    /** "Depois" no aviso de versão nova: não pergunta dessa versão por um tempo. */
    public String adiadaVersao() { return p.getString("upd_adiada", ""); }
    public long adiadaEm() { return p.getLong("upd_adiada_em", 0); }
    public void adiar(String versao, long t) { p.edit().putString("upd_adiada", versao).putLong("upd_adiada_em", t).apply(); }
    /** Só no APK de teste (debug): endereço de um servidor local com apk.json e o APK novo. */
    public String testeAtualizacao() { return p.getString("teste_atualizacao", ""); }
}
