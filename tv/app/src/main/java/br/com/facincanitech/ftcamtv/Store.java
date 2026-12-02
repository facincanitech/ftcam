package br.com.facincanitech.ftcamtv;

import android.content.Context;
import android.content.SharedPreferences;

/** Ajustes do app, guardados na própria TV box. */
public class Store {

    private final SharedPreferences p;

    public Store(Context ctx) {
        p = ctx.getSharedPreferences("ftcamtv", Context.MODE_PRIVATE);
    }

    /** Endereço do FTCam no notebook, ex.: 192.168.1.7:8080 */
    public String endereco() { return p.getString("endereco", ""); }
    public void setEndereco(String v) { p.edit().putString("endereco", v.trim()).apply(); }

    /** Senha do painel (só se tiver colocado senha no FTCam). */
    public String senha() { return p.getString("senha", ""); }
    public void setSenha(String v) { p.edit().putString("senha", v).apply(); }

    public boolean abrirAoLigar() { return p.getBoolean("boot", false); }
    public void setAbrirAoLigar(boolean v) { p.edit().putBoolean("boot", v).apply(); }

    /** Conta (login Google via Supabase): token de acesso + refresh. */
    public String tokenConta() { return p.getString("conta_token", ""); }
    public String refreshConta() { return p.getString("conta_refresh", ""); }
    public void setConta(String token, String refresh) {
        p.edit().putString("conta_token", token == null ? "" : token)
                .putString("conta_refresh", refresh == null ? "" : refresh).apply();
    }
    public void sairConta() { p.edit().remove("conta_token").remove("conta_refresh").apply(); }
    public boolean logado() { return !tokenConta().isEmpty(); }

    /** usuário escolheu "usar só na rede de casa" (sem conta). */
    public boolean pulouLogin() { return p.getBoolean("pulou_login", false); }
    public void setPulouLogin(boolean v) { p.edit().putBoolean("pulou_login", v).apply(); }

    /** tocou "Abrir painel" na tela de boas-vindas (fica salvo pra não se perder entre telas). */
    public boolean abrirPedido() { return p.getBoolean("abrir_pedido", false); }
    public void setAbrirPedido(boolean v) { p.edit().putBoolean("abrir_pedido", v).apply(); }

    /** usa a tela inicial nova (estilo Tapo, servida pelo FTCam em /casa). */
    public boolean telaNova() { return p.getBoolean("tela_nova", false); }
    public void setTelaNova(boolean v) { p.edit().putBoolean("tela_nova", v).apply(); }

    /** tv = layout pro controle remoto; senão, o layout normal (celular/tablet, toque) */
    public String url(boolean tv) {
        String e = endereco();
        if (e.isEmpty()) return "";
        if (!e.startsWith("http")) e = "http://" + e;
        if (!e.matches("^https?://[^/]+:\\d+.*")) e = e.replaceAll("/+$", "") + ":8080";
        return e.replaceAll("/+$", "") + (tv ? "/?tv=1" : "/?ver=1");
    }
}
