package io.github.zombi3slayz.qdisplay;

import android.content.Intent;
import android.os.Bundle;
import android.view.Gravity;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/**
 * Placeholder shown only when the Monitor APK is not installed. Home launches this
 * activity by class; it no longer exports an implicit MONITOR filter.
 * Install the Monitor APK (io.github.zombi3slayz.qdisplay.monitor) to use the real receiver. Wired means the USB stream, not HDMI Link.
 */
public class MonitorActivity extends BaseActivity {
    static final String ACTION = "io.github.zombi3slayz.qdisplay.MONITOR";

    private android.view.View screenView;
    @Override protected String tutorialScreen() { return Tutorial.MONITOR; }
    @Override protected android.view.View tutorialTarget(String id) { return id.equals("monitor.screen") ? screenView : null; }

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        Prefs.putQuiet(this, "last_mode", "monitor");
        L.i("monitor mode opened, source=" + Prefs.get(this, "monitor.source") + " extras=" + getIntent().getExtras());
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad = Ui.dp(this, 32); root.setPadding(pad, pad, pad, pad);
        root.addView(Ui.bold(Ui.text(this, "Monitor mode", Ui.type(this, "titleSp", 26) + 4, pal.text)));
        root.addView(Ui.text(this, "Preview – the streaming/capture engine is being built by the Monitor module.", 15, pal.warn));

        // Virtual screen preview sized from the saved setting.
        String size = Prefs.get(this, "display.screen_size");
        float frac = size.equals("Small") ? .45f : size.equals("Medium") ? .6f : size.equals("Large") ? .75f : .9f;
        FrameLayout screenWrap = new FrameLayout(this);
        TextView screen = Ui.text(this, "No source connected\n\nSource: " + Prefs.get(this, "monitor.source")
                + "   Size: " + size + "   Distance: " + Prefs.get(this, "display.distance")
                + "   Curvature: " + Prefs.get(this, "display.curvature"), 17, pal.sub);
        screen.setGravity(Gravity.CENTER);
        screen.setBackground(Ui.rect(this, 0xFF000000, pal.accent, 2));
        int w = (int) (getResources().getDisplayMetrics().widthPixels * frac);
        FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams(w, w * 9 / 16, Gravity.CENTER_HORIZONTAL);
        screenWrap.addView(screen, lp); screenView = screen;
        LinearLayout.LayoutParams wl = new LinearLayout.LayoutParams(-1, -2); wl.topMargin = Ui.dp(this, 16);
        root.addView(screenWrap, wl);

        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL); row.setGravity(Gravity.CENTER_HORIZONTAL);
        String sp = Shortcuts.streamingPkg(this), cp = Shortcuts.capturePkg(this);
        TextView first = btn(row, "📡  PC wireless\n" + (sp == null ? "no app installed" : AppRepo.label(this, sp)), () -> Shortcuts.launchStreaming(this));
        btn(row, "🔌  Wired HDMI\n" + (cp == null ? "HDMI Link not installed" : AppRepo.label(this, cp)), () -> Shortcuts.launchCapture(this));
        btn(row, "⚙  Monitor settings\nsize, distance, source", () -> startActivity(new Intent(this, SettingsActivity.class).putExtra("section", "Monitor")));
        btn(row, "⌂  Back to Home", this::finish);
        LinearLayout.LayoutParams rl = new LinearLayout.LayoutParams(-1, -2); rl.topMargin = Ui.dp(this, 20);
        root.addView(row, rl);
        ScrollView sv = new ScrollView(this); sv.addView(root);
        setContentView(sv);
        first.requestFocus();
    }

    private TextView btn(LinearLayout row, String s, Runnable r) {
        TextView t = Ui.target(this, pal, Ui.text(this, s, 17, pal.text));
        t.setGravity(Gravity.CENTER);
        t.setPadding(Ui.dp(this, 18), Ui.dp(this, 14), Ui.dp(this, 18), Ui.dp(this, 14));
        t.setOnClickListener(v -> r.run());
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, -2, 1); lp.setMargins(Ui.dp(this, 8), 0, Ui.dp(this, 8), 0);
        row.addView(t, lp);
        return t;
    }
}
