package io.github.zombi3slayz.qdisplay;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;

/** Shared behavior: theme, brightness, key remapping, gamepad stick navigation, app-level actions. */
public abstract class BaseActivity extends Activity {
    protected Ui.Palette pal;
    protected boolean remap = true;
    protected int builtRev = -1;
    private int stickDir = 0; private long stickNext = 0;
    protected CoachOverlay coach;
    private int savedFocusability = -1;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        L.init(this);
        pal = Ui.pal(this);
        builtRev = Prefs.rev(this);
        applyBrightness();
        getWindow().getDecorView().setBackground(Ui.wallpaper(this, pal));
        getWindow().getDecorView().getViewTreeObserver().addOnGlobalFocusChangeListener((o, n) -> {
            if (coach == null) TeamLink.focused = describe(n);
        });
    }

    // ---- Team link / tutorial hooks (override in screens) ----
    /** Screen name shown in Team link status. */
    protected String screenName() { return getClass().getSimpleName().replace("Activity", ""); }
    /** Tutorial screen id: home | settings | inputtest | monitor. */
    protected String tutorialScreen() { return ""; }
    protected View tutorialTarget(String id) { return null; }
    protected void tutorialPrepare(String stepId) { }
    boolean tutorialShowing() { return coach != null; }

    protected String describe(View v) {
        if (v == null) return "";
        if (v.getTag() instanceof AppRepo.App) return "app_tile:" + (((AppRepo.App) v.getTag()).vr ? "vr" : "2d"); // never the app's name
        CharSequence cd = v.getContentDescription();
        if (cd != null) return cd.toString();
        if (v.getTag() instanceof String) return (String) v.getTag();
        return v.getClass().getSimpleName();
    }

    void showCoach() {
        if (coach == null) {
            ViewGroup content = findViewById(android.R.id.content);
            if (content == null) return;
            coach = new CoachOverlay(this);
            View root = content.getChildAt(0);
            if (root instanceof ViewGroup) { savedFocusability = ((ViewGroup) root).getDescendantFocusability(); ((ViewGroup) root).setDescendantFocusability(ViewGroup.FOCUS_BLOCK_DESCENDANTS); }
            content.addView(coach, new ViewGroup.LayoutParams(-1, -1));
            coach.onAttach();
        }
        coach.showStep();
    }

    void hideCoach() {
        if (coach == null) return;
        ViewGroup content = findViewById(android.R.id.content);
        coach.onDetach();
        if (content != null) {
            content.removeView(coach);
            View root = content.getChildAt(0);
            if (root instanceof ViewGroup && savedFocusability >= 0) ((ViewGroup) root).setDescendantFocusability(savedFocusability);
            if (root != null) root.requestFocus();
        }
        coach = null;
        TeamLink.screen = screenName();
    }

    /** Back inside the tutorial goes one step back. Returns true if consumed. */
    protected boolean tutorialBack() {
        if (coach == null) return false;
        Tutorial.prev(this);
        return true;
    }

    @Override public void onBackPressed() { if (!tutorialBack()) super.onBackPressed(); }

    @Override protected void onResume() {
        super.onResume();
        TeamLink.screen = screenName();
        if (builtRev != Prefs.rev(this)) { onSettingsChanged(); return; }
        Tutorial.onResume(this);
    }

    @Override protected void onPause() { super.onPause(); hideCoach(); }

    /** Default: rebuild the activity so new theme/settings apply. */
    protected void onSettingsChanged() { recreate(); }

    protected void applyBrightness() {
        int v = Prefs.pct(this, "display.brightness");
        WindowManager.LayoutParams lp = getWindow().getAttributes();
        lp.screenBrightness = v >= 100 ? WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE : v / 100f;
        getWindow().setAttributes(lp);
    }

    @Override public boolean dispatchKeyEvent(KeyEvent e) {
        boolean down = e.getAction() == KeyEvent.ACTION_DOWN && e.getRepeatCount() == 0;
        String src = InputInfo.classify(e.getDevice(), e.getSource(), true);
        String dev = e.getDevice() == null ? "" : e.getDevice().getName();
        if (e.getAction() == KeyEvent.ACTION_DOWN) InputInfo.note(src, dev);
        String mappedAct = (remap || coach != null) ? KeyMap.lookup(this, e.getKeyCode()) : null;
        if (down) TeamLink.input(src, dev, InputInfo.safeKeyName(e.getKeyCode()), mappedAct == null ? "key" : mappedAct);
        if (Prefs.on(this, "dev.verbose") && down)
            L.i("key " + InputInfo.safeKeyName(e.getKeyCode()) + " from " + src);
        if ((remap || coach != null) && (coach != null || Prefs.on(this, "input.remap_enabled"))) {
            String act = KeyMap.lookup(this, e.getKeyCode());
            if (act != null) {
                int code = KeyMap.toKeyCode(act);
                if (code != 0) {
                    KeyEvent ne = new KeyEvent(e.getDownTime(), e.getEventTime(), e.getAction(), code, e.getRepeatCount(),
                            e.getMetaState(), e.getDeviceId(), e.getScanCode(), e.getFlags(), InputDevice.SOURCE_KEYBOARD);
                    return super.dispatchKeyEvent(ne);
                }
                if (e.getAction() == KeyEvent.ACTION_UP && !e.isCanceled() && coach == null) onAppAction(act);
                return true;
            }
        }
        return super.dispatchKeyEvent(e);
    }

    /** Left stick / hat → D-pad focus navigation (Xbox, PS5 and other Bluetooth gamepads). */
    @Override public boolean dispatchGenericMotionEvent(MotionEvent ev) {
        if ((remap || coach != null) && (ev.getSource() & InputDevice.SOURCE_JOYSTICK) == InputDevice.SOURCE_JOYSTICK
                && ev.getAction() == MotionEvent.ACTION_MOVE && (coach != null || Prefs.on(this, "pad.stick_nav"))) {
            float dz = Prefs.pct(this, "pad.stick_deadzone") / 100f;
            float x = ev.getAxisValue(MotionEvent.AXIS_X), y = ev.getAxisValue(MotionEvent.AXIS_Y);
            float hx = ev.getAxisValue(MotionEvent.AXIS_HAT_X), hy = ev.getAxisValue(MotionEvent.AXIS_HAT_Y);
            if (Math.abs(hx) > 0.5f) x = hx; if (Math.abs(hy) > 0.5f) y = hy;
            int dir = 0;
            if (Math.abs(x) > Math.abs(y)) { if (x > dz) dir = KeyEvent.KEYCODE_DPAD_RIGHT; else if (x < -dz) dir = KeyEvent.KEYCODE_DPAD_LEFT; }
            else { if (y > dz) dir = KeyEvent.KEYCODE_DPAD_DOWN; else if (y < -dz) dir = KeyEvent.KEYCODE_DPAD_UP; }
            long now = SystemClock.uptimeMillis();
            if (dir == 0) { stickDir = 0; return true; }
            String sp = Prefs.get(this, "pad.repeat");
            long rep = sp.equals("Slow") ? 450 : sp.equals("Fast") ? 140 : 250;
            if (dir != stickDir || now >= stickNext) {
                stickNext = now + (dir != stickDir ? 400 : rep);
                if (dir != stickDir) { String dn = ev.getDevice() == null ? "" : ev.getDevice().getName(); InputInfo.note("gamepad", dn); TeamLink.input("gamepad", dn, "STICK/HAT " + KeyMap.name(dir), "focus_move"); }
                stickDir = dir;
                super.dispatchKeyEvent(new KeyEvent(now, now, KeyEvent.ACTION_DOWN, dir, 0));
                super.dispatchKeyEvent(new KeyEvent(now, now, KeyEvent.ACTION_UP, dir, 0));
            }
            return true;
        }
        return super.dispatchGenericMotionEvent(ev);
    }

    private long lastTouchLog = 0;
    @Override public boolean dispatchTouchEvent(MotionEvent ev) {
        if (ev.getActionMasked() == MotionEvent.ACTION_DOWN) {
            String src = InputInfo.classify(ev.getDevice(), ev.getSource(), false);
            String dev = ev.getDevice() == null ? "" : ev.getDevice().getName();
            InputInfo.note(src, dev);
            TeamLink.input(src, dev, src.equals("mouse") ? "CLICK" : "TAP_OR_PINCH", "click");
        }
        return super.dispatchTouchEvent(ev);
    }

    protected void onAppAction(String act) {
        switch (act) {
            case "HOME_SCREEN": startActivity(new Intent(this, HomeActivity.class).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP)); break;
            case "SETTINGS": startActivity(new Intent(this, SettingsActivity.class)); break;
            case "MONITOR": startActivity(new Intent(MonitorActivity.ACTION).setPackage(getPackageName())); break;
            case "STREAM": Shortcuts.launchStreaming(this); break;
            case "KEY_TEST": startActivity(new Intent(this, InputTestActivity.class)); break;
            case "APP_MENU": onMenuAction(); break;
            case "PREV_TAB": if (Prefs.on(this, "pad.shoulder_tabs")) onTab(-1); break;
            case "NEXT_TAB": if (Prefs.on(this, "pad.shoulder_tabs")) onTab(1); break;
            default: break;
        }
    }
    protected void onMenuAction() { }
    protected void onTab(int delta) { }
}
