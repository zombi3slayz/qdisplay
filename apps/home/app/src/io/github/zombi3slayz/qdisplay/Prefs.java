package io.github.zombi3slayz.qdisplay;

import android.content.Context;
import android.content.SharedPreferences;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import org.json.JSONObject;

/** All persisted settings. Definitions drive the Settings UI, export/import and reset. */
final class Prefs {
    static final int LIVE = 0, PARTIAL = 1, PLACEHOLDER = 2;
    static final String FILE = "qdisplay";

    static final class Def {
        final String key, section, label, help; final String[] options; final String def; final int status;
        Def(String section, String key, String label, int status, String def, String help, String... options) {
            this.section = section; this.key = key; this.label = label; this.status = status;
            this.def = def; this.help = help; this.options = options;
        }
        boolean isBool() { return options.length == 2 && options[0].equals("Off") && options[1].equals("On"); }
    }

    static final String[] ONOFF = {"Off", "On"};
    static final List<Def> DEFS = new ArrayList<>();
    private static void d(String s, String k, String l, int st, String def, String help, String... o) { DEFS.add(new Def(s, k, l, st, def, help, o)); }

    static {
        // Display
        d("Monitor", "monitor.source", "Monitor source", PLACEHOLDER, "PC wireless", "Wired is the USB stream (adb reverse) to the Monitor app, which works on Quest 2. HDMI Link is a separate optional hand-off on the HDMI Link tile.", "PC wireless", "PC wired (USB)", "Ask each time");
        d("Monitor", "display.screen_size", "Virtual screen size", PLACEHOLDER, "Large", "Saved for the future display engine. Quest controls 2D panel size today.", "Small", "Medium", "Large", "Huge", "Cinema");
        d("Monitor", "display.distance", "Screen distance", PLACEHOLDER, "1.5 m", "Saved for the future display engine.", "0.8 m", "1.0 m", "1.5 m", "2.0 m", "3.0 m");
        d("Monitor", "display.curvature", "Screen curvature", PLACEHOLDER, "Flat", "Saved for the future display engine.", "Flat", "Slight", "Medium", "Strong");
        d("Display", "display.brightness", "Brightness (this app)", PARTIAL, "100%", "Applied to this app's window only. Quest may ignore it.", "30%", "50%", "70%", "85%", "100%");
        d("Display", "display.theme", "Theme", LIVE, "Dark", "Colors of Home and Settings.", "Dark", "Midnight", "Light", "High contrast");
        d("Display", "display.accent", "Accent color", LIVE, "Blue", "Focus highlight and badges.", "Blue", "Teal", "Green", "Orange", "Pink", "Purple", "Yellow");
        d("Display", "display.ui_scale", "Text & UI scale", LIVE, "100%", "Bigger is easier to read in the headset.", "90%", "100%", "115%", "130%", "150%");
        // Input
        d("Input", "input.focus_style", "Focus highlight style", LIVE, "Border + glow", "How the selected item is shown.", "Border + glow", "Border", "Fill");
        d("Input", "input.focus_zoom", "Zoom focused item", LIVE, "On", "Slightly enlarges the selected tile.", ONOFF);
        d("Input", "input.remember_focus", "Remember last selected app", LIVE, "On", "Return to the last app you selected on Home.", ONOFF);
        d("Input", "input.long_press_menu", "Long-press opens app options", LIVE, "On", "Hold Enter/Select or long-click with the mouse.", ONOFF);
        d("Input", "input.remap_enabled", "Use key remapping", LIVE, "On", "Turn off to bypass the remap table everywhere.", ONOFF);
        d("Input", "input.mouse_speed", "Mouse pointer speed", PLACEHOLDER, "Normal", "Apps cannot change the system pointer speed. Saved for later.", "Slow", "Normal", "Fast", "Very fast");
        // Home layout
        d("Home layout", "home.columns", "Grid columns", LIVE, "6", "", "4", "5", "6", "7", "8");
        d("Home layout", "home.sort", "Sort apps", LIVE, "Name A-Z", "", "Name A-Z", "Name Z-A", "Recently used", "Most used", "VR first", "2D first");
        d("Home layout", "home.filter", "Default filter", LIVE, "All", "", "All", "VR", "2D");
        d("Home layout", "home.icon_size", "Icon size", LIVE, "Medium", "", "Small", "Medium", "Large");
        d("Home layout", "home.show_labels", "Show app names", LIVE, "On", "", ONOFF);
        d("Home layout", "home.show_tiles", "Show quick tiles", LIVE, "On", "", ONOFF);
        d("Home layout", "home.show_favorites", "Show favorites row", LIVE, "On", "", ONOFF);
        d("Home layout", "home.show_system", "Show system apps", LIVE, "On", "", ONOFF);
        d("Home layout", "home.clock_24h", "24-hour clock", LIVE, "Off", "", ONOFF);
        d("Home layout", "home.clock_seconds", "Show seconds", LIVE, "Off", "", ONOFF);
        d("Home layout", "home.wallpaper", "Wallpaper", LIVE, "Theme", "Background colors (image wallpapers later).", "Theme", "Deep blue", "Graphite", "Forest", "Sunset", "Black");
        // Startup
        d("Startup", "startup.mode", "Default mode on open", LIVE, "Home", "Monitor mode is a preview screen for now.", "Home", "Monitor mode", "Last used");
        d("Startup", "startup.auto_when", "Auto-launch app", LIVE, "Never", "Opens the chosen app with a cancel countdown. Never repeats within 60 s.", "Never", "Every time Home opens", "First open after boot");
        d("Startup", "startup.auto_delay", "Auto-launch countdown", LIVE, "5 s", "", "3 s", "5 s", "10 s");
        // Connections
        d("Connections", "conn.stream", "Preferred PC streaming app", LIVE, "Auto", "Auto = first installed of ALVR, Virtual Desktop.", "Auto", "ALVR", "Virtual Desktop", "Air Link / Quest Link", "Custom app");
        d("Connections", "conn.capture", "Wired capture app", LIVE, "Meta HDMI Link", "Meta blocks UVC capture for other apps; HDMI Link is the working option.", "Meta HDMI Link", "Custom app");
        d("Connections", "conn.companion", "PC companion link", PLACEHOLDER, "USB (ADB)", "Windows + Linux companion not built yet.", "Off", "USB (ADB)", "Wi-Fi (ADB)");
        d("Connections", "conn.display_pref", "Preferred display source", PLACEHOLDER, "Wireless", "Used by Monitor mode later.", "Wireless", "Wired", "Ask");
        // Controllers
        d("Controllers", "pad.stick_nav", "Joystick / thumbstick moves focus", LIVE, "On", "Left stick and D-pad hat move the selection.", ONOFF);
        d("Controllers", "pad.stick_deadzone", "Stick dead zone", LIVE, "50%", "How far to push before it counts.", "30%", "40%", "50%", "60%", "70%");
        d("Controllers", "pad.repeat", "Stick repeat speed", LIVE, "Normal", "", "Slow", "Normal", "Fast");
        d("Controllers", "pad.shoulder_tabs", "L1 / R1 switch tabs", LIVE, "On", "Bumpers change filter on Home and section in Settings.", ONOFF);
        // Developer
        d("Developer", "dev.verbose", "Verbose logging", LIVE, "Off", "Logs every key press and focus change.", ONOFF);
    }

    static SharedPreferences sp(Context c) { return c.getSharedPreferences(FILE, Context.MODE_PRIVATE); }

    static Def def(String key) { for (Def d : DEFS) if (d.key.equals(key)) return d; return null; }

    static String get(Context c, String key) {
        Def d = def(key);
        String v = sp(c).getString(key, d == null ? "" : d.def);
        if (d != null) { for (String o : d.options) if (o.equals(v)) return v; return d.def; }
        return v;
    }
    static int index(Context c, String key) {
        Def d = def(key); String v = get(c, key);
        for (int i = 0; i < d.options.length; i++) if (d.options[i].equals(v)) return i;
        return 0;
    }
    static boolean on(Context c, String key) { return "On".equals(get(c, key)); }
    static int pct(Context c, String key) { try { return Integer.parseInt(get(c, key).replace("%", "").trim()); } catch (Exception e) { return 100; } }

    static void set(Context c, String key, String value) {
        SharedPreferences p = sp(c);
        p.edit().putString(key, value).putInt("rev", p.getInt("rev", 0) + 1).apply();
        L.i("setting " + key + " = " + value);
    }
    /** Internal state (favorites, usage, focus...) that should not force UI rebuilds. */
    static String str(Context c, String key, String def) { return sp(c).getString(key, def); }
    static void putQuiet(Context c, String key, String value) { sp(c).edit().putString(key, value).apply(); }
    static void putRev(Context c, String key, String value) { set(c, key, value); }
    static int rev(Context c) { return sp(c).getInt("rev", 0); }

    static List<String> list(Context c, String key) {
        List<String> out = new ArrayList<>();
        for (String s : str(c, key, "").split("\\|")) if (!s.isEmpty()) out.add(s);
        return out;
    }
    static void putList(Context c, String key, List<String> l) { putRev(c, key, android.text.TextUtils.join("|", l)); }

    static JSONObject export(Context c) throws Exception {
        JSONObject o = new JSONObject();
        o.put("_format", "qdisplay-settings");
        o.put("_appVersion", BuildInfo.VERSION);
        for (Map.Entry<String, ?> e : sp(c).getAll().entrySet()) if (!e.getKey().equals("rev") && !e.getKey().equals(DevOptions.KEY)) o.put(e.getKey(), e.getValue());
        return o;
    }
    static int importJson(Context c, JSONObject o) {
        if (!"qdisplay-settings".equals(o.optString("_format"))) throw new IllegalArgumentException("Not a QDisplay settings file");
        SharedPreferences.Editor ed = sp(c).edit(); int n = 0;
        for (Iterator<String> it = o.keys(); it.hasNext(); ) {
            String k = it.next(); if (k.startsWith("_") || k.equals("rev") || k.equals(DevOptions.KEY)) continue;
            Object v = o.opt(k);
            if (v instanceof Boolean) ed.putBoolean(k, (Boolean) v);
            else if (v instanceof Integer) ed.putInt(k, (Integer) v);
            else if (v instanceof Long) ed.putLong(k, (Long) v);
            else ed.putString(k, String.valueOf(v));
            n++;
        }
        ed.putInt("rev", sp(c).getInt("rev", 0) + 1).apply();
        KeyMap.invalidate();
        return n;
    }
    static void reset(Context c) {
        int r = rev(c);
        sp(c).edit().clear().putInt("rev", r + 1).apply();
        KeyMap.invalidate();
        L.i("settings reset to defaults");
    }
}
