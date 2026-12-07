package io.github.zombi3slayz.qdisplay;

import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.net.ConnectivityManager;
import android.net.NetworkCapabilities;
import android.net.wifi.WifiManager;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Looper;
import java.io.File;
import java.io.FileOutputStream;
import java.io.FileWriter;
import java.io.PrintWriter;
import java.io.RandomAccessFile;
import java.io.StringWriter;
import java.text.SimpleDateFormat;
import java.util.ArrayDeque;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Team link (contract v1). Off by default. Writes only app-level state to
 *   getExternalFilesDir(null)/teamlink/{status.json,events.log,crash.txt}
 * Nothing is sent over the network by the app; a PC tool reads the files with adb.
 * Never includes: camera/passthrough, account info, other apps' names/content, serial numbers.
 */
final class TeamLink {
    static final String ACTION_SNAPSHOT = "io.github.zombi3slayz.qdisplay.TEAMLINK_SNAPSHOT";
    static final String ACTION_ON = "io.github.zombi3slayz.qdisplay.TEAMLINK_ON";
    static final String ACTION_OFF = "io.github.zombi3slayz.qdisplay.TEAMLINK_OFF";
    private static final long PERIOD_MS = 2000;
    private static final long EVENTS_MAX = 1024 * 1024;

    interface Listener { void onTeamLinkChanged(boolean on); }

    private static Context app;
    private static volatile boolean on;
    private static HandlerThread thread;
    private static Handler bg;
    private static final ArrayDeque<JSONObject> INPUTS = new ArrayDeque<>();
    private static final ArrayDeque<JSONObject> ERRORS = new ArrayDeque<>();
    private static final java.util.List<Listener> LISTENERS = new java.util.concurrent.CopyOnWriteArrayList<>();
    static volatile String screen = "(none)";
    static volatile String focused = "";
    private static final Runnable LOOP = new Runnable() { public void run() { if (!on) return; writeStatus(); bg.postDelayed(this, PERIOD_MS); } };

    static synchronized void init(Context c) {
        if (app != null) return;
        app = c.getApplicationContext();
        thread = new HandlerThread("teamlink"); thread.start();
        bg = new Handler(thread.getLooper());
        on = app.getSharedPreferences("qdisplay_teamlink", Context.MODE_PRIVATE).getBoolean("on", false);
        if (on) { bg.post(LOOP); L.i("team link resumed (was on)"); }
        final Thread.UncaughtExceptionHandler prev = Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler((t, e) -> {
            try { writeCrash(t, e); } catch (Throwable ignored) { }
            if (prev != null) prev.uncaughtException(t, e);
        });
    }

    static boolean isOn() { return on; }
    static void addListener(Listener l) { LISTENERS.add(l); }
    static void removeListener(Listener l) { LISTENERS.remove(l); }

    /** Turn continuous sharing on/off. `how` = "in-app" or "broadcast". */
    static synchronized void setEnabled(Context c, boolean enable, String how) {
        init(c);
        if (enable == on) return;
        on = enable;
        app.getSharedPreferences("qdisplay_teamlink", Context.MODE_PRIVATE).edit().putBoolean("on", enable).apply();
        L.i("team link " + (enable ? "ON" : "OFF") + " (" + how + ")");
        bg.removeCallbacks(LOOP);
        if (enable) bg.post(LOOP); else bg.post(TeamLink::writeStatus); // final status shows team_link_on=false
        for (Listener l : LISTENERS) l.onTeamLinkChanged(enable);
    }

    /** One-shot snapshot (broadcast TEAMLINK_SNAPSHOT). Works with the toggle off; does not start continuous logging. */
    static void snapshotNow(Context c) { init(c); writeStatus(); }

    // ---- recording (in-memory only until a snapshot/continuous write) ----
    static void input(String source, String device, String keyOrGesture, String action) {
        JSONObject o = new JSONObject();
        try { o.put("ts", iso(System.currentTimeMillis())); o.put("source", source); o.put("device_name", device == null ? "" : device);
            o.put("keycode_or_gesture", keyOrGesture); o.put("action", action); } catch (Exception ignored) { }
        synchronized (INPUTS) { INPUTS.addLast(o); while (INPUTS.size() > 50) INPUTS.removeFirst(); }
        event("input " + source + " " + keyOrGesture + " -> " + action);
    }

    static void error(String where, Throwable t) {
        JSONObject o = new JSONObject();
        try { o.put("ts", iso(System.currentTimeMillis())); o.put("where", clip(where, 160));
            if (t != null) { o.put("type", t.getClass().getName()); o.put("message", clip(String.valueOf(t.getMessage()), 200)); } } catch (Exception ignored) { }
        synchronized (ERRORS) { ERRORS.addLast(o); while (ERRORS.size() > 20) ERRORS.removeFirst(); }
    }

    /** Append to events.log, only while continuous sharing is on. */
    static void event(String msg) {
        if (!on || app == null) return;
        final String line = iso(System.currentTimeMillis()) + "  " + msg + "\n";
        bg.post(() -> {
            try {
                File f = new File(dir(), "events.log");
                if (f.length() > EVENTS_MAX) trim(f);
                FileWriter w = new FileWriter(f, true); w.write(line); w.close();
            } catch (Exception ignored) { }
        });
    }

    // ---- files ----
    static File dir() {
        File base = app.getExternalFilesDir(null);
        File d = new File(base == null ? app.getFilesDir() : base, "teamlink");
        if (!d.isDirectory()) d.mkdirs();
        return d;
    }

    private static void trim(File f) throws Exception {
        long keep = EVENTS_MAX / 2;
        byte[] tail = new byte[(int) keep];
        try (RandomAccessFile r = new RandomAccessFile(f, "r")) { r.seek(r.length() - keep); r.readFully(tail); }
        int start = 0; while (start < tail.length && tail[start] != '\n') start++;
        start = Math.min(start + 1, tail.length);
        try (FileOutputStream o = new FileOutputStream(f, false)) { o.write(tail, start, tail.length - start); }
    }

    private static synchronized void writeStatus() {
        if (app == null) return;
        try {
            byte[] data = status().toString(2).getBytes("UTF-8");
            File d = dir(); File tmp = new File(d, "status.json.tmp");
            try (FileOutputStream o = new FileOutputStream(tmp)) { o.write(data); }
            if (!tmp.renameTo(new File(d, "status.json"))) { try (FileOutputStream o = new FileOutputStream(new File(d, "status.json"))) { o.write(data); } }
        } catch (Throwable t) { Throwable x = t; android.util.Log.w("QDisplay", "teamlink status write failed", x); }
    }

    private static void writeCrash(Thread t, Throwable e) throws Exception {
        if (app == null) return;
        StringWriter sw = new StringWriter(); e.printStackTrace(new PrintWriter(sw));
        String s = "ts: " + iso(System.currentTimeMillis()) + "\napp_version: " + BuildInfo.VERSION + "\ndevice: " + Build.MODEL + " / " + Build.DISPLAY
                + "\nscreen: " + screen + "\nthread: " + t.getName() + "\n\n" + sw;
        try (FileOutputStream o = new FileOutputStream(new File(dir(), "crash.txt"), false)) { o.write(s.getBytes("UTF-8")); }
    }

    // ---- JSON ----
    static JSONObject status() throws Exception {
        JSONObject o = new JSONObject();
        o.put("schema", 1);
        o.put("ts", iso(System.currentTimeMillis()));
        o.put("app_version", BuildInfo.VERSION);
        o.put("team_link_on", on);
        JSONObject dev = new JSONObject();
        dev.put("model", Build.MODEL);
        dev.put("os_build", Build.DISPLAY);
        dev.put("android", Build.VERSION.RELEASE);
        Intent bi = app.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        int pct = -1; boolean chg = false;
        if (bi != null) {
            int lvl = bi.getIntExtra(BatteryManager.EXTRA_LEVEL, -1), sc = bi.getIntExtra(BatteryManager.EXTRA_SCALE, 100);
            pct = sc > 0 ? lvl * 100 / sc : lvl;
            int st = bi.getIntExtra(BatteryManager.EXTRA_STATUS, -1);
            chg = st == BatteryManager.BATTERY_STATUS_CHARGING || st == BatteryManager.BATTERY_STATUS_FULL;
        }
        dev.put("battery_percent", pct); dev.put("charging", chg); dev.put("wifi", wifi());
        o.put("device", dev);
        o.put("screen", screen);
        o.put("focused_element", focused);
        o.put("theme", Prefs.get(app, "display.theme") + " (" + Ui.themeKey(app) + ")");
        JSONObject in = new JSONObject();
        in.put("active_source", InputInfo.contractSource());
        in.put("active_device_name", InputInfo.activeDevice);
        in.put("active_source_detail", InputInfo.active);
        JSONArray pads = new JSONArray(); for (String n : InputInfo.gamepads()) pads.put(n);
        in.put("connected_gamepads", pads);
        o.put("input", in);
        JSONArray li = new JSONArray(); synchronized (INPUTS) { for (JSONObject j : INPUTS) li.put(j); }
        o.put("last_inputs", li);
        JSONObject st = new JSONObject();
        for (Prefs.Def d : Prefs.DEFS) st.put(d.key, Prefs.get(app, d.key));
        st.put("favorites_count", Prefs.list(app, "favorites").size());
        st.put("hidden_count", Prefs.list(app, "hidden").size());
        o.put("settings", st);
        JSONArray er = new JSONArray(); synchronized (ERRORS) { for (JSONObject j : ERRORS) er.put(j); }
        o.put("errors", er);
        return o;
    }

    private static String wifi() {
        try {
            ConnectivityManager cm = (ConnectivityManager) app.getSystemService(Context.CONNECTIVITY_SERVICE);
            NetworkCapabilities caps = cm.getNetworkCapabilities(cm.getActiveNetwork());
            if (caps != null && caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) return "connected";
            WifiManager wm = (WifiManager) app.getSystemService(Context.WIFI_SERVICE);
            return wm != null && wm.isWifiEnabled() ? "on_no_network" : "off";
        } catch (Exception e) { return "unknown"; }
    }

    static String iso(long t) {
        SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", Locale.US);
        f.setTimeZone(TimeZone.getTimeZone("UTC"));
        return f.format(new Date(t));
    }
    private static String clip(String s, int n) { return s.length() <= n ? s : s.substring(0, n); }
}
