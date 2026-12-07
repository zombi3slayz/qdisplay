package io.github.zombi3slayz.qdisplay;

import android.Manifest;
import android.app.AlertDialog;
import android.content.Intent;
import android.net.ConnectivityManager;
import android.net.LinkAddress;
import android.net.LinkProperties;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.provider.Settings;
import android.util.DisplayMetrics;
import android.view.Gravity;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.json.JSONObject;

/** In-depth settings. Left: sections. Right: rows. ←/→ change values, Enter = next value, Back = sections. */
public class SettingsActivity extends BaseActivity {
    static final String DEV = "Developer options";
    static final String DETAILS = "Device details";
    private String[] sections = new String[0];
    private LinearLayout nav, content;
    private ScrollView contentScroll;
    private final List<TextView> navBtns = new ArrayList<>();
    private int current = 0;
    private View navScrollView;
    private TextView doneBtn;
    private int buildTaps = 0;
    private long lastBuildTap = 0;
    private boolean holdFired = false;
    private final Handler holdHandler = new Handler(Looper.getMainLooper());
    private final Runnable holdUnlock = () -> { holdFired = true; unlockDeveloper(); };

    @Override protected String screenName() { return "Settings/" + ((current >= 0 && current < sections.length) ? sections[current] : DETAILS); }
    @Override protected String tutorialScreen() { return Tutorial.SETTINGS; }
    private String[] visibleSections() {
        List<String> l = new ArrayList<>(java.util.Arrays.asList(
                "Display", "Monitor", "Input", "Controllers", "Home layout", "Startup", "Connections", "Help"));
        if (DevOptions.unlocked(this)) l.add(DEV);
        l.add(DETAILS);
        return l.toArray(new String[0]);
    }
    private int sectionIndex(String n) { for (int i = 0; i < sections.length; i++) if (sections[i].equals(n)) return i; return -1; }
    private String resolveSection(String want) {
        if (want == null || want.isEmpty()) return sections.length == 0 ? DETAILS : sections[0];
        if (want.equals("Developer") || want.equals(DEV)) return DevOptions.unlocked(this) ? DEV : DETAILS;
        if (want.equals("About & Recovery") || want.equals("About")) return DETAILS;
        return sectionIndex(want) >= 0 ? want : DETAILS;
    }
    @Override protected void tutorialPrepare(String id) {
        switch (id) {
            case "settings_nav": case "theme": if (current != sectionIndex("Display")) show(sectionIndex("Display"), false); break;
            case "controllers": if (current != sectionIndex("Controllers")) show(sectionIndex("Controllers"), false); break;
            case "help": if (current != sectionIndex("Help")) show(sectionIndex("Help"), false); break;
            default: break;
        }
    }
    @Override protected View tutorialTarget(String id) {
        switch (id) {
            case "settings.nav": return navScrollView;
            case "settings.theme": return content.findViewWithTag("display.theme");
            case "settings.controllers": return navBtns.get(sectionIndex("Controllers"));
            case "settings.help": return content.findViewWithTag("action:Replay the tutorial");
            default: return null;
        }
    }

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        if (b != null && b.getString("section") != null) getIntent().putExtra("section", b.getString("section"));
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.HORIZONTAL);
        int p = Ui.dp(this, 20); root.setPadding(p, p, p, p);
        nav = new LinearLayout(this); nav.setOrientation(LinearLayout.VERTICAL);
        nav.addView(Ui.bold(Ui.text(this, "Settings", Ui.type(this, "titleSp", 26), pal.text)));
        doneBtn = Ui.target(this, pal, Ui.text(this, "⌂  Back to Home", 17, pal.text));
        doneBtn.setPadding(Ui.dp(this, 16), Ui.dp(this, 10), Ui.dp(this, 16), Ui.dp(this, 10));
        doneBtn.setOnClickListener(v -> finish());
        LinearLayout.LayoutParams dl = new LinearLayout.LayoutParams(-1, -2); dl.topMargin = Ui.dp(this, 18);
        nav.addView(doneBtn, dl);
        ScrollView navScroll = new ScrollView(this); navScroll.addView(nav); navScrollView = navScroll;
        root.addView(navScroll, new LinearLayout.LayoutParams(Ui.dp(this, 230), -1));
        content = new LinearLayout(this); content.setOrientation(LinearLayout.VERTICAL);
        content.setPadding(Ui.dp(this, 24), 0, Ui.dp(this, 8), Ui.dp(this, 24));
        contentScroll = new ScrollView(this); contentScroll.addView(content);
        root.addView(contentScroll, new LinearLayout.LayoutParams(0, -1, 1));
        setContentView(root);
        fillNav(getIntent().getStringExtra("section"));
        String fk = getIntent().getStringExtra("focus");
        View f = fk == null ? null : content.findViewWithTag(fk);
        if (f != null) f.requestFocus();
        else if (!navBtns.isEmpty()) navBtns.get(current).requestFocus();
    }

    private View.OnFocusChangeListener chain(View v, View.OnFocusChangeListener extra) {
        View.OnFocusChangeListener base = v.getOnFocusChangeListener();
        return (x, has) -> { if (base != null) base.onFocusChange(x, has); extra.onFocusChange(x, has); };
    }

    @Override protected void onSaveInstanceState(Bundle o) { super.onSaveInstanceState(o); if (current >= 0 && current < sections.length) o.putString("section", sections[current]); }

    @Override protected void onSettingsChanged() {
        View f = getCurrentFocus();
        if (current >= 0 && current < sections.length) getIntent().putExtra("section", sections[current]);
        if (f != null && f.getTag() instanceof String) getIntent().putExtra("focus", (String) f.getTag());
        recreate();
    }

    @Override public void onBackPressed() {
        if (tutorialBack()) return;
        View f = getCurrentFocus();
        if (f != null && !navBtns.contains(f) && isInside(f, content)) { navBtns.get(current).requestFocus(); return; }
        super.onBackPressed();
    }
    private boolean isInside(View v, View parent) { for (Object p = v.getParent(); p instanceof View; p = ((View) p).getParent()) if (p == parent) return true; return false; }

    @Override protected void onTab(int d) { if (sections.length == 0) return; show((current + d + sections.length) % sections.length, false); navBtns.get(current).requestFocus(); }

    // ---------- section rendering ----------
    private void fillNav(String want) {
        for (TextView t : navBtns) nav.removeView(t);
        navBtns.clear();
        sections = visibleSections();
        int insertAt = nav.indexOfChild(doneBtn);
        for (int i = 0; i < sections.length; i++) {
            final int idx = i;
            TextView t = Ui.target(this, pal, Ui.text(this, sections[i], 17, pal.text));
            t.setGravity(Gravity.CENTER_VERTICAL);
            t.setContentDescription(sections[i]);
            t.setPadding(Ui.dp(this, 16), Ui.dp(this, 10), Ui.dp(this, 16), Ui.dp(this, 10));
            t.setOnClickListener(v -> show(idx, true));
            t.setOnFocusChangeListener(chain(t, (v, has) -> { }));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2); lp.topMargin = Ui.dp(this, 6);
            nav.addView(t, insertAt + i, lp); navBtns.add(t);
        }
        int idx = sectionIndex(resolveSection(want));
        if (idx < 0) idx = 0;
        show(idx, false);
    }

    private void show(int idx, boolean focusContent) {
        if (idx < 0 || idx >= sections.length) return;
        current = idx;
        for (int i = 0; i < navBtns.size(); i++) navBtns.get(i).setText((i == idx ? "▸ " : "   ") + sections[i]);
        content.removeAllViews();
        String s = sections[idx];
        content.addView(Ui.bold(Ui.text(this, s, Ui.type(this, "titleSp", 26), pal.text)));
        content.addView(Ui.text(this, "←/→ or stick: change value • Enter / A / click: next value • Back / B: section list", 14, pal.sub));
        String prefSection = s.equals(DEV) ? "Developer" : s;
        for (Prefs.Def d : Prefs.DEFS) if (d.section.equals(prefSection) || d.section.equals(s)) defRow(d);
        switch (s) {
            case "Display": displayExtras(); break;
            case "Monitor": monitorExtras(); break;
            case "Input": inputExtras(); break;
            case "Controllers": controllersExtras(); break;
            case "Home layout": homeExtras(); break;
            case "Startup": startupExtras(); break;
            case "Connections": connectionsExtras(); break;
            case "Help": helpExtras(); break;
            case "Developer options": developerExtras(); break;
            case "Device details": aboutExtras(); break;
        }
        contentScroll.scrollTo(0, 0);
        if (focusContent && content.getChildCount() > 2) { View first = firstFocusable(content); if (first != null) first.requestFocus(); }
    }

    private View firstFocusable(LinearLayout l) { for (int i = 0; i < l.getChildCount(); i++) if (l.getChildAt(i).isFocusable()) return l.getChildAt(i); return null; }

    private void header(String s) {
        TextView t = Ui.bold(Ui.text(this, s, 18, pal.accent));
        t.setPadding(0, Ui.dp(this, 18), 0, Ui.dp(this, 4));
        content.addView(t);
    }
    private void note(String s) { TextView t = Ui.text(this, s, 15, pal.sub); t.setPadding(0, Ui.dp(this, 6), 0, Ui.dp(this, 6)); t.setTextIsSelectable(false); content.addView(t); }

    /** Generic row: label + status badge + help on the left, value on the right. */
    private TextView row(String tag, String label, String help, int status, String value, Runnable onSelect, Adjust adj) {
        LinearLayout r = Ui.target(this, pal, new LinearLayout(this));
        r.setTag(tag); r.setContentDescription(label);
        r.setGravity(Gravity.CENTER_VERTICAL);
        r.setPadding(Ui.dp(this, 16), Ui.dp(this, 10), Ui.dp(this, 16), Ui.dp(this, 10));
        LinearLayout left = new LinearLayout(this); left.setOrientation(LinearLayout.VERTICAL);
        LinearLayout lt = new LinearLayout(this); lt.setGravity(Gravity.CENTER_VERTICAL);
        lt.addView(Ui.text(this, label, 17, pal.text));
        if (status != Prefs.LIVE) {
            TextView badge = Ui.text(this, status == Prefs.PLACEHOLDER ? "  PLACEHOLDER" : "  PARTIAL", 11, pal.warn);
            lt.addView(badge);
        }
        left.addView(lt);
        if (help != null && !help.isEmpty()) left.addView(Ui.text(this, help, 13, pal.sub));
        r.addView(left, new LinearLayout.LayoutParams(0, -2, 1));
        TextView val = Ui.bold(Ui.text(this, value == null ? "" : value, 17, pal.accent));
        val.setGravity(Gravity.END);
        r.addView(val);
        if (onSelect != null) r.setOnClickListener(v -> onSelect.run());
        if (adj != null) r.setOnKeyListener((v, code, e) -> {
            if (e.getAction() != KeyEvent.ACTION_DOWN) return code == KeyEvent.KEYCODE_DPAD_LEFT || code == KeyEvent.KEYCODE_DPAD_RIGHT;
            if (code == KeyEvent.KEYCODE_DPAD_LEFT) { adj.by(-1); return true; }
            if (code == KeyEvent.KEYCODE_DPAD_RIGHT) { adj.by(1); return true; }
            return false;
        });
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2); lp.topMargin = Ui.dp(this, 8);
        content.addView(r, lp);
        return val;
    }
    interface Adjust { void by(int d); }

    private static final java.util.Set<String> REBUILD = new java.util.HashSet<>(java.util.Arrays.asList(
            "display.theme", "display.accent", "display.ui_scale", "input.focus_style", "input.focus_zoom", "home.wallpaper"));

    private void defRow(Prefs.Def d) {
        final TextView[] val = new TextView[1];
        Adjust adj = delta -> {
            int i = (Prefs.index(this, d.key) + delta + d.options.length) % d.options.length;
            Prefs.set(this, d.key, d.options[i]);
            val[0].setText(d.options[i]);
            if (d.key.equals("display.brightness")) applyBrightness();
            if (d.key.equals("input.remap_enabled")) KeyMap.invalidate();
            if (REBUILD.contains(d.key)) onSettingsChanged(); else builtRev = Prefs.rev(this);
        };
        val[0] = row(d.key, d.label, d.help, d.status, Prefs.get(this, d.key), () -> adj.by(1), adj);
    }

    private void action(String label, String help, Runnable r) { row("action:" + label, label, help, Prefs.LIVE, "›", r, null); }
    private void info(String label, String value) { row("info:" + label, label, null, Prefs.LIVE, value, null, null); }

    // ---------- section extras ----------
    private void displayExtras() {
        note("Theme colors come from one tokens file (assets/theme_tokens.json). Push an override to\n" + extFile("theme_tokens.json") + "\nthen use Reload below.");
        action("Reload theme tokens", "Re-reads the tokens file without reinstalling.", () -> { Ui.reloadTokens(); Prefs.set(this, "tokens_reload", String.valueOf(System.currentTimeMillis())); onSettingsChanged(); });
    }

    private void monitorExtras() {
        note("Monitor mode is the core feature. When the Monitor app is installed, Open Monitor mode starts it and passes these values as intent extras (size, distance, curvature, source, theme). Wired means the USB stream (adb reverse). HDMI Link is a separate optional hand-off.\nThe Monitor app also reads these labels from extras; connection settings open via " + Shortcuts.MONITOR_SETTINGS_ACTION + ".");
        action("Open Monitor mode", null, () -> Shortcuts.launchMonitor(this));
        if (Shortcuts.monitorInstalled(this))
            action("Monitor connection settings", "Opens the Monitor app's settings (no extra Unknown Sources icon).", () -> startActivity(Shortcuts.monitorSettingsIntent(this)));
    }

    private void inputExtras() {
        header("Key remapping");
        note("Works for keyboards, remotes, D-pads and gamepads. Hand tracking, Touch controllers and mouse use pointing/clicking and need no mapping.");
        action("Open input test (raw key codes)", "Shows every key, button, axis and click.", () -> startActivity(new Intent(this, InputTestActivity.class)));
        mappingRows(false);
        action("+ Add key mapping…", "Press any key, then choose what it does.", () -> captureKey(false));
        action("Reset key map to defaults", null, () -> confirm("Reset all key mappings?", () -> { Prefs.putRev(this, "keymap", null); KeyMap.invalidate(); show(current, true); }));
    }

    private void mappingRows(boolean gamepadOnly) {
        Map<Integer, String> m = KeyMap.get(this);
        for (Map.Entry<Integer, String> e : new ArrayList<>(m.entrySet())) {
            int code = e.getKey();
            if (gamepadOnly != KeyEvent.isGamepadButton(code)) continue;
            row("map:" + code, KeyMap.name(code), help(e.getValue()), Prefs.LIVE, e.getValue(), () -> pickAction(code), d -> cycleAction(code, d));
        }
    }
    private String help(String act) { for (int i = 0; i < KeyMap.ACTIONS.length; i++) if (KeyMap.ACTIONS[i].equals(act)) return KeyMap.ACTION_HELP[i]; return ""; }

    private void cycleAction(int code, int d) {
        Map<Integer, String> m = new LinkedHashMap<>(KeyMap.get(this));
        int i = 0; for (int k = 0; k < KeyMap.ACTIONS.length; k++) if (KeyMap.ACTIONS[k].equals(m.get(code))) i = k;
        m.put(code, KeyMap.ACTIONS[(i + d + KeyMap.ACTIONS.length) % KeyMap.ACTIONS.length]);
        KeyMap.save(this, m); builtRev = Prefs.rev(this);
        View f = getCurrentFocus(); String tag = f == null ? null : (String) f.getTag();
        show(current, false);
        if (tag != null) { View n = content.findViewWithTag(tag); if (n != null) n.requestFocus(); }
    }

    private void pickAction(int code) {
        String[] items = new String[KeyMap.ACTIONS.length + 1];
        for (int i = 0; i < KeyMap.ACTIONS.length; i++) items[i] = KeyMap.ACTIONS[i] + " – " + KeyMap.ACTION_HELP[i];
        items[items.length - 1] = "Remove mapping (key acts normally)";
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle(KeyMap.name(code))
                .setItems(items, (dl, w) -> {
                    Map<Integer, String> m = new LinkedHashMap<>(KeyMap.get(this));
                    if (w == KeyMap.ACTIONS.length) m.remove(code); else m.put(code, KeyMap.ACTIONS[w]);
                    KeyMap.save(this, m); builtRev = Prefs.rev(this); show(current, true);
                }).show();
    }

    private void captureKey(boolean gamepad) {
        AlertDialog dlg = new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle("Press a " + (gamepad ? "gamepad button" : "key"))
                .setMessage("Press the key or button to map now.\n(Back / Escape cancels and can't be captured here.)")
                .setNegativeButton("Cancel", null).create();
        dlg.setOnKeyListener((d, code, e) -> {
            if (code == KeyEvent.KEYCODE_BACK || code == KeyEvent.KEYCODE_ESCAPE) return false;
            if (e.getAction() == KeyEvent.ACTION_UP) { d.dismiss(); pickAction(code); }
            return true;
        });
        dlg.show();
    }

    private void controllersExtras() {
        header("Detected input devices");
        int n = 0;
        for (int id : InputDevice.getDeviceIds()) {
            InputDevice d = InputDevice.getDevice(id);
            if (d == null || d.isVirtual()) continue;
            n++;
            info(d.getName(), InputTestActivity.sources(d.getSources()) + (d.getVendorId() != 0 ? String.format("  %04x:%04x", d.getVendorId(), d.getProductId()) : ""));
        }
        if (n == 0) note("No external input devices detected.");
        action("Refresh device list", null, () -> show(current, true));
        action("Open controller test (buttons & sticks)", "Live view of gamepad buttons and axes.", () -> startActivity(new Intent(this, InputTestActivity.class)));
        action("Pair a Bluetooth gamepad / keyboard", "Opens Bluetooth settings (Quest: Settings › Devices › Bluetooth).", () -> Shortcuts.system(this, Settings.ACTION_BLUETOOTH_SETTINGS, "Bluetooth"));
        header("Gamepad button mapping (Xbox / PS5)");
        note("Xbox A / PS ✕ = Select • B / ○ = Back • X / □ = options • Y / △ = settings • Start / Options = menu • L1/R1 = tabs • View/Create = Monitor • D-pad and left stick move focus.");
        mappingRows(true);
        action("+ Add gamepad mapping…", null, () -> captureKey(true));
        header("Other inputs (no setup needed)");
        note("Hand tracking: point and pinch to select; tiles are sized for pinching.\nMeta Touch controllers: point the ray and pull the trigger.\nMouse: click; long-press = app options.\nKeyboard: arrows/Tab move, Enter selects, Esc back, Menu = options, F1 settings, F2 Monitor, F3 streaming, F12 input test.");
    }

    private void homeExtras() {
        header("Hidden apps & favorites");
        List<String> hidden = Prefs.list(this, "hidden");
        action("Hidden apps (" + hidden.size() + ")…", "Choose which apps to hide or unhide.", this::hiddenPicker);
        action("Clear favorites (" + Prefs.list(this, "favorites").size() + ")", null, () -> confirm("Remove all favorites?", () -> { Prefs.putList(this, "favorites", new ArrayList<>()); show(current, true); }));
    }

    private void hiddenPicker() {
        List<AppRepo.App> apps = AppRepo.load(this);
        AppRepo.sort(apps, "Name A-Z");
        List<String> hidden = Prefs.list(this, "hidden");
        String[] labels = new String[apps.size()]; boolean[] checked = new boolean[apps.size()];
        for (int i = 0; i < apps.size(); i++) { labels[i] = apps.get(i).label + (apps.get(i).vr ? "  (VR)" : ""); checked[i] = hidden.contains(apps.get(i).pkg); }
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle("Checked = hidden")
                .setMultiChoiceItems(labels, checked, (d, w, c) -> checked[w] = c)
                .setPositiveButton("Save", (d, w) -> {
                    List<String> out = new ArrayList<>();
                    for (int i = 0; i < apps.size(); i++) if (checked[i] && !out.contains(apps.get(i).pkg)) out.add(apps.get(i).pkg);
                    Prefs.putList(this, "hidden", out); builtRev = Prefs.rev(this); show(current, true);
                }).setNegativeButton("Cancel", null).show();
    }

    private void startupExtras() {
        String pkg = Prefs.str(this, "startup.auto_pkg", "");
        action("Auto-launch target: " + (pkg.isEmpty() ? "(none)" : AppRepo.label(this, pkg)), "Pick the app to open automatically.", () -> pickApp("Auto-launch app", "startup.auto_pkg", true));
        note("Safety: a countdown with Cancel always appears first, and it never auto-launches twice within 60 seconds, so you can't get stuck.");
    }

    private void connectionsExtras() {
        String sp = Shortcuts.streamingPkg(this), cp = Shortcuts.capturePkg(this);
        info("Streaming app found", sp == null ? "none" : AppRepo.label(this, sp));
        info("Capture app found", cp == null ? "none" : AppRepo.label(this, cp));
        action("Custom streaming app: " + Prefs.str(this, "conn.stream_custom", "(none)"), "Used when 'Custom app' is selected.", () -> pickApp("Custom streaming app", "conn.stream_custom", false));
        action("Custom capture app: " + Prefs.str(this, "conn.capture_custom", "(none)"), null, () -> pickApp("Custom capture app", "conn.capture_custom", false));
        info("Headset IP (for ADB over Wi-Fi)", ip());
        info("Bluetooth", HomeActivity.bluetoothText(this));
        if (checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) != android.content.pm.PackageManager.PERMISSION_GRANTED)
            action("Allow Bluetooth device info", "Optional: lets Home show how many devices are paired.", () -> requestPermissions(new String[]{Manifest.permission.BLUETOOTH_CONNECT}, 7));
        note("PC companion (Windows + Linux) will talk to the headset over ADB (USB or Wi-Fi). Not built yet.");
    }

    @Override public void onRequestPermissionsResult(int rc, String[] p, int[] g) { show(current, false); }

    private void pickApp(String title, String key, boolean allowNone) {
        List<AppRepo.App> apps = AppRepo.load(this);
        AppRepo.sort(apps, "Name A-Z");
        List<String> labels = new ArrayList<>();
        if (allowNone) labels.add("(none)");
        for (AppRepo.App a : apps) labels.add(a.label + "  —  " + a.pkg);
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle(title)
                .setItems(labels.toArray(new String[0]), (d, w) -> {
                    int i = allowNone ? w - 1 : w;
                    Prefs.putRev(this, key, i < 0 ? "" : apps.get(i).pkg);
                    builtRev = Prefs.rev(this); show(current, true);
                }).show();
    }

    private void helpExtras() {
        action(Tutorial.text(this, "help_replay"), Tutorial.text(this, "help_replay_sub"), () -> Tutorial.start(this));
        note(Tutorial.text(this, "help_tips"));
    }

    private void teamLinkRow() {
        final TextView[] val = new TextView[1];
        Runnable toggle = () -> {
            if (TeamLink.isOn()) { TeamLink.setEnabled(this, false, "in-app"); val[0].setText("Off"); return; }
            TeamLink.init(this);
            AlertDialog d = new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                    .setTitle(Tutorial.text(this, "team_confirm_title"))
                    .setMessage(Tutorial.text(this, "team_confirm_body", TeamLink.dir().getAbsolutePath() + "/"))
                    .setPositiveButton(Tutorial.text(this, "team_confirm_on"), (x, w) -> { TeamLink.setEnabled(this, true, "in-app"); val[0].setText("On"); })
                    .setNegativeButton("Cancel", null).create();
            d.show();
            d.getButton(AlertDialog.BUTTON_NEGATIVE).requestFocus();
        };
        val[0] = row("team.toggle", Tutorial.text(this, "team_toggle_label"), Tutorial.text(this, "team_toggle_help"), Prefs.LIVE, TeamLink.isOn() ? "On" : "Off", toggle, d -> toggle.run());
    }

    private void developerExtras() {
        teamLinkRow();
        action("Device info", null, () -> textDialog("Device info", deviceInfo()));
        action("View log", "Last 400 entries. File: " + L.path(), () -> new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle("QDisplay log").setMessage(L.dump()).setPositiveButton("Close", null)
                .setNeutralButton("Clear", (d, w) -> L.clear()).show());
        action("Export settings to JSON", "Writes " + extFile("qdisplay-settings.json"), this::exportSettings);
        action("Import settings from JSON", "Reads the same file (adb push it there first).", this::importSettings);
        action("Reset all settings to defaults", "Also clears favorites, hidden apps and key map, hides this section, and turns Team link off.", () -> confirm("Reset everything to defaults?", () -> { Prefs.reset(this); TeamLink.setEnabled(this, false, "reset"); DevOptions.setUnlocked(this, false); onSettingsChanged(); }));
        action(getString(R.string.dev_hide), getString(R.string.dev_hide_help), () -> {
            DevOptions.setUnlocked(this, false);
            Toast.makeText(this, R.string.dev_hidden, Toast.LENGTH_SHORT).show();
            fillNav(DETAILS);
            if (!navBtns.isEmpty()) navBtns.get(current).requestFocus();
        });
    }

    private void aboutExtras() {
        info("App", "QDisplay");
        info("Version", BuildInfo.VERSION);
        addBuildNumberRow();
        info("Device model", Build.MODEL);
        info("System build", Build.DISPLAY);
        info("Android", Build.VERSION.RELEASE + " (SDK " + Build.VERSION.SDK_INT + ")");
        info("Build variant", HomeActivity.isLauncherVariant(this) ? "Launcher candidate (has HOME filter)" : "Standard app (no HOME filter)");
        info("Package", getPackageName());
        header("Recovery");
        note("Remove QDisplay completely (from a PC):\n    adb uninstall " + getPackageName()
                + "\nOr in the headset: Library › Unknown Sources › QDisplay › ⋯ › Uninstall."
                + "\n\nRestore stock Home: Quest's Home (Meta Horizon shell) is never modified by this app. If the launcher variant is installed and anything looks wrong, uninstall it with the command above, then reboot (hold power › Restart). If a HOME chooser ever appears, pick the Meta/Oculus option.");
        action("Open Android home-app settings", "May not exist on Quest; harmless if it fails.", () -> Shortcuts.system(this, Settings.ACTION_HOME_SETTINGS, "Home app"));
        action("Uninstall QDisplay…", "Asks the system to uninstall this app.", () -> {
            try { startActivity(new Intent(Intent.ACTION_DELETE, android.net.Uri.parse("package:" + getPackageName()))); }
            catch (Exception e) { Toast.makeText(this, "Use: adb uninstall " + getPackageName(), Toast.LENGTH_LONG).show(); }
        });
    }

    // ---------- developer-options unlock ----------
    private void addBuildNumberRow() {
        String value = BuildInfo.VERSION + " (" + BuildInfo.VERSION_CODE + ")";
        row("device.build_number", getString(R.string.dev_build_number), null, Prefs.LIVE, value, this::onBuildNumberSelect, null);
        View r = content.findViewWithTag("device.build_number");
        if (r == null) return;
        r.setContentDescription(getString(R.string.dev_build_number));
        r.setOnTouchListener((v, ev) -> {
            int a = ev.getActionMasked();
            if (a == MotionEvent.ACTION_DOWN) {
                holdFired = false;
                holdHandler.removeCallbacks(holdUnlock);
                holdHandler.postDelayed(holdUnlock, DevOptions.HOLD_MS);
            } else if (a == MotionEvent.ACTION_UP || a == MotionEvent.ACTION_CANCEL || a == MotionEvent.ACTION_POINTER_UP) {
                holdHandler.removeCallbacks(holdUnlock);
                if (holdFired) { holdFired = false; return true; } // consume so a click is not also counted
            }
            return false;
        });
    }

    private void onBuildNumberSelect() {
        if (DevOptions.unlocked(this)) {
            Toast.makeText(this, R.string.dev_already_unlocked, Toast.LENGTH_SHORT).show();
            return;
        }
        long now = SystemClock.uptimeMillis();
        if (now - lastBuildTap > DevOptions.TAP_WINDOW_MS) buildTaps = 0;
        lastBuildTap = now;
        buildTaps++;
        int left = DevOptions.TAPS - buildTaps;
        if (left > 0) {
            Toast.makeText(this, getString(R.string.dev_more, left), Toast.LENGTH_SHORT).show();
        } else {
            unlockDeveloper();
        }
    }

    private void unlockDeveloper() {
        holdHandler.removeCallbacks(holdUnlock);
        if (DevOptions.unlocked(this)) {
            Toast.makeText(this, R.string.dev_already_unlocked, Toast.LENGTH_SHORT).show();
            return;
        }
        buildTaps = 0;
        DevOptions.setUnlocked(this, true);
        Toast.makeText(this, R.string.dev_unlocked, Toast.LENGTH_SHORT).show();
        fillNav(DEV);
        if (!navBtns.isEmpty()) navBtns.get(current).requestFocus();
    }

    // ---------- helpers ----------
    private String extFile(String name) { File d = getExternalFilesDir(null); return d == null ? "(storage unavailable)" : new File(d, name).getAbsolutePath(); }

    private void exportSettings() {
        try {
            File f = new File(getExternalFilesDir(null), "qdisplay-settings.json");
            FileOutputStream o = new FileOutputStream(f); o.write(Prefs.export(this).toString(2).getBytes("UTF-8")); o.close();
            L.i("exported settings to " + f);
            textDialog("Exported", "Saved to\n" + f + "\n\nCopy to PC:\nadb pull " + f);
        } catch (Exception e) { TeamLink.error("settings export failed", e); Toast.makeText(this, "Export failed: " + e.getMessage(), Toast.LENGTH_LONG).show(); }
    }

    private void importSettings() {
        File f = new File(getExternalFilesDir(null), "qdisplay-settings.json");
        if (!f.isFile()) { textDialog("No file", "Put a settings file here first:\nadb push qdisplay-settings.json " + f); return; }
        confirm("Import settings from " + f.getName() + "? Current settings will be overwritten.", () -> {
            try {
                FileInputStream in = new FileInputStream(f); byte[] b = new byte[(int) f.length()]; int r = 0; while (r < b.length) { int n = in.read(b, r, b.length - r); if (n < 0) break; r += n; } in.close();
                int n = Prefs.importJson(this, new JSONObject(new String(b, "UTF-8")));
                L.i("imported " + n + " settings");
                Toast.makeText(this, "Imported " + n + " settings", Toast.LENGTH_SHORT).show();
                onSettingsChanged();
            } catch (Exception e) { TeamLink.error("settings import failed", e); textDialog("Import failed", String.valueOf(e.getMessage())); }
        });
    }

    private String ip() {
        try {
            ConnectivityManager cm = (ConnectivityManager) getSystemService(CONNECTIVITY_SERVICE);
            LinkProperties lp = cm.getLinkProperties(cm.getActiveNetwork());
            if (lp != null) for (LinkAddress a : lp.getLinkAddresses()) if (a.getAddress() instanceof java.net.Inet4Address) return a.getAddress().getHostAddress();
        } catch (Exception ignored) { }
        return "not connected";
    }

    private String deviceInfo() {
        DisplayMetrics dm = getResources().getDisplayMetrics();
        return "Model: " + Build.MODEL + "\nManufacturer: " + Build.MANUFACTURER + "\nDevice/product: " + Build.DEVICE + " / " + Build.PRODUCT
                + "\nAndroid: " + Build.VERSION.RELEASE + " (SDK " + Build.VERSION.SDK_INT + ")\nSecurity patch: " + Build.VERSION.SECURITY_PATCH
                + "\nBuild: " + Build.DISPLAY + "\nFingerprint: " + Build.FINGERPRINT
                + "\nPanel: " + dm.widthPixels + "×" + dm.heightPixels + " @" + dm.densityDpi + "dpi"
                + "\nIP: " + ip() + "\nInput devices: " + InputTestActivity.devices()
                + "\nQDisplay " + BuildInfo.VERSION + (HomeActivity.isLauncherVariant(this) ? " (launcher variant)" : "")
                + "\n(Serial intentionally not shown.)";
    }

    private void textDialog(String t, String m) {
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle(t).setMessage(m).setPositiveButton("OK", null).show();
    }

    private void confirm(String msg, Runnable yes) {
        AlertDialog d = new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setMessage(msg)
                .setPositiveButton("Yes", (x, w) -> yes.run()).setNegativeButton("Cancel", null).create();
        d.show();
        d.getButton(AlertDialog.BUTTON_NEGATIVE).requestFocus();
    }
}
