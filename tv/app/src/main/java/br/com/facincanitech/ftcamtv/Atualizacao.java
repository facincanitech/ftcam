package br.com.facincanitech.ftcamtv;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.net.Uri;
import android.os.Build;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * Atualiza o app. O que vem do PC (painel) atualiza sozinho, mas o que mora DENTRO do APK (login,
 * tela inicial, stream) precisa instalar. A versão do APK fica em tv/apk.json, que só muda quando o
 * APK muda (não a cada versão do PC).
 * O app confere ao abrir, baixa o APK novo ele mesmo e abre a tela de instalação do Android: a pessoa
 * só toca em "Atualizar" (antes abria o navegador e era tudo na mão). Sem nenhum toque, só a Play Store.
 */
final class Atualizacao {

    private static final String BASE = "https://github.com/facincanitech/ftcam/releases/latest/download/";
    private static final long INTERVALO = 30 * 60_000L;   // confere ao abrir, no máximo a cada 30 min
    private static final long ADIAR = 12 * 3600_000L;     // "Depois": não pergunta dessa versão por 12 h
    static final String ARQUIVO = "atualizacao.apk";

    private Atualizacao() { }

    private static String base(Context c) {
        // só no APK de teste (debug): aponta pra um servidor local. No publicado o R8 tira isso.
        if (BuildConfig.DEBUG) {
            String t = new Store(c).testeAtualizacao();
            if (!t.isEmpty()) return t;
        }
        return BASE;
    }

    static void conferir(Activity a, boolean agora) {
        Store s = new Store(a);
        long t = System.currentTimeMillis();
        if (!agora && t - s.ultimaConferencia() < INTERVALO) return;
        s.setUltimaConferencia(t);
        limparVelho(a);
        new Thread(() -> {
            try {
                JSONObject j = new JSONObject(Conta.get(base(a) + "apk.json", 10000));
                String nova = j.optString("versao", "");
                boolean tem = maior(nova, BuildConfig.APK_VERSAO);
                boolean adiada = !agora && nova.equals(s.adiadaVersao()) && t - s.adiadaEm() < ADIAR;
                a.runOnUiThread(() -> {
                    if (tem && !adiada) perguntar(a, nova, j.optString("novidades", ""));
                    else if (agora && !tem) Toast.makeText(a, "Você já está na versão mais nova", Toast.LENGTH_SHORT).show();
                });
            } catch (Exception e) {
                if (agora) a.runOnUiThread(() ->
                        Toast.makeText(a, "Não consegui conferir agora (sem internet?)", Toast.LENGTH_SHORT).show());
            }
        }).start();
    }

    private static void perguntar(Activity a, String nova, String novidades) {
        if (a.isFinishing()) return;
        new AlertDialog.Builder(a)
            .setTitle("Versão nova do app: " + nova)
            .setMessage((novidades.isEmpty() ? "" : novidades + "\n\n") + "O login e as câmeras continuam.")
            .setPositiveButton("Atualizar", (d, w) -> baixar(a))
            .setNegativeButton("Depois", (d, w) -> new Store(a).adiar(nova, System.currentTimeMillis()))
            .show();
    }

    private static void baixar(Activity a) {
        AlertDialog espera = new AlertDialog.Builder(a).setTitle("Baixando a versão nova…")
                .setMessage("Só um instante.").setCancelable(false).show();
        String url = base(a) + (BuildConfig.CELULAR ? "FTCam-Celular.apk" : "FTCamTV.apk");
        new Thread(() -> {
            File f = null;
            String erro = null;
            try {
                f = baixarApk(a, url);
                // confere que é mesmo o FTCam (o Android ainda exige a mesma assinatura pra instalar por cima)
                PackageInfo pi = a.getPackageManager().getPackageArchiveInfo(f.getPath(), 0);
                if (pi == null || !a.getPackageName().equals(pi.packageName)) erro = "O arquivo baixado não é o FTCam.";
            } catch (Exception e) {
                erro = "Não consegui baixar agora (sem internet?).";
            }
            File apk = f;
            String err = erro;
            a.runOnUiThread(() -> {
                try { espera.dismiss(); } catch (Exception ignored) { }
                if (a.isFinishing()) return;
                if (err != null) falhou(a, err, url);
                else instalar(a, apk, url);
            });
        }).start();
    }

    /** Onde o APK baixado fica: no Android 7+ sai pelo ApkProvider; antes, o instalador lê o arquivo direto. */
    static File arquivo(Context c) {
        return Build.VERSION.SDK_INT >= 24 ? new File(new File(c.getCacheDir(), "apk"), ARQUIVO) : c.getFileStreamPath(ARQUIVO);
    }

    @SuppressWarnings("deprecation")
    private static File baixarApk(Context c, String url) throws IOException {
        File f = arquivo(c);
        OutputStream out;
        if (Build.VERSION.SDK_INT >= 24) {
            //noinspection ResultOfMethodCallIgnored
            f.getParentFile().mkdirs();
            out = new FileOutputStream(f);
        } else {
            // Android 5/6 (TV box antiga): o instalador do sistema só lê arquivo aberto pra leitura
            out = c.openFileOutput(ARQUIVO, Context.MODE_WORLD_READABLE);
        }
        HttpURLConnection h = (HttpURLConnection) new URL(url).openConnection();
        try (OutputStream o = out) {
            h.setConnectTimeout(15000);
            h.setReadTimeout(30000);
            h.setInstanceFollowRedirects(true);
            if (h.getResponseCode() != 200) throw new IOException("HTTP " + h.getResponseCode());
            try (InputStream in = h.getInputStream()) {
                byte[] b = new byte[32768];
                int n;
                while ((n = in.read(b)) > 0) o.write(b, 0, n);
            }
        } finally {
            h.disconnect();
        }
        return f;
    }

    @SuppressWarnings("deprecation")
    private static void instalar(Activity a, File apk, String url) {
        try {
            Intent i = new Intent(Intent.ACTION_INSTALL_PACKAGE);
            if (Build.VERSION.SDK_INT >= 24) {
                i.setData(ApkProvider.uri(a));
                i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            } else {
                i.setData(Uri.fromFile(apk));
            }
            a.startActivity(i);   // Android pergunta "Atualizar?" e no fim oferece "Abrir"
        } catch (Exception e) {
            falhou(a, "Não consegui abrir o instalador deste aparelho.", url);
        }
    }

    private static void falhou(Activity a, String msg, String url) {
        new AlertDialog.Builder(a).setTitle("Não deu pra atualizar")
            .setMessage(msg + "\n\nDá pra baixar pelo navegador e instalar por cima.")
            .setPositiveButton("Abrir no navegador", (d, w) -> {
                try {
                    a.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                } catch (Exception e) {   // TV box sem navegador
                    new AlertDialog.Builder(a).setTitle("Baixe neste endereço").setMessage(url)
                        .setPositiveButton("OK", null).show();
                }
            })
            .setNegativeButton("Fechar", null)
            .show();
    }

    /** Apaga o APK de uma atualização antiga (fica 1 h, pro instalador ter tempo de ler). */
    private static void limparVelho(Context c) {
        File f = arquivo(c);
        if (f.exists() && System.currentTimeMillis() - f.lastModified() > 3600_000L) {
            //noinspection ResultOfMethodCallIgnored
            f.delete();
        }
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
