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
 * Porta de entrada do app (celular e TV box). Duas formas:
 *   1) Entrar com Google  — ver as câmeras de qualquer lugar, fora de casa (stream).
 *   2) Conexão direta      — pelo IP, só na rede de casa (não gasta internet de fora).
 * O "?" no canto explica a diferença.
 */
public class LoginActivity extends Activity {

    // o Supabase cuida do Google e devolve pro app em ftcam://login (precisa estar nos Redirect URLs do Supabase)
    static final String AUTH_URL =
        "https://xiomzdbvlubzygqevupc.supabase.co/auth/v1/authorize?provider=google&redirect_to=ftcam://login";

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        Store store = new Store(this);
        store.setAbrirPedido(false);   // deslogou/entrou no login: no próximo login mostra as boas-vindas uma vez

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
        s.setText("Como você quer abrir as câmeras?");
        s.setTextColor(0xFF9FB0C3);
        s.setTextSize(15);
        s.setGravity(Gravity.CENTER);
        s.setPadding(0, dp(10), 0, dp(34));
        col.addView(s);

        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);

        // 1) entrar com a conta Google (ver de qualquer lugar)
        Button g = new Button(this);
        g.setText("Entrar com Google");
        g.setAllCaps(false);
        g.setTextSize(17);
        g.setOnClickListener(v -> startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(AUTH_URL))));
        col.addView(g, lp);

        TextView gd = new TextView(this);
        gd.setText("Melhor pra usar fora de casa (stream)");
        gd.setTextColor(0xFF8b97ad);
        gd.setTextSize(12);
        gd.setGravity(Gravity.CENTER);
        gd.setPadding(0, dp(6), 0, dp(26));
        col.addView(gd);

        // 2) conexão direta pela rede local (IP / detecção)
        Button d = new Button(this);
        d.setText("Conexão direta (rede local)");
        d.setAllCaps(false);
        d.setTextSize(17);
        d.setOnClickListener(v -> {
            startActivity(new Intent(this, MainActivity.class).putExtra("local", true));
            finish();
        });
        col.addView(d, lp);

        TextView dd = new TextView(this);
        dd.setText("Pelo IP, bom pra usar dentro de casa");
        dd.setTextColor(0xFF8b97ad);
        dd.setTextSize(12);
        dd.setGravity(Gravity.CENTER);
        dd.setPadding(0, dp(6), 0, 0);
        col.addView(dd);

        root.addView(col, new FrameLayout.LayoutParams(-1, -1));

        // "?" de ajuda no canto (clique/toque; na TV box dá foco pelo controle)
        TextView ajuda = new TextView(this);
        ajuda.setText("?");
        ajuda.setTextColor(Color.WHITE);
        ajuda.setTextSize(22);
        ajuda.setGravity(Gravity.CENTER);
        ajuda.setBackgroundColor(0x33FFFFFF);
        ajuda.setWidth(dp(46));
        ajuda.setHeight(dp(46));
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

    /** Explica a diferença entre as duas formas de login. */
    private void explicar() {
        new AlertDialog.Builder(this)
            .setTitle("Qual escolher?")
            .setMessage(
                "Entrar com Google\n" +
                "Melhor forma de usar estando FORA de casa. Vê as câmeras por qualquer lugar, pela internet (stream).\n\n" +
                "Conexão direta (rede local)\n" +
                "Usa a conexão local pelo IP. Boa pra usar DENTRO de casa, na mesma rede do computador — não gasta internet de fora.\n\n" +
                "Dica: mesmo entrando com Google, quando o aparelho está na mesma rede da câmera o app usa a conexão local sozinho (não gasta internet de fora).")
            .setPositiveButton("Entendi", null)
            .show();
    }

    @Override
    protected void onResume() {
        super.onResume();
        // voltou do navegador já logado? segue direto pras câmeras
        if (new Store(this).logado()) {
            startActivity(new Intent(this, MainActivity.class));
            finish();
        }
    }

    private int dp(int v) {
        return (int) (v * getResources().getDisplayMetrics().density);
    }
}
