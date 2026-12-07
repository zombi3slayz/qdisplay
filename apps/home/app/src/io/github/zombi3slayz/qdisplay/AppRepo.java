package io.github.zombi3slayz.qdisplay;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.graphics.drawable.Drawable;
import android.os.Bundle;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.json.JSONArray;
import org.json.JSONObject;

/** Lists launchable apps (2D + VR) and tracks usage for sorting. */
final class AppRepo {
    static final String VR_CATEGORY = "com.oculus.intent.category.VR";

    static final class App {
        String pkg, cls, label; Drawable icon; boolean vr, system; int uses; long last;
        String key() { return pkg + "/" + cls; }
    }

    static List<App> load(Context c) {
        PackageManager pm = c.getPackageManager();
        Map<String, App> map = new LinkedHashMap<>();
        addAll(c, pm, map, new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), false);
        addAll(c, pm, map, new Intent(Intent.ACTION_MAIN).addCategory(VR_CATEGORY), true);
        JSONObject usage = usage(c);
        List<App> out = new ArrayList<>();
        for (App a : map.values()) {
            JSONArray u = usage.optJSONArray(a.pkg);
            if (u != null) { a.uses = u.optInt(0); a.last = u.optLong(1); }
            out.add(a);
        }
        return out;
    }

    private static void addAll(Context c, PackageManager pm, Map<String, App> map, Intent q, boolean vr) {
        List<ResolveInfo> ris = pm.queryIntentActivities(q, PackageManager.GET_META_DATA);
        for (ResolveInfo ri : ris) {
            if (ri.activityInfo == null) continue;
            String pkg = ri.activityInfo.packageName;
            if (pkg.equals(c.getPackageName())) continue;
            String k = pkg + "/" + ri.activityInfo.name;
            App a = map.get(k);
            if (a == null) {
                a = new App();
                a.pkg = pkg; a.cls = ri.activityInfo.name;
                a.label = String.valueOf(ri.loadLabel(pm));
                try { a.icon = ri.loadIcon(pm); } catch (Exception e) { a.icon = null; }
                ApplicationInfo ai = ri.activityInfo.applicationInfo;
                a.system = (ai.flags & ApplicationInfo.FLAG_SYSTEM) != 0;
                Bundle md = ai.metaData;
                if (md != null) {
                    String mode = md.getString("com.samsung.android.vr.application.mode", "");
                    if (mode.contains("vr_only") || md.containsKey("com.oculus.vr.focusaware")) a.vr = true;
                }
                map.put(k, a);
            }
            if (vr) a.vr = true;
        }
    }

    static void sort(List<App> l, String mode) {
        Comparator<App> byName = (x, y) -> x.label.compareToIgnoreCase(y.label);
        switch (mode) {
            case "Name Z-A": Collections.sort(l, (x, y) -> y.label.compareToIgnoreCase(x.label)); break;
            case "Recently used": Collections.sort(l, (x, y) -> x.last != y.last ? Long.compare(y.last, x.last) : byName.compare(x, y)); break;
            case "Most used": Collections.sort(l, (x, y) -> x.uses != y.uses ? Integer.compare(y.uses, x.uses) : byName.compare(x, y)); break;
            case "VR first": Collections.sort(l, (x, y) -> x.vr != y.vr ? (x.vr ? -1 : 1) : byName.compare(x, y)); break;
            case "2D first": Collections.sort(l, (x, y) -> x.vr != y.vr ? (x.vr ? 1 : -1) : byName.compare(x, y)); break;
            default: Collections.sort(l, byName);
        }
    }

    static JSONObject usage(Context c) {
        try { return new JSONObject(Prefs.str(c, "usage", "{}")); } catch (Exception e) { return new JSONObject(); }
    }

    static boolean launch(Context c, String pkg, String cls) {
        try {
            Intent i;
            if (cls != null) i = new Intent(Intent.ACTION_MAIN).setComponent(new ComponentName(pkg, cls));
            else i = c.getPackageManager().getLaunchIntentForPackage(pkg);
            if (i == null) throw new IllegalStateException("no launch intent");
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED);
            c.startActivity(i);
            JSONObject u = usage(c);
            JSONArray a = u.optJSONArray(pkg);
            int n = a == null ? 0 : a.optInt(0);
            u.put(pkg, new JSONArray().put(n + 1).put(System.currentTimeMillis()));
            Prefs.putQuiet(c, "usage", u.toString());
            L.local("launched " + pkg + (cls == null ? "" : "/" + cls));
            return true;
        } catch (Exception e) {
            L.local("launch failed " + pkg + ": " + e);
            TeamLink.error("app launch failed", e);
            android.widget.Toast.makeText(c, "Couldn't open " + pkg, android.widget.Toast.LENGTH_SHORT).show();
            return false;
        }
    }

    static boolean installed(Context c, String pkg) {
        try { c.getPackageManager().getApplicationInfo(pkg, 0); return true; } catch (Exception e) { return false; }
    }

    static String label(Context c, String pkg) {
        try { PackageManager pm = c.getPackageManager(); return String.valueOf(pm.getApplicationLabel(pm.getApplicationInfo(pkg, 0))); }
        catch (Exception e) { return pkg; }
    }
}
