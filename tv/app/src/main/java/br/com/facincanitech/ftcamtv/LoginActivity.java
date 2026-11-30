package br.com.facincanitech.ftcamtv;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.Gravity;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

/** Entrada do app no celular: entrar com a conta Google (via navegador) pra ver as câmeras de qualquer lugar. */
public class LoginActivity extends Activity {

    // o Supabase cuida do Google e devolve pro app em ftcam://login (precisa estar nos Redirect URLs do Supabase)
    static final String AUTH_URL =
        "https://xiomzdbvlubzygqevupc.supabase.co/auth/v1/authorize?provider=google&redirect_to=ftcam://login";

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
        s.setText("Entre pra ver suas câmeras de qualquer lugar.");
        s.setTextColor(0xFF9FB0C3);
        s.setTextSize(15);
        s.setGravity(Gravity.CENTER);
        s.setPadding(0, dp(10), 0, dp(34));
        col.addView(s);

        Button g = new Button(this);
        g.setText("Entrar com Google");
        g.setAllCaps(false);
        g.setTextSize(17);
        g.setOnClickListener(v -> startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(AUTH_URL))));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        col.addView(g, lp);

        TextView skip = new TextView(this);
        skip.setText("Usar só na rede de casa");
        skip.setTextColor(0xFF3FA9F5);
        skip.setTextSize(15);
        skip.setGravity(Gravity.CENTER);
        skip.setPadding(0, dp(26), 0, 0);
        skip.setOnClickListener(v -> {
            store.setPulouLogin(true);
            startActivity(new Intent(this, MainActivity.class));
            finish();
        });
        col.addView(skip);

        setContentView(col);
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
