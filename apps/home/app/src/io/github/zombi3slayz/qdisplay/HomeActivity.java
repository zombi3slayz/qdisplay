package io.github.zombi3slayz.qdisplay;

import android.Manifest;
import android.app.AlertDialog;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothManager;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.net.ConnectivityManager;
import android.net.NetworkCapabilities;
import android.net.Uri;
import android.net.wifi.WifiManager;
import android.os.BatteryManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.provider.Settings;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.widget.HorizontalScrollView;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/** The QDisplay home screen. Built as a launcher: works as a normal app and (launcher variant) as HOME. */
public class HomeActivity extends BaseActivity {
    private static final String[] FILTERS = {"All", "VR", "2D"};
    private TextView clock, date, wifiChip, btChip, battChip, sortChip;
    private final List<TextView> filterChips = new ArrayList<>();
    private LinearLayout favRow, grid, favSection;
    private View monitorTile, topBar, tilesScroll, filterBar, settingsBtn;
    private TextView teamChip;
    private final TeamLink.Listener teamListener = on -> runOnUiThread(this::updateTeamChip);
    private String filter;
    private List<AppRepo.App> apps = new ArrayList<>();
    private String lastFocusKey;
    private final Handler h = new Handler(Looper.getMainLooper());
    private int tickCount = 0;

    private final Runnable tick = new Runnable() { public void run() { updateClock(); if (tickCount++ % 5 == 0) updateStatus(); h.postDelayed(this, 1000); } };
    private final BroadcastReceiver pkgRx = new BroadcastReceiver() { public void onReceive(Context c, Intent i) { L.i("packages changed: " + i.getAction()); loadApps(); } };
    private final BroadcastReceiver statusRx = new BroadcastReceiver() { public void onReceive(Context c, Intent i) { updateStatus(); } };

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        filter = Prefs.get(this, "home.filter");
        lastFocusKey = Prefs.str(this, "last_focus", null);
        buildUi();
        IntentFilter pf = new IntentFilter(); pf.addAction(Intent.ACTION_PACKAGE_ADDED); pf.addAction(Intent.ACTION_PACKAGE_REMOVED); pf.addAction(Intent.ACTION_PACKAGE_CHANGED); pf.addDataScheme("package");
        registerReceiver(pkgRx, pf);
        IntentFilter sf = new IntentFilter(Intent.ACTION_BATTERY_CHANGED); sf.addAction(BluetoothAdapter.ACTION_STATE_CHANGED); sf.addAction(WifiManager.WIFI_STATE_CHANGED_ACTION); sf.addAction(ConnectivityManager.CONNECTIVITY_ACTION);
        registerReceiver(statusRx, sf);
        TeamLink.addListener(teamListener);
        L.i("home created (launchedAsHome=" + launchedAsHome() + ", launcherVariant=" + isLauncherVariant(this) + ")");
        if (b == null) {
            if (!Tutorial.isDone(this) && !Tutorial.active && !getIntent().getBooleanExtra("no_tutorial", false)) {
                Tutorial.active = true; Tutorial.idx = 0; Prefs.putQuiet(this, "tutorial_done", "1"); L.i("first run: starting tutorial");
            } else if (!Tutorial.active) handleStartup();
        }
    }

    @Override protected void onDestroy() { super.onDestroy(); TeamLink.removeListener(teamListener); try { unregisterReceiver(pkgRx); unregisterReceiver(statusRx); } catch (Exception ignored) { } }
    @Override protected void onResume() { super.onResume(); Prefs.putQuiet(this, "last_mode", "home"); h.removeCallbacks(tick); h.post(tick); loadApps(); }
    @Override protected void onPause() { super.onPause(); h.removeCallbacks(tick); if (lastFocusKey != null) Prefs.putQuiet(this, "last_focus", lastFocusKey); }

    boolean launchedAsHome() { Intent i = getIntent(); return i != null && i.hasCategory(Intent.CATEGORY_HOME); }

    static boolean isLauncherVariant(Context c) {
        Intent i = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME).setPackage(c.getPackageName());
        return !c.getPackageManager().queryIntentActivities(i, 0).isEmpty();
    }

    @Override protected String tutorialScreen() { return Tutorial.HOME; }
    @Override protected View tutorialTarget(String id) {
        switch (id) {
            case "home.bar": return topBar;
            case "home.tiles": return tilesScroll;
            case "home.monitor": return monitorTile != null ? monitorTile : tilesScroll;
            case "home.filters": return filterBar;
            case "home.favorites": return favSection != null && favSection.getVisibility() == View.VISIBLE ? favSection : null;
            case "home.grid": return grid;
            case "home.settings": return settingsBtn;
            default: return null;
        }
    }
    @Override protected void onNewIntent(Intent i) { super.onNewIntent(i); setIntent(i); }

    private void updateTeamChip() { if (teamChip != null) teamChip.setVisibility(TeamLink.isOn() ? View.VISIBLE : View.GONE); }

    @Override public void onBackPressed() {
        if (tutorialBack()) return;
        if (launchedAsHome()) { Toast.makeText(this, "You're on Home", Toast.LENGTH_SHORT).show(); return; }
        super.onBackPressed();
    }

    // ---------- UI ----------
    private void buildUi() {
        int pad = Ui.dp(this, 24);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(pad, pad, pad, Ui.dp(this, 8));

        // Top bar: clock/date | status chips | settings
        LinearLayout top = new LinearLayout(this); top.setGravity(Gravity.CENTER_VERTICAL); topBar = top;
        LinearLayout cd = new LinearLayout(this); cd.setOrientation(LinearLayout.VERTICAL);
        clock = Ui.bold(Ui.text(this, "", Ui.type(this, "clockSp", 46), pal.text));
        date = Ui.text(this, "", 17, pal.sub);
        cd.addView(clock); cd.addView(date);
        top.addView(cd, new LinearLayout.LayoutParams(0, -2, 1));
        teamChip = Ui.chip(this, pal, Tutorial.text(this, "team_badge")); teamChip.setTextColor(pal.ok); teamChip.setContentDescription("Team link is on");
        teamChip.setBackground(Ui.rect(this, pal.surface, pal.ok, 2));
        { LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2); lp.leftMargin = Ui.dp(this, 8); top.addView(teamChip, lp); }
        updateTeamChip();
        wifiChip = Ui.chip(this, pal, "Wi-Fi"); btChip = Ui.chip(this, pal, "Bluetooth"); battChip = Ui.chip(this, pal, "Battery");
        for (TextView t : new TextView[]{wifiChip, btChip, battChip}) { LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2); lp.leftMargin = Ui.dp(this, 8); top.addView(t, lp); }
        TextView settingsBtn = button("⚙  Settings", v -> startActivity(new Intent(this, SettingsActivity.class)));
        settingsBtn.setContentDescription("QDisplay settings"); this.settingsBtn = settingsBtn;
        LinearLayout.LayoutParams sl = new LinearLayout.LayoutParams(-2, -2); sl.leftMargin = Ui.dp(this, 14); top.addView(settingsBtn, sl);
        root.addView(top);

        LinearLayout body = new LinearLayout(this); body.setOrientation(LinearLayout.VERTICAL);

        // Quick tiles (Monitor first – it's the core feature)
        if (Prefs.on(this, "home.show_tiles")) {
            LinearLayout tiles = new LinearLayout(this);
            String sp = Shortcuts.streamingPkg(this), cp = Shortcuts.capturePkg(this);
            monitorTile = tile(tiles, "🖥", "Monitor mode", "Virtual display (preview)", true, v -> startActivity(new Intent(MonitorActivity.ACTION).setPackage(getPackageName())));
            tile(tiles, "📡", "PC streaming", sp == null ? "Not installed" : AppRepo.label(this, sp), false, v -> Shortcuts.launchStreaming(this));
            tile(tiles, "🔌", "HDMI Link", cp == null ? "Not installed" : "Wired capture", false, v -> Shortcuts.launchCapture(this));
            tile(tiles, "ᛒ", "Bluetooth", "Pair keyboard / gamepad", false, v -> Shortcuts.system(this, Settings.ACTION_BLUETOOTH_SETTINGS, "Bluetooth"));
            tile(tiles, "📶", "Wi-Fi", "Networks", false, v -> Shortcuts.system(this, Settings.ACTION_WIFI_SETTINGS, "Wi-Fi"));
            tile(tiles, "⚙", "Quest settings", "System settings", false, v -> Shortcuts.system(this, Settings.ACTION_SETTINGS, "System"));
            tile(tiles, "🎮", "Input test", "Keys, gamepads, mouse", false, v -> startActivity(new Intent(this, InputTestActivity.class)));
            HorizontalScrollView hs = new HorizontalScrollView(this); hs.setHorizontalScrollBarEnabled(false); hs.setClipToPadding(false);
            hs.setPadding(0, Ui.dp(this, 8), 0, Ui.dp(this, 8)); hs.addView(tiles);
            tilesScroll = hs;
            body.addView(hs);
        }

        // Favorites
        favSection = new LinearLayout(this); favSection.setOrientation(LinearLayout.VERTICAL);
        favSection.addView(Ui.bold(Ui.text(this, "★ Favorites", 18, pal.sub)));
        favRow = new LinearLayout(this);
        HorizontalScrollView fs = new HorizontalScrollView(this); fs.setHorizontalScrollBarEnabled(false); fs.setClipToPadding(false);
        fs.setPadding(0, Ui.dp(this, 6), 0, Ui.dp(this, 10)); fs.addView(favRow);
        favSection.addView(fs);
        body.addView(favSection);

        // Filter / sort bar
        LinearLayout bar = new LinearLayout(this); bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.addView(Ui.bold(Ui.text(this, "Apps  ", 18, pal.sub)));
        for (String f : FILTERS) {
            TextView c = button(f, v -> { filter = f; renderApps(); });
            filterChips.add(c);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2); lp.rightMargin = Ui.dp(this, 8); bar.addView(c, lp);
        }
        sortChip = button("", v -> {
            Prefs.Def d = Prefs.def("home.sort");
            int i = (Prefs.index(this, "home.sort") + 1) % d.options.length;
            Prefs.putQuiet(this, "home.sort", d.options[i]);
            renderApps();
        });
        bar.addView(sortChip);
        LinearLayout.LayoutParams bl = new LinearLayout.LayoutParams(-1, -2); bl.bottomMargin = Ui.dp(this, 8);
        body.addView(bar, bl); filterBar = bar;

        grid = new LinearLayout(this); grid.setOrientation(LinearLayout.VERTICAL);
        body.addView(grid);
        body.addView(Ui.text(this, "Select = open • Long-press / Menu / Start / X = options • L1/R1 = filter • Y/F1 = settings • F2 / View = Monitor", 13, pal.sub));

        ScrollView sv = new ScrollView(this); sv.setFillViewport(true); sv.setClipToPadding(false);
        sv.addView(body);
        LinearLayout.LayoutParams svl = new LinearLayout.LayoutParams(-1, 0, 1); svl.topMargin = Ui.dp(this, 10);
        root.addView(sv, svl);
        setContentView(root);
        updateClock(); updateStatus();
    }

    private TextView button(String s, View.OnClickListener l) {
        TextView t = Ui.target(this, pal, Ui.text(this, s, 17, pal.text));
        t.setGravity(Gravity.CENTER);
        t.setMinimumHeight(Ui.dp(this, 48));
        t.setPadding(Ui.dp(this, 18), Ui.dp(this, 8), Ui.dp(this, 18), Ui.dp(this, 8));
        t.setOnClickListener(l);
        t.setContentDescription(s);
        return t;
    }

    private View tile(LinearLayout row, String icon, String title, String sub, boolean hero, View.OnClickListener l) {
        LinearLayout t = Ui.target(this, pal, new LinearLayout(this));
        t.setOrientation(LinearLayout.VERTICAL);
        t.setPadding(Ui.dp(this, 16), Ui.dp(this, 12), Ui.dp(this, 16), Ui.dp(this, 12));
        TextView ic = Ui.text(this, icon, hero ? 34 : 26, hero ? pal.accent : pal.text);
        TextView ti = Ui.bold(Ui.text(this, title, hero ? 19 : 16, pal.text));
        TextView su = Ui.text(this, sub, 13, pal.sub); su.setSingleLine(); su.setEllipsize(TextUtils.TruncateAt.END);
        t.addView(ic); t.addView(ti); t.addView(su);
        t.setOnClickListener(l);
        t.setContentDescription(title);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(Ui.dp(this, hero ? 220 : 170), Ui.dp(this, 112));
        lp.rightMargin = Ui.dp(this, 12);
        row.addView(t, lp);
        return t;
    }

    private View appView(AppRepo.App a, boolean fav) {
        LinearLayout v = Ui.target(this, pal, new LinearLayout(this));
        v.setOrientation(LinearLayout.VERTICAL); v.setGravity(Gravity.CENTER_HORIZONTAL);
        int p = Ui.dp(this, 10); v.setPadding(p, p, p, p);
        String is = Prefs.get(this, "home.icon_size");
        int size = Ui.dp(this, is.equals("Small") ? 48 : is.equals("Large") ? 88 : 64);
        ImageView iv = new ImageView(this);
        if (a.icon != null) iv.setImageDrawable(a.icon);
        v.addView(iv, new LinearLayout.LayoutParams(size, size));
        if (Prefs.on(this, "home.show_labels")) {
            TextView l = Ui.text(this, a.label, 15, pal.text); l.setGravity(Gravity.CENTER); l.setMaxLines(2); l.setEllipsize(TextUtils.TruncateAt.END);
            v.addView(l);
        }
        TextView badge = Ui.text(this, a.vr ? "VR" : "2D", 11, a.vr ? pal.accent : pal.sub);
        badge.setGravity(Gravity.CENTER);
        v.addView(badge);
        v.setTag(a);
        v.setContentDescription(a.label);
        v.setOnClickListener(x -> AppRepo.launch(this, a.pkg, a.cls));
        v.setOnLongClickListener(x -> { if (Prefs.on(this, "input.long_press_menu")) { appMenu(a); return true; } return false; });
        View.OnFocusChangeListener base = v.getOnFocusChangeListener();
        v.setOnFocusChangeListener((x, has) -> { base.onFocusChange(x, has); if (has) lastFocusKey = a.key(); });
        return v;
    }

    // ---------- Apps ----------
    private void loadApps() {
        new Thread(() -> {
            List<AppRepo.App> l = AppRepo.load(this);
            runOnUiThread(() -> { if (!isFinishing()) { apps = l; renderApps(); } });
        }, "load-apps").start();
    }

    private void renderApps() {
        if (grid == null) return;
        View focused = getCurrentFocus();
        String keepKey = focused != null && focused.getTag() instanceof AppRepo.App ? ((AppRepo.App) focused.getTag()).key() : null;
        List<String> hidden = Prefs.list(this, "hidden");
        List<String> favs = Prefs.list(this, "favorites");
        boolean showSys = Prefs.on(this, "home.show_system");
        List<AppRepo.App> visible = new ArrayList<>();
        int nVr = 0, n2d = 0;
        for (AppRepo.App a : apps) {
            if (hidden.contains(a.pkg) || (!showSys && a.system && !favs.contains(a.pkg))) continue;
            if (a.vr) nVr++; else n2d++;
            if (filter.equals("VR") && !a.vr) continue;
            if (filter.equals("2D") && a.vr) continue;
            visible.add(a);
        }
        AppRepo.sort(visible, Prefs.get(this, "home.sort"));
        for (int i = 0; i < FILTERS.length; i++) {
            TextView c = filterChips.get(i);
            int n = i == 0 ? nVr + n2d : i == 1 ? nVr : n2d;
            c.setText((FILTERS[i].equals(filter) ? "● " : "") + FILTERS[i] + " (" + n + ")");
        }
        sortChip.setText("Sort: " + Prefs.get(this, "home.sort"));

        // Favorites row
        favRow.removeAllViews();
        int favCount = 0;
        for (String pkg : favs) for (AppRepo.App a : apps) if (a.pkg.equals(pkg)) {
            View v = appView(a, true);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(Ui.dp(this, 140), -2); lp.rightMargin = Ui.dp(this, 10);
            favRow.addView(v, lp); favCount++; break;
        }
        favSection.setVisibility(Prefs.on(this, "home.show_favorites") && favCount > 0 ? View.VISIBLE : View.GONE);

        // Grid
        grid.removeAllViews();
        int cols = Integer.parseInt(Prefs.get(this, "home.columns"));
        View restore = null;
        LinearLayout row = null;
        for (int i = 0; i < visible.size(); i++) {
            if (i % cols == 0) {
                row = new LinearLayout(this);
                LinearLayout.LayoutParams rl = new LinearLayout.LayoutParams(-1, -2); rl.bottomMargin = Ui.dp(this, 10);
                grid.addView(row, rl);
            }
            AppRepo.App a = visible.get(i);
            View v = appView(a, false);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, -2, 1);
            lp.rightMargin = Ui.dp(this, 10);
            row.addView(v, lp);
            if (a.key().equals(keepKey) || (keepKey == null && Prefs.on(this, "input.remember_focus") && a.key().equals(lastFocusKey))) restore = v;
        }
        if (row != null) for (int k = visible.size() % cols; k > 0 && k < cols; k++) row.addView(new View(this), new LinearLayout.LayoutParams(0, 1, 1));
        if (visible.isEmpty()) grid.addView(Ui.text(this, apps.isEmpty() ? "Loading apps…" : "No apps in this view. Check filter or hidden apps (Settings › Home layout).", 17, pal.sub));

        if (restore != null) restore.requestFocus();
        else if (focused == null || !focused.isAttachedToWindow()) {
            if (monitorTile != null) monitorTile.requestFocus();
            else if (grid.getChildCount() > 0 && grid.getChildAt(0) instanceof LinearLayout && ((LinearLayout) grid.getChildAt(0)).getChildCount() > 0)
                ((LinearLayout) grid.getChildAt(0)).getChildAt(0).requestFocus();
        }
    }

    @Override protected void onTab(int delta) {
        int i = 0; for (int k = 0; k < FILTERS.length; k++) if (FILTERS[k].equals(filter)) i = k;
        filter = FILTERS[(i + delta + FILTERS.length) % FILTERS.length];
        renderApps();
    }

    @Override protected void onMenuAction() {
        View f = getCurrentFocus();
        if (f != null && f.getTag() instanceof AppRepo.App) appMenu((AppRepo.App) f.getTag());
        else homeMenu();
    }

    private void homeMenu() {
        String[] items = {"QDisplay settings", "Monitor mode", "Input & controller test", "Refresh app list", "Hidden apps…"};
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle("Home")
                .setItems(items, (d, w) -> {
                    if (w == 0) startActivity(new Intent(this, SettingsActivity.class));
                    else if (w == 1) startActivity(new Intent(MonitorActivity.ACTION).setPackage(getPackageName()));
                    else if (w == 2) startActivity(new Intent(this, InputTestActivity.class));
                    else if (w == 3) loadApps();
                    else startActivity(new Intent(this, SettingsActivity.class).putExtra("section", "Home layout"));
                }).show();
    }

    private void appMenu(AppRepo.App a) {
        List<String> favs = Prefs.list(this, "favorites");
        boolean fav = favs.contains(a.pkg);
        List<String> items = new ArrayList<>();
        items.add("Open");
        items.add(fav ? "Remove from favorites" : "Add to favorites");
        if (fav) { items.add("Move favorite left"); items.add("Move favorite right"); }
        items.add("Hide from Home");
        items.add("Auto-launch this app when Home opens");
        items.add("App info");
        items.add("Uninstall…");
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle(a.label + (a.vr ? "  (VR)" : "  (2D)"))
                .setItems(items.toArray(new String[0]), (d, w) -> {
                    String it = items.get(w);
                    List<String> f = Prefs.list(this, "favorites");
                    int idx = f.indexOf(a.pkg);
                    switch (it) {
                        case "Open": AppRepo.launch(this, a.pkg, a.cls); break;
                        case "Add to favorites": f.add(a.pkg); Prefs.putList(this, "favorites", f); break;
                        case "Remove from favorites": f.remove(a.pkg); Prefs.putList(this, "favorites", f); break;
                        case "Move favorite left": if (idx > 0) { f.remove(idx); f.add(idx - 1, a.pkg); Prefs.putList(this, "favorites", f); } break;
                        case "Move favorite right": if (idx >= 0 && idx < f.size() - 1) { f.remove(idx); f.add(idx + 1, a.pkg); Prefs.putList(this, "favorites", f); } break;
                        case "Hide from Home": List<String> hd = Prefs.list(this, "hidden"); hd.add(a.pkg); Prefs.putList(this, "hidden", hd);
                            Toast.makeText(this, "Hidden. Unhide in Settings › Home layout.", Toast.LENGTH_LONG).show(); break;
                        case "Auto-launch this app when Home opens":
                            Prefs.putRev(this, "startup.auto_pkg", a.pkg);
                            if (Prefs.get(this, "startup.auto_when").equals("Never")) Prefs.set(this, "startup.auto_when", "First open after boot");
                            Toast.makeText(this, "Set. Change in Settings › Startup.", Toast.LENGTH_LONG).show(); break;
                        case "App info": try { startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + a.pkg))); } catch (Exception ignored) { } break;
                        case "Uninstall…": try { startActivity(new Intent(Intent.ACTION_DELETE, Uri.parse("package:" + a.pkg))); }
                            catch (Exception e) { Toast.makeText(this, "Use: adb uninstall " + a.pkg, Toast.LENGTH_LONG).show(); } break;
                    }
                    builtRev = Prefs.rev(this);
                    renderApps();
                }).show();
    }

    // ---------- Status ----------
    private void updateClock() {
        updateTeamChip();
        boolean h24 = Prefs.on(this, "home.clock_24h"), secs = Prefs.on(this, "home.clock_seconds");
        String f = (h24 ? "HH:mm" : "h:mm") + (secs ? ":ss" : "") + (h24 ? "" : " a");
        Date now = new Date();
        clock.setText(new SimpleDateFormat(f, Locale.getDefault()).format(now));
        date.setText(new SimpleDateFormat("EEEE, MMMM d", Locale.getDefault()).format(now));
    }

    private void updateStatus() {
        // Battery
        Intent bi = registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        if (bi != null) {
            int lvl = bi.getIntExtra(BatteryManager.EXTRA_LEVEL, -1), sc = bi.getIntExtra(BatteryManager.EXTRA_SCALE, 100);
            int st = bi.getIntExtra(BatteryManager.EXTRA_STATUS, -1);
            boolean chg = st == BatteryManager.BATTERY_STATUS_CHARGING || st == BatteryManager.BATTERY_STATUS_FULL;
            int pct = sc > 0 ? lvl * 100 / sc : lvl;
            battChip.setText((chg ? "⚡ " : "🔋 ") + pct + "%");
            battChip.setTextColor(pct <= 15 && !chg ? pal.danger : pal.text);
        }
        // Wi-Fi
        String w;
        try {
            WifiManager wm = (WifiManager) getApplicationContext().getSystemService(Context.WIFI_SERVICE);
            ConnectivityManager cm = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
            NetworkCapabilities caps = cm.getNetworkCapabilities(cm.getActiveNetwork());
            if (caps != null && caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) w = "📶 Wi-Fi on";
            else if (wm != null && wm.isWifiEnabled()) w = "📶 No network";
            else w = "📶 Wi-Fi off";
        } catch (Exception e) { w = "📶 ?"; }
        wifiChip.setText(w);
        btChip.setText("ᛒ " + bluetoothText(this));
    }

    static String bluetoothText(Context c) {
        int on = Settings.Global.getInt(c.getContentResolver(), "bluetooth_on", -1);
        String s = on == 1 ? "On" : on == 0 ? "Off" : "?";
        if (on == 1 && c.checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) == PackageManager.PERMISSION_GRANTED) {
            try { BluetoothManager bm = (BluetoothManager) c.getSystemService(Context.BLUETOOTH_SERVICE); s += " · " + bm.getAdapter().getBondedDevices().size() + " paired"; }
            catch (Exception ignored) { }
        }
        return s;
    }

    // ---------- Startup ----------
    private void handleStartup() {
        if (getIntent() != null && getIntent().getBooleanExtra("no_startup", false)) return;
        String mode = Prefs.get(this, "startup.mode");
        if (mode.equals("Monitor mode") || (mode.equals("Last used") && "monitor".equals(Prefs.str(this, "last_mode", "home")))) {
            L.i("startup: opening monitor mode");
            startActivity(new Intent(MonitorActivity.ACTION).setPackage(getPackageName()));
            return;
        }
        String when = Prefs.get(this, "startup.auto_when");
        String pkg = Prefs.str(this, "startup.auto_pkg", "");
        if (when.equals("Never") || pkg.isEmpty() || !AppRepo.installed(this, pkg)) return;
        long now = System.currentTimeMillis();
        if (now - Long.parseLong(Prefs.str(this, "auto_last", "0")) < 60_000) return; // never loop
        if (when.equals("First open after boot")) {
            long boot = (now - SystemClock.elapsedRealtime()) / 60_000;
            if (String.valueOf(boot).equals(Prefs.str(this, "auto_boot", ""))) return;
            Prefs.putQuiet(this, "auto_boot", String.valueOf(boot));
        }
        Prefs.putQuiet(this, "auto_last", String.valueOf(now));
        int secs = Integer.parseInt(Prefs.get(this, "startup.auto_delay").replace(" s", ""));
        String label = AppRepo.label(this, pkg);
        final int[] left = {secs};
        AlertDialog dlg = new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle("Opening " + label).setMessage("in " + secs + " s…")
                .setNegativeButton("Cancel (stay on Home)", (d, w) -> L.i("auto-launch cancelled")).create();
        dlg.show();
        dlg.getButton(AlertDialog.BUTTON_NEGATIVE).requestFocus();
        Runnable r = new Runnable() { public void run() {
            if (!dlg.isShowing()) return;
            if (--left[0] <= 0) { dlg.dismiss(); AppRepo.launch(HomeActivity.this, pkg, null); }
            else { dlg.setMessage("in " + left[0] + " s…"); h.postDelayed(this, 1000); }
        } };
        h.postDelayed(r, 1000);
    }
}
