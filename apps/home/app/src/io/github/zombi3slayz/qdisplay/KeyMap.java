package io.github.zombi3slayz.qdisplay;

import android.content.Context;
import android.view.KeyEvent;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.Map;
import org.json.JSONObject;

/** Key remapping: physical key code -> action. Stored as JSON in prefs key "keymap". */
final class KeyMap {
    static final String[] ACTIONS = {"UP", "DOWN", "LEFT", "RIGHT", "SELECT", "BACK", "HOME_SCREEN", "SETTINGS",
            "APP_MENU", "MONITOR", "STREAM", "KEY_TEST", "PREV_TAB", "NEXT_TAB", "IGNORE"};
    static final String[] ACTION_HELP = {"Move up", "Move down", "Move left", "Move right", "Select / OK", "Back",
            "Go to Home", "Open QDisplay settings", "App options menu", "Monitor mode", "Start PC streaming",
            "Open input test", "Previous tab", "Next tab", "Do nothing (block key)"};
    private static Map<Integer, String> cache;

    static Map<Integer, String> defaults() {
        Map<Integer, String> m = new LinkedHashMap<>();
        m.put(KeyEvent.KEYCODE_MENU, "APP_MENU");
        m.put(KeyEvent.KEYCODE_ESCAPE, "BACK");
        m.put(KeyEvent.KEYCODE_F1, "SETTINGS");
        m.put(KeyEvent.KEYCODE_F2, "MONITOR");
        m.put(KeyEvent.KEYCODE_F3, "STREAM");
        m.put(KeyEvent.KEYCODE_F12, "KEY_TEST");
        m.put(KeyEvent.KEYCODE_BUTTON_A, "SELECT");
        m.put(KeyEvent.KEYCODE_BUTTON_B, "BACK");
        m.put(KeyEvent.KEYCODE_BUTTON_X, "APP_MENU");
        m.put(KeyEvent.KEYCODE_BUTTON_START, "APP_MENU");
        m.put(KeyEvent.KEYCODE_BUTTON_Y, "SETTINGS");
        m.put(KeyEvent.KEYCODE_BUTTON_L1, "PREV_TAB");
        m.put(KeyEvent.KEYCODE_BUTTON_R1, "NEXT_TAB");
        m.put(KeyEvent.KEYCODE_BUTTON_MODE, "HOME_SCREEN");
        m.put(KeyEvent.KEYCODE_BUTTON_SELECT, "MONITOR");
        return m;
    }

    static synchronized Map<Integer, String> get(Context c) {
        if (cache != null) return cache;
        String raw = Prefs.str(c, "keymap", null);
        Map<Integer, String> m = new LinkedHashMap<>();
        if (raw == null) m = defaults();
        else try {
            JSONObject o = new JSONObject(raw);
            for (Iterator<String> it = o.keys(); it.hasNext(); ) { String k = it.next(); m.put(Integer.parseInt(k), o.getString(k)); }
        } catch (Exception e) { m = defaults(); }
        cache = m;
        return m;
    }

    static synchronized void save(Context c, Map<Integer, String> m) {
        try {
            JSONObject o = new JSONObject();
            for (Map.Entry<Integer, String> e : m.entrySet()) o.put(String.valueOf(e.getKey()), e.getValue());
            Prefs.putRev(c, "keymap", o.toString());
        } catch (Exception ignored) { }
        cache = null;
    }

    static synchronized void invalidate() { cache = null; }

    static String lookup(Context c, int keyCode) { return get(c).get(keyCode); }

    static int toKeyCode(String action) {
        switch (action) {
            case "UP": return KeyEvent.KEYCODE_DPAD_UP;
            case "DOWN": return KeyEvent.KEYCODE_DPAD_DOWN;
            case "LEFT": return KeyEvent.KEYCODE_DPAD_LEFT;
            case "RIGHT": return KeyEvent.KEYCODE_DPAD_RIGHT;
            case "SELECT": return KeyEvent.KEYCODE_DPAD_CENTER;
            case "BACK": return KeyEvent.KEYCODE_BACK;
            default: return 0;
        }
    }

    static String name(int keyCode) { return KeyEvent.keyCodeToString(keyCode).replace("KEYCODE_", ""); }
}
