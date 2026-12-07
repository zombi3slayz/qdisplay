package io.github.zombi3slayz.qdisplay;

import android.content.Context;
import android.util.Log;
import java.io.File;
import java.io.FileWriter;
import java.text.SimpleDateFormat;
import java.util.ArrayDeque;
import java.util.Date;
import java.util.Locale;

/** Tiny in-app log: ring buffer (viewer in Settings > Developer) + file you can adb pull. */
final class L {
    private static final ArrayDeque<String> BUF = new ArrayDeque<>();
    private static final int MAX = 400;
    private static File file;

    static void init(Context c) {
        if (file != null) return;
        File dir = c.getExternalFilesDir("logs");
        if (dir != null) file = new File(dir, "qdisplay.log");
    }

    /** Normal log line: local log + Team link events (when Team link is on). */
    static void i(String msg) { write(msg, true); }
    /** Local-only line (may contain package names of other apps; never mirrored to Team link). */
    static void local(String msg) { write(msg, false); }
    /** Warning: local log + Team link error list. */
    static void w(String msg) { write("WARN " + msg, true); TeamLink.error(msg, null); }

    private static synchronized void write(String msg, boolean team) {
        if (team) TeamLink.event(msg);
        Log.i("QDisplay", msg);
        String line = new SimpleDateFormat("MM-dd HH:mm:ss", Locale.US).format(new Date()) + "  " + msg;
        BUF.addLast(line);
        while (BUF.size() > MAX) BUF.removeFirst();
        if (file != null) {
            try {
                if (file.length() > 512 * 1024) file.delete();
                FileWriter w = new FileWriter(file, true);
                w.write(line + "\n");
                w.close();
            } catch (Exception ignored) { }
        }
    }

    static synchronized String dump() {
        StringBuilder sb = new StringBuilder();
        for (String s : BUF) sb.append(s).append('\n');
        return sb.length() == 0 ? "(no log entries yet)" : sb.toString();
    }

    static synchronized void clear() { BUF.clear(); if (file != null) file.delete(); }

    static String path() { return file == null ? "(unavailable)" : file.getAbsolutePath(); }
}
