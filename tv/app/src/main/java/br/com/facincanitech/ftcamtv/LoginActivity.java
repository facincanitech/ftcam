package br.com.facincanitech.ftcamtv;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.Gravity;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * Tela 0 (celular e TV box): só entra com a conta Google. Sem login o app não tem onde conectar:
 * ele só enxerga o FTCam do computador que entrou com a MESMA conta (ou que te convidou).
 */
public class LoginActivity extends Activity {

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(0xFF0B1118);

        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setGravity(Gravity.CENTER);
        col.setPadding(dp(40), dp(40), dp(40), dp(40));

        TextView t = new TextView(this);
        t.setText("FTCam");
        t.setTextColor(Color.WHITE);
        t.setTextSize(36);
        t.setGravity(Gravity.CENTER);
        col.addView(t);

        TextView s = new TextView(this);
        s.setText("Entre com a mesma conta Google que você usou no FTCam do computador.");
        s.setTextColor(0xFF9FB0C3);
        s.setTextSize(15);
        s.setGravity(Gravity.CENTER);
        s.setPadding(0, dp(10), 0, dp(34));
        col.addView(s);

        Button g = new Button(this);
        g.setText("Entrar com Google");
        g.setAllCaps(false);
        g.setTextSize(17);
        g.setOnClickListener(v -> entrar());
        col.addView(g, new LinearLayout.LayoutParams(-1, -2));
        g.requestFocus();

        TextView gd = new TextView(this);
        gd.setText("Em casa, o app conecta direto pela rede; fora, pela internet.");
        gd.setTextColor(0xFF8b97ad);
        gd.setTextSize(12);
        gd.setGravity(Gravity.CENTER);
        gd.setPadding(0, dp(8), 0, 0);
        col.addView(gd);

        root.addView(col, new FrameLayout.LayoutParams(-1, -1));

        // "?" de ajuda no canto (toque; na TV box dá foco pelo controle)
        TextView ajuda = new TextView(this);
        ajuda.setText("?");
        ajuda.setTextColor(Color.WHITE);
        ajuda.setTextSize(22);
        ajuda.setGravity(Gravity.CENTER);
        ajuda.setBackgroundColor(0x33FFFFFF);
        ajuda.setFocusable(true);
        ajuda.setClickable(true);
        ajuda.setOnClickListener(v -> explicar());
        FrameLayout.LayoutParams alp = new FrameLayout.LayoutParams(dp(46), dp(46));
        alp.gravity = Gravity.TOP | Gravity.END;
        alp.topMargin = dp(16);
        alp.rightMargin = dp(16);
        root.addView(ajuda, alp);

        setContentView(root);
    }

    private void entrar() {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(Conta.AUTH_URL)));
        } catch (Exception e) {   // TV box sem navegador
            new AlertDialog.Builder(this)
                .setTitle("Não achei um navegador")
                .setMessage("Pra entrar com o Google, este aparelho precisa de um navegador instalado.")
                .setPositiveButton("OK", null).show();
        }
    }

    private void explicar() {
        new AlertDialog.Builder(this)
            .setTitle("Como funciona")
            .setMessage(
                "1. No computador, abra o FTCam → Acesso de fora → Entrar com Google.\n\n" +
                "2. Aqui, entre com a MESMA conta. As câmeras aparecem sozinhas.\n\n" +
                "Em casa (mesmo Wi-Fi do computador) o app conecta direto, sem gastar internet. " +
                "Fora de casa, vai pela internet.\n\n" +
                "Pra outra pessoa ver, o dono convida o email dela no FTCam do computador.")
            .setPositiveButton("Entendi", null)
            .show();
    }

    @Override
    protected void onResume() {
        super.onResume();
        // voltou do navegador já logado? segue pras câmeras
        if (new Store(this).logado()) {
            startActivity(new Intent(this, MainActivity.class));
            finish();
        }
    }

    private int dp(int v) {
        return (int) (v * getResources().getDisplayMetrics().density);
    }
}
