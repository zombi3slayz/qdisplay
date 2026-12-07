package io.github.zombi3slayz.qdisplay;

import android.content.Context;
import android.content.Intent;
import android.provider.Settings;
import android.widget.Toast;
import java.util.List;

/** Resolves quick-tile targets (streaming, capture, system settings) to whatever is installed. */
final class Shortcuts {
    static final String[] ALVR = {"alvr.client.stable", "alvr.client", "alvr.client.nightly", "alvr.client.dev"};
    static final String[] VD = {"VirtualDesktop.Android"};
    static final String[] AIRLINK = {"com.oculus.xrstreamingclient"};
    static final String[] HDMI = {"com.oculus.hdmilink", "com.meta.hdmilink", "com.oculus.hdmi_link"};

    /** First installed package of the candidates, else first launchable app whose label contains the keyword. */
    static String find(Context c, String[] pkgs, String keyword) {
        for (String p : pkgs) if (c.getPackageManager().getLaunchIntentForPackage(p) != null) return p;
        if (keyword != null) {
            android.content.pm.PackageManager pm = c.getPackageManager();
            for (String cat : new String[]{android.content.Intent.CATEGORY_LAUNCHER, AppRepo.VR_CATEGORY}) {
                List<android.content.pm.ResolveInfo> ris = pm.queryIntentActivities(new android.content.Intent(android.content.Intent.ACTION_MAIN).addCategory(cat), 0);
                for (android.content.pm.ResolveInfo ri : ris)
                    if (!ri.activityInfo.packageName.equals(c.getPackageName()) && String.valueOf(ri.loadLabel(pm)).toLowerCase().contains(keyword.toLowerCase())) return ri.activityInfo.packageName;
            }
        }
        return null;
    }

    static String streamingPkg(Context c) {
        switch (Prefs.get(c, "conn.stream")) {
            case "ALVR": return find(c, ALVR, "ALVR");
            case "Virtual Desktop": return find(c, VD, "Virtual Desktop");
            case "Air Link / Quest Link": return find(c, AIRLINK, null);
            case "Custom app": String p = Prefs.str(c, "conn.stream_custom", ""); return p.isEmpty() ? null : p;
            default:
                String a = find(c, ALVR, "ALVR"); if (a != null) return a;
                return find(c, VD, "Virtual Desktop");
        }
    }

    static String capturePkg(Context c) {
        if (Prefs.get(c, "conn.capture").equals("Custom app")) { String p = Prefs.str(c, "conn.capture_custom", ""); return p.isEmpty() ? null : p; }
        return find(c, HDMI, "HDMI");
    }

    static void launchStreaming(Context c) {
        String p = streamingPkg(c);
        if (p == null) {
            String pref = Prefs.get(c, "conn.stream");
            Toast.makeText(c, pref.startsWith("Air Link") ? "Air Link: open Quick Settings > Quest Link on the headset."
                    : "No PC streaming app found. Install ALVR or Virtual Desktop, or pick one in Settings > Connections.", Toast.LENGTH_LONG).show();
            L.i("streaming: nothing installed (pref " + pref + ")");
            return;
        }
        AppRepo.launch(c, p, null);
    }

    static void launchCapture(Context c) {
        String p = capturePkg(c);
        if (p == null) {
            Toast.makeText(c, "Meta HDMI Link isn't installed. Get it from the Meta Store (needs a UVC capture card).", Toast.LENGTH_LONG).show();
            L.i("capture: HDMI Link not installed");
            return;
        }
        AppRepo.launch(c, p, null);
    }

    static void system(Context c, String action, String what) {
        try {
            c.startActivity(new Intent(action).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            L.i("opened system " + what);
        } catch (Exception e) {
            try { c.startActivity(new Intent(Settings.ACTION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); }
            catch (Exception e2) { Toast.makeText(c, what + " settings aren't available here. Use Quest Quick Settings.", Toast.LENGTH_LONG).show(); }
            L.i("system " + what + " failed: " + e);
        }
    }
}
