package io.github.zombi3slayz.qdisplay;

import android.content.Intent;
import android.view.View;

/**
 * First-run walkthrough with coach marks over the real UI.
 * Text lives in res/values/strings.xml (tut_<id>_title / tut_<id>_body). Order and targets are defined in STEPS.
 */
final class Tutorial {
    static final class Step {
        final String id, screen, target;
        Step(String id, String screen, String target) { this.id = id; this.screen = screen; this.target = target; }
    }
    static final String HOME = "home", SETTINGS = "settings", INPUT = "inputtest", MONITOR = "monitor";
    /** target = a view id understood by BaseActivity.tutorialTarget(); null = centered card. */
    static final Step[] STEPS = {
        new Step("welcome", HOME, null),
        new Step("homebar", HOME, "home.bar"),
        new Step("tiles", HOME, "home.tiles"),
        new Step("monitor_tile", HOME, "home.monitor"),
        new Step("filters", HOME, "home.filters"),
        new Step("favorites", HOME, "home.favorites"),
        new Step("grid", HOME, "home.grid"),
        new Step("practice", HOME, null),
        new Step("settings_btn", HOME, "home.settings"),
        new Step("settings_nav", SETTINGS, "settings.nav"),
        new Step("theme", SETTINGS, "settings.theme"),
        new Step("controllers", SETTINGS, "settings.controllers"),
        new Step("help", SETTINGS, "settings.help"),
        new Step("inputtest", INPUT, "input.log"),
        new Step("monitor", MONITOR, "monitor.screen"),
        new Step("finish", HOME, null),
    };
    static final java.util.Set<String> COMING_SOON = new java.util.HashSet<>(java.util.Arrays.asList("monitor_tile", "monitor"));

    static boolean active = false;
    static int idx = 0;
    private static boolean navigating = false;

    static boolean isDone(android.content.Context c) { return "1".equals(Prefs.str(c, "tutorial_done", "0")); }

    /** Begin (or replay) from step 0. Works from any screen. */
    static void start(BaseActivity a) {
        active = true; idx = 0; navigating = true;
        L.i("tutorial started");
        a.hideCoach();
        if (a instanceof HomeActivity) { navigating = false; a.showCoach(); }
        else go(a, HOME);
    }

    /** Called from BaseActivity.onResume. */
    static void onResume(BaseActivity a) {
        if (!active) return;
        if (STEPS[idx].screen.equals(a.tutorialScreen())) { navigating = false; a.showCoach(); }
        else if (!navigating) end(a, false, "left tutorial screen");
    }

    static void next(BaseActivity a) { move(a, idx + 1); }
    static void prev(BaseActivity a) { if (idx > 0) move(a, idx - 1); }

    private static void move(BaseActivity a, int to) {
        if (to >= STEPS.length) { end(a, true, "finished"); return; }
        String from = STEPS[idx].screen, dest = STEPS[to].screen;
        idx = to;
        TeamLink.screen = a.screenName() + " [tutorial:" + STEPS[to].id + "]";
        if (from.equals(dest)) a.showCoach();
        else { navigating = true; a.hideCoach(); go(a, dest); }
    }

    private static void go(BaseActivity a, String dest) {
        Intent i;
        switch (dest) {
            case SETTINGS: i = new Intent(a, SettingsActivity.class); break;
            case INPUT: i = new Intent(a, InputTestActivity.class); break;
            case MONITOR: i = new Intent(MonitorActivity.ACTION).setPackage(a.getPackageName()); break;
            default: i = new Intent(a, HomeActivity.class).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP).putExtra("no_startup", true);
        }
        a.startActivity(i);
        a.overridePendingTransition(0, 0);
        if (!dest.equals(HOME) && !(a instanceof HomeActivity)) a.finish();
    }

    static void skip(BaseActivity a) { end(a, true, "skipped"); }

    private static void end(BaseActivity a, boolean markDone, String why) {
        active = false; navigating = false;
        if (markDone) Prefs.putQuiet(a, "tutorial_done", "1");
        L.i("tutorial ended: " + why);
        a.hideCoach();
        if (!(a instanceof HomeActivity) && markDone) go(a, HOME);
    }

    static String text(android.content.Context c, String name, Object... args) {
        int id = 0;
        try { id = R.string.class.getField(name).getInt(null); } catch (Exception ignored) { }
        if (id == 0) id = c.getResources().getIdentifier(name, "string", c.getPackageName());
        if (id == 0) { L.w("missing string resource: " + name); return name; }
        return args.length == 0 ? c.getString(id) : c.getString(id, args);
    }

    static View findTarget(BaseActivity a, Step s) {
        if (s.target == null) return null;
        View v = a.tutorialTarget(s.target);
        return v != null && v.isShown() && v.getWidth() > 0 ? v : null;
    }
}
