package io.github.zombi3slayz.qdisplay;

import android.content.Context;

/** Hidden developer-options unlock, persisted separately from the visible settings list. */
final class DevOptions {
    static final String KEY = "dev_options_unlocked";
    static final int TAPS = 7;
    static final long TAP_WINDOW_MS = 4000;
    static final long HOLD_MS = 3000;

    static boolean unlocked(Context c) { return "1".equals(Prefs.str(c, KEY, "0")); }

    static void setUnlocked(Context c, boolean on) {
        Prefs.putQuiet(c, KEY, on ? "1" : "0");
        L.i("developer options " + (on ? "unlocked" : "hidden"));
    }
}
