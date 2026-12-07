package io.github.zombi3slayz.qdisplay;

import android.content.Context;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.StateListDrawable;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.widget.TextView;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import org.json.JSONArray;
import org.json.JSONObject;

/** Styling helpers. All colors/sizes come from assets/theme_tokens.json (or an override file). */
final class Ui {
    static final class Palette {
        int bg, bg2, surface, surfaceFocus, text, sub, border, warn, ok, danger, accent;
        boolean light;
    }

    private static JSONObject tokens;

    static synchronized JSONObject tokens(Context c) {
        if (tokens != null) return tokens;
        try {
            File ext = c.getExternalFilesDir(null);
            File override = ext == null ? null : new File(ext, "theme_tokens.json");
            InputStream in = (override != null && override.isFile()) ? new FileInputStream(override) : c.getAssets().open("theme_tokens.json");
            byte[] buf = new byte[in.available() + 1]; int n, off = 0;
            java.io.ByteArrayOutputStream bos = new java.io.ByteArrayOutputStream();
            while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
            in.close();
            tokens = new JSONObject(bos.toString("UTF-8"));
            if (override != null && override.isFile()) L.i("theme tokens loaded from override " + override);
        } catch (Exception e) {
            L.w("theme tokens failed, using built-in: " + e);
            tokens = new JSONObject();
        }
        return tokens;
    }
    static synchronized void reloadTokens() { tokens = null; }

    private static int col(JSONObject o, String k, String def) {
        try { return Color.parseColor(o == null ? def : o.optString(k, def)); } catch (Exception e) { return Color.parseColor(def); }
    }

    static String themeKey(Context c) {
        switch (Prefs.get(c, "display.theme")) {
            case "Light": return "light";
            case "Midnight": return "midnight";
            case "High contrast": return "contrast";
            case "Follow system":
                int m = c.getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK;
                return m == Configuration.UI_MODE_NIGHT_NO ? "light" : "dark";
            default: return "dark";
        }
    }

    static Palette pal(Context c) {
        JSONObject t = tokens(c);
        String key = themeKey(c);
        JSONObject th = t.optJSONObject("themes") == null ? null : t.optJSONObject("themes").optJSONObject(key);
        Palette p = new Palette();
        p.light = key.equals("light");
        p.bg = col(th, "bg", p.light ? "#EEF1F6" : "#10131A");
        p.bg2 = col(th, "bg2", p.light ? "#DCE3EE" : "#1A2030");
        p.surface = col(th, "surface", p.light ? "#FFFFFF" : "#1E2430");
        p.surfaceFocus = col(th, "surfaceFocus", p.light ? "#E3ECFA" : "#2C3648");
        p.text = col(th, "text", p.light ? "#141A24" : "#F2F5FA");
        p.sub = col(th, "subtext", p.light ? "#4E5A6B" : "#A8B2C2");
        p.border = col(th, "border", "#33405A");
        p.warn = col(th, "warn", "#FFB74D");
        p.ok = col(th, "ok", "#7BD88F");
        p.danger = col(th, "danger", "#FF6B6B");
        p.accent = col(t.optJSONObject("accents"), Prefs.get(c, "display.accent"), "#4C8DFF");
        return p;
    }

    static int shape(Context c, String k, int def) { JSONObject s = tokens(c).optJSONObject("shape"); return s == null ? def : s.optInt(k, def); }
    static float type(Context c, String k, float def) { JSONObject s = tokens(c).optJSONObject("type"); return s == null ? def : (float) s.optDouble(k, def); }

    static float scale(Context c) { return Prefs.pct(c, "display.ui_scale") / 100f; }
    static int dp(Context c, float v) { return Math.round(v * c.getResources().getDisplayMetrics().density * scale(c)); }

    static TextView text(Context c, String s, float sp, int color) {
        TextView t = new TextView(c);
        t.setText(s); t.setTextColor(color);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp * scale(c));
        return t;
    }
    static TextView bold(TextView t) { t.setTypeface(Typeface.DEFAULT_BOLD); return t; }

    static GradientDrawable rect(Context c, int fill, int stroke, int strokeDp) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fill); g.setCornerRadius(dp(c, shape(c, "radiusDp", 16)));
        if (strokeDp > 0) g.setStroke(dp(c, strokeDp), stroke);
        return g;
    }

    /** Background with a clearly visible focus / hover / pressed state. */
    static Drawable focusBg(Context c, Palette p) {
        String style = Prefs.get(c, "input.focus_style");
        int sw = shape(c, "focusStrokeDp", 3);
        Drawable focused;
        if (style.equals("Fill")) focused = rect(c, p.accent, p.accent, 0);
        else if (style.equals("Border")) focused = rect(c, p.surface, p.accent, sw);
        else focused = rect(c, p.surfaceFocus, p.accent, sw + 1);
        StateListDrawable s = new StateListDrawable();
        s.addState(new int[]{android.R.attr.state_pressed}, rect(c, p.accent, p.accent, 0));
        s.addState(new int[]{android.R.attr.state_focused}, focused);
        s.addState(new int[]{android.R.attr.state_hovered}, rect(c, p.surfaceFocus, p.accent, 1));
        s.addState(new int[]{}, rect(c, p.surface, p.border, 1));
        return s;
    }

    /** Make a view a focusable, clickable, highlighted target (keyboard, D-pad, gamepad, mouse, hand, controller). */
    static <V extends View> V target(Context c, Palette p, V v) {
        v.setFocusable(true); v.setClickable(true);
        v.setBackground(focusBg(c, p));
        v.setMinimumHeight(dp(c, Math.min(shape(c, "minTargetDp", 72), 56)));
        final boolean zoom = Prefs.on(c, "input.focus_zoom");
        final boolean fill = Prefs.get(c, "input.focus_style").equals("Fill");
        final boolean verbose = Prefs.on(c, "dev.verbose");
        v.setOnFocusChangeListener((view, has) -> {
            if (zoom) view.animate().scaleX(has ? 1.06f : 1f).scaleY(has ? 1.06f : 1f).setDuration(110).start();
            if (has) view.setElevation(dp(c, 6)); else view.setElevation(0);
            if (fill) tintTexts(view, has ? Color.WHITE : -1, p);
            if (has && verbose) L.i("focus " + view.getContentDescription());
        });
        v.setOnHoverListener((view, ev) -> false);
        return v;
    }

    private static void tintTexts(View v, int color, Palette p) {
        if (v instanceof TextView) {
            Object orig = v.getTag(R_TAG);
            if (orig == null) { orig = ((TextView) v).getCurrentTextColor(); v.setTag(R_TAG, orig); }
            ((TextView) v).setTextColor(color == -1 ? (Integer) orig : color);
        } else if (v instanceof android.view.ViewGroup) {
            android.view.ViewGroup g = (android.view.ViewGroup) v;
            for (int i = 0; i < g.getChildCount(); i++) tintTexts(g.getChildAt(i), color, p);
        }
    }
    static final int R_TAG = 0x7f0f0001;

    static Drawable wallpaper(Context c, Palette p) {
        String w = Prefs.get(c, "home.wallpaper");
        JSONObject wp = tokens(c).optJSONObject("wallpapers");
        JSONArray a = wp == null ? null : wp.optJSONArray(w);
        if (w.equals("Theme") || a == null) {
            return new GradientDrawable(GradientDrawable.Orientation.TL_BR, new int[]{p.bg, p.bg2});
        }
        int[] cols = new int[a.length()];
        for (int i = 0; i < cols.length; i++) cols[i] = Color.parseColor(a.optString(i, "#000000"));
        if (cols.length == 1) return new ColorDrawable(cols[0]);
        return new GradientDrawable(GradientDrawable.Orientation.TL_BR, cols);
    }

    static TextView chip(Context c, Palette p, String s) {
        TextView t = text(c, s, 15, p.text);
        t.setBackground(rect(c, p.surface, p.border, 1));
        t.setPadding(dp(c, 12), dp(c, 6), dp(c, 12), dp(c, 6));
        t.setGravity(Gravity.CENTER);
        return t;
    }
}
