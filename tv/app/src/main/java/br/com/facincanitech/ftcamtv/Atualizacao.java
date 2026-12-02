package br.com.facincanitech.ftcamtv;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.net.Uri;
import android.widget.Toast;

import org.json.JSONObject;

/**
 * Avisa quando sai APK novo. O app NÃO se atualiza junto com o PC: o que vem do PC (painel)
 * atualiza sozinho, mas o que mora dentro do APK (login, tela inicial, stream) precisa instalar.
 * A versão do APK fica em tv/apk.json, que só muda quando o APK muda (não a cada versão do PC).
 */
final class Atualizacao {

    private static final String BASE = "https://github.com/facincanitech/ftcam/releases/latest/download/";
    private static final long INTERVALO = 6 * 3600_000L;

    private Atualizacao() { }

    static void conferir(Activity a, boolean agora) {
        Store s = new Store(a);
        long t = System.currentTimeMillis();
        if (!agora && t - s.ultimaConferencia() < INTERVALO) return;
        s.setUltimaConferencia(t);
        new Thread(() -> {
            try {
                JSONObject j = new JSONObject(Conta.get(BASE + "apk.json", 10000));
                String nova = j.optString("versao", "");
                boolean tem = maior(nova, BuildConfig.APK_VERSAO);
                a.runOnUiThread(() -> {
                    if (tem) perguntar(a, nova, j.optString("novidades", ""));
                    else if (agora) Toast.makeText(a, "Você já está na versão mais nova", Toast.LENGTH_SHORT).show();
                });
            } catch (Exception e) {
                if (agora) a.runOnUiThread(() ->
                        Toast.makeText(a, "Não consegui conferir agora (sem internet?)", Toast.LENGTH_SHORT).show());
            }
        }).start();
    }

    private static void perguntar(Activity a, String nova, String novidades) {
        if (a.isFinishing()) return;
        String url = BASE + (BuildConfig.CELULAR ? "FTCam-Celular.apk" : "FTCamTV.apk");
        new AlertDialog.Builder(a)
            .setTitle("Versão nova do app: " + nova)
            .setMessage((novidades.isEmpty() ? "" : novidades + "\n\n")
                    + "Baixe e instale por cima. O login e as câmeras continuam.")
            .setPositiveButton("Baixar", (d, w) -> {
                try {
                    a.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                } catch (Exception e) {   // TV box sem navegador
                    new AlertDialog.Builder(a).setTitle("Baixe neste endereço").setMessage(url)
                        .setPositiveButton("OK", null).show();
                }
            })
            .setNegativeButton("Depois", null)
            .show();
    }

    /** "1.2.10" > "1.2.9" (compara número por número). */
    static boolean maior(String a, String b) {
        String[] x = a.split("\\."), y = b.split("\\.");
        for (int i = 0; i < Math.max(x.length, y.length); i++) {
            int p = i < x.length ? num(x[i]) : 0, q = i < y.length ? num(y[i]) : 0;
            if (p != q) return p > q;
        }
        return false;
    }

    private static int num(String s) {
        try { return Integer.parseInt(s.replaceAll("\\D", "")); } catch (Exception e) { return 0; }
    }
}
