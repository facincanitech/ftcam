package br.com.facincanitech.ftcamtv;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.provider.Settings;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

/** Ajustes do app: conta, versão e (na TV box) abrir ao ligar. Não tem endereço: vem da conta. */
public class SettingsActivity extends Activity {

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        Store store = new Store(this);

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(0xFF0B1118);
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(dp(32), dp(28), dp(32), dp(28));
        scroll.addView(col);
        setContentView(scroll);

        col.addView(text(BuildConfig.CELULAR ? "FTCam — ajustes" : "FTCam TV — ajustes", 26, true));

        col.addView(text("Conta", 18, true));
        String email = Conta.email(this);
        col.addView(text(email.isEmpty() ? "Conectado com a conta Google." : "Conectado como " + email, 14, false));
        Button primeiro = button("Sair da conta", v -> {
            store.sairConta();
            Toast.makeText(this, "Desconectado da conta", Toast.LENGTH_SHORT).show();
            startActivity(new Intent(this, LoginActivity.class).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TASK
                    | Intent.FLAG_ACTIVITY_NEW_TASK));
            finish();
        });
        col.addView(primeiro);

        col.addView(text("Versão do app", 18, true));
        col.addView(text("App " + BuildConfig.APK_VERSAO + " (pacote " + BuildConfig.VERSION_NAME + ")", 14, false));
        col.addView(button("Procurar versão nova", v -> Atualizacao.conferir(this, true)));

        if (!BuildConfig.CELULAR) {
            col.addView(text("Ao ligar a TV box", 18, true));
            CheckBox boot = new CheckBox(this);
            boot.setText("Abrir as câmeras sozinho quando a TV box ligar");
            boot.setTextColor(Color.WHITE);
            boot.setTextSize(16);
            boot.setChecked(store.abrirAoLigar());
            boot.setOnCheckedChangeListener((v, on) -> store.setAbrirAoLigar(on));
            col.addView(boot);
            col.addView(text("Algumas TV box com Android 10+ só deixam abrir sozinho com a permissão abaixo.", 13, false));
            col.addView(button("Dar permissão pra abrir sozinho", v -> pedirSobreposicao()));
        }

        col.addView(button("✓ Voltar pras câmeras", v -> finish()));
        primeiro.requestFocus();
    }

    private void pedirSobreposicao() {
        try {
            startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + getPackageName())));
        } catch (Exception e) {
            Toast.makeText(this, "Esta TV box não tem essa tela (normalmente já abre sozinho).", Toast.LENGTH_LONG).show();
        }
    }

    private TextView text(String s, int sp, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(bold ? Color.WHITE : 0xFF9CA3AF);
        if (bold) t.setTypeface(t.getTypeface(), android.graphics.Typeface.BOLD);
        t.setPadding(0, dp(bold ? 18 : 4), 0, dp(6));
        return t;
    }

    private Button button(String s, View.OnClickListener l) {
        Button b = new Button(this);
        b.setText(s);
        b.setAllCaps(false);
        b.setTextColor(Color.WHITE);
        b.setTextSize(16);
        b.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
        b.setBackgroundResource(R.drawable.btn_bg);
        b.setPadding(dp(18), dp(12), dp(18), dp(12));
        b.setFocusable(true);
        b.setOnClickListener(l);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2);
        lp.setMargins(0, dp(6), dp(10), dp(6));
        b.setLayoutParams(lp);
        return b;
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }
}
