package br.com.facincanitech.ftcamtv;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Bundle;
import android.view.Gravity;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

/**
 * Tela de boas-vindas (depois do login). Um botão grande "Abrir painel FTCam" e, embaixo,
 * atalhos (ajustes, ajuda, mais apps, contato, sair da conta).
 *
 * O toque no "Abrir painel" também serve de gesto: aí o app verifica se está na mesma rede
 * da câmera e abre no modo certo sozinho (local em casa, stream fora). Os dois modos têm a
 * mesma cara — só muda o tipo de conexão.
 */
public class WelcomeActivity extends Activity {

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        Store store = new Store(this);

        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setGravity(Gravity.CENTER);
        col.setBackgroundColor(0xFF0B1118);
        col.setPadding(dp(40), dp(40), dp(40), dp(40));

        TextView t = new TextView(this);
        t.setText("FTCam");
        t.setTextColor(Color.WHITE);
        t.setTextSize(36);
        t.setGravity(Gravity.CENTER);
        col.addView(t);

        TextView s = new TextView(this);
        s.setText("Tudo pronto. Abra o painel pra ver suas câmeras.");
        s.setTextColor(0xFF9FB0C3);
        s.setTextSize(15);
        s.setGravity(Gravity.CENTER);
        s.setPadding(0, dp(10), 0, dp(34));
        col.addView(s);

        // botão grande: abrir o painel (dispara a verificação de rede casa x fora)
        Button abrir = new Button(this);
        abrir.setText("Abrir painel FTCam");
        abrir.setAllCaps(false);
        abrir.setTextSize(19);
        abrir.setTextColor(0xFF042039);
        abrir.setTypeface(abrir.getTypeface(), Typeface.BOLD);
        abrir.setBackgroundColor(0xFF3FA9F5);
        abrir.setPadding(dp(18), dp(18), dp(18), dp(18));
        abrir.setOnClickListener(v -> {
            store.setAbrirPedido(true);   // pedido salvo: o MainActivity abre a detecção sem depender de extra
            startActivity(new Intent(this, MainActivity.class));
            finish();
        });
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        col.addView(abrir, lp);
        abrir.requestFocus();

        TextView dica = new TextView(this);
        dica.setText("Em casa conecta direto pela rede (não gasta internet); fora, vai pela internet.");
        dica.setTextColor(0xFF8b97ad);
        dica.setTextSize(12);
        dica.setGravity(Gravity.CENTER);
        dica.setPadding(0, dp(10), 0, dp(28));
        col.addView(dica);

        // atalhos
        col.addView(link("Ajustes", v ->
            startActivity(new Intent(this, SettingsActivity.class))));
        col.addView(link("Ajuda", v ->
            abrirUrl("https://facincanitech.github.io/ftcam/#tutorial")));
        col.addView(link("Mais apps da FacincaniTech", v ->
            abrirUrl("https://facincanitech.github.io/")));
        col.addView(link("Contato", v -> {
            try {
                startActivity(new Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:facincanitech@gmail.com")));
            } catch (Exception e) {
                abrirUrl("https://facincanitech.github.io/");
            }
        }));
        if (store.logado()) {
            col.addView(link("Sair da conta", v -> {
                store.sairConta();
                Toast.makeText(this, "Desconectado da conta", Toast.LENGTH_SHORT).show();
                startActivity(new Intent(this, LoginActivity.class));
                finish();
            }));
        }

        setContentView(col);
    }

    private void abrirUrl(String u) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(u)));
        } catch (Exception e) {
            Toast.makeText(this, "Não consegui abrir o navegador", Toast.LENGTH_SHORT).show();
        }
    }

    private TextView link(String texto, android.view.View.OnClickListener l) {
        TextView tv = new TextView(this);
        tv.setText(texto);
        tv.setTextColor(0xFFCBD5E1);
        tv.setTextSize(16);
        tv.setGravity(Gravity.CENTER);
        tv.setPadding(dp(16), dp(13), dp(16), dp(13));
        tv.setFocusable(true);
        tv.setClickable(true);
        tv.setBackgroundColor(0x11FFFFFF);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.topMargin = dp(8);
        tv.setLayoutParams(lp);
        tv.setOnClickListener(l);
        return tv;
    }

    /** Back na tela inicial sai do app (não fica em loop voltando pras câmeras). */
    @Override
    public void onBackPressed() {
        finishAffinity();
    }

    private int dp(int v) {
        return (int) (v * getResources().getDisplayMetrics().density);
    }
}
