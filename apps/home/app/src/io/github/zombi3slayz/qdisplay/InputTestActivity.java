package io.github.zombi3slayz.qdisplay;

import android.graphics.Typeface;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.util.ArrayDeque;
import java.util.LinkedHashMap;
import java.util.Map;

/** Raw input test: key codes, gamepad buttons, stick/trigger axes, mouse. Remapping is bypassed here. */
public class InputTestActivity extends BaseActivity {
    private TextView log, pad, axes;
    private final ArrayDeque<String> lines = new ArrayDeque<>();
    private final Map<String, Boolean> buttons = new LinkedHashMap<>();
    private long lastBack = 0, lastMotionLog = 0;
    private static final int[] PAD = {KeyEvent.KEYCODE_BUTTON_A, KeyEvent.KEYCODE_BUTTON_B, KeyEvent.KEYCODE_BUTTON_X, KeyEvent.KEYCODE_BUTTON_Y,
            KeyEvent.KEYCODE_BUTTON_L1, KeyEvent.KEYCODE_BUTTON_R1, KeyEvent.KEYCODE_BUTTON_L2, KeyEvent.KEYCODE_BUTTON_R2,
            KeyEvent.KEYCODE_BUTTON_THUMBL, KeyEvent.KEYCODE_BUTTON_THUMBR, KeyEvent.KEYCODE_BUTTON_START, KeyEvent.KEYCODE_BUTTON_SELECT,
            KeyEvent.KEYCODE_BUTTON_MODE, KeyEvent.KEYCODE_DPAD_UP, KeyEvent.KEYCODE_DPAD_DOWN, KeyEvent.KEYCODE_DPAD_LEFT, KeyEvent.KEYCODE_DPAD_RIGHT};

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        remap = false;
        for (int k : PAD) buttons.put(KeyMap.name(k).replace("BUTTON_", ""), false);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int p = Ui.dp(this, 24); root.setPadding(p, p, p, p);
        LinearLayout top = new LinearLayout(this); top.setGravity(Gravity.CENTER_VERTICAL);
        TextView title = Ui.bold(Ui.text(this, "Input & controller test", 24, pal.text));
        top.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        TextView close = Ui.target(this, pal, Ui.text(this, "  ✕ Close  ", 18, pal.text));
        close.setFocusable(false); // keep every key flowing to the test; click with mouse/hand/controller
        close.setGravity(Gravity.CENTER);
        close.setOnClickListener(v -> finish());
        top.addView(close);
        root.addView(top);
        root.addView(Ui.text(this, "Press keys, gamepad buttons, move sticks or the mouse. Remapping is OFF here. Press Back/B twice quickly, or click Close, to exit.", 15, pal.sub));
        pad = Ui.text(this, "", 16, pal.text); pad.setTypeface(Typeface.MONOSPACE);
        axes = Ui.text(this, "Axes: (move a stick or trigger)", 16, pal.text); axes.setTypeface(Typeface.MONOSPACE);
        log = Ui.text(this, "", 15, pal.ok); log.setTypeface(Typeface.MONOSPACE);
        for (TextView t : new TextView[]{pad, axes, log}) {
            t.setBackground(Ui.rect(this, pal.surface, pal.border, 1));
            t.setPadding(p / 2, p / 2, p / 2, p / 2);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2); lp.topMargin = Ui.dp(this, 10);
            root.addView(t, lp);
        }
        setContentView(root);
        renderPad();
        add("Devices: " + devices());
    }

    static String devices() {
        StringBuilder sb = new StringBuilder();
        for (int id : InputDevice.getDeviceIds()) {
            InputDevice d = InputDevice.getDevice(id);
            if (d == null || d.isVirtual()) continue;
            if (sb.length() > 0) sb.append("; ");
            sb.append(d.getName()).append(" [").append(sources(d.getSources())).append("]");
        }
        return sb.length() == 0 ? "(none)" : sb.toString();
    }

    static String sources(int s) {
        StringBuilder sb = new StringBuilder();
        if ((s & InputDevice.SOURCE_GAMEPAD) == InputDevice.SOURCE_GAMEPAD) sb.append("gamepad ");
        if ((s & InputDevice.SOURCE_JOYSTICK) == InputDevice.SOURCE_JOYSTICK) sb.append("joystick ");
        if ((s & InputDevice.SOURCE_KEYBOARD) == InputDevice.SOURCE_KEYBOARD) sb.append("keys ");
        if ((s & InputDevice.SOURCE_DPAD) == InputDevice.SOURCE_DPAD) sb.append("dpad ");
        if ((s & InputDevice.SOURCE_MOUSE) == InputDevice.SOURCE_MOUSE) sb.append("mouse ");
        if ((s & InputDevice.SOURCE_TOUCHSCREEN) == InputDevice.SOURCE_TOUCHSCREEN) sb.append("touch ");
        if ((s & InputDevice.SOURCE_TOUCHPAD) == InputDevice.SOURCE_TOUCHPAD) sb.append("touchpad ");
        return sb.toString().trim();
    }

    private void add(String s) {
        lines.addFirst(s);
        while (lines.size() > 18) lines.removeLast();
        StringBuilder sb = new StringBuilder();
        for (String l : lines) sb.append(l).append('\n');
        log.setText(sb.toString());
    }

    private void renderPad() {
        StringBuilder sb = new StringBuilder("Gamepad buttons:\n");
        int i = 0;
        for (Map.Entry<String, Boolean> e : buttons.entrySet()) {
            sb.append(e.getValue() ? "[■ " : "[  ").append(String.format("%-9s", e.getKey())).append("] ");
            if (++i % 6 == 0) sb.append('\n');
        }
        pad.setText(sb.toString());
    }

    @Override protected String tutorialScreen() { return Tutorial.INPUT; }
    @Override protected android.view.View tutorialTarget(String id) { return id.equals("input.log") ? log : null; }

    @Override public boolean dispatchKeyEvent(KeyEvent e) {
        if (tutorialShowing()) return super.dispatchKeyEvent(e);
        int code = e.getKeyCode();
        String n = KeyMap.name(code);
        String shortName = n.replace("BUTTON_", "");
        if (buttons.containsKey(shortName)) { buttons.put(shortName, e.getAction() == KeyEvent.ACTION_DOWN); renderPad(); }
        if (e.getAction() == KeyEvent.ACTION_DOWN && e.getRepeatCount() == 0) {
            String mapped = KeyMap.lookup(this, code);
            InputDevice d = e.getDevice();
            add(String.format("DOWN %-16s code=%-4d scan=%-4d dev=%s%s", n, code, e.getScanCode(),
                    d == null ? "?" : d.getName(), mapped == null ? "" : "  (mapped → " + mapped + ")"));
        }
        if ((code == KeyEvent.KEYCODE_BACK || code == KeyEvent.KEYCODE_BUTTON_B || code == KeyEvent.KEYCODE_ESCAPE) && e.getAction() == KeyEvent.ACTION_UP) {
            long now = SystemClock.uptimeMillis();
            if (now - lastBack < 1500) finish(); else add("(press Back/B again to exit)");
            lastBack = now;
        }
        return true;
    }

    @Override public boolean dispatchGenericMotionEvent(MotionEvent ev) {
        if (tutorialShowing()) return super.dispatchGenericMotionEvent(ev);
        int s = ev.getSource();
        if ((s & InputDevice.SOURCE_JOYSTICK) == InputDevice.SOURCE_JOYSTICK) {
            axes.setText(String.format("Axes  LX %+.2f  LY %+.2f  RX %+.2f  RY %+.2f\n      L2 %.2f  R2 %.2f  HAT X %+.0f  HAT Y %+.0f",
                    ev.getAxisValue(MotionEvent.AXIS_X), ev.getAxisValue(MotionEvent.AXIS_Y),
                    ev.getAxisValue(MotionEvent.AXIS_Z), ev.getAxisValue(MotionEvent.AXIS_RZ),
                    Math.max(ev.getAxisValue(MotionEvent.AXIS_LTRIGGER), ev.getAxisValue(MotionEvent.AXIS_BRAKE)),
                    Math.max(ev.getAxisValue(MotionEvent.AXIS_RTRIGGER), ev.getAxisValue(MotionEvent.AXIS_GAS)),
                    ev.getAxisValue(MotionEvent.AXIS_HAT_X), ev.getAxisValue(MotionEvent.AXIS_HAT_Y)));
            return true;
        }
        long now = SystemClock.uptimeMillis();
        if (now - lastMotionLog > 400) {
            lastMotionLog = now;
            add(String.format("MOTION %s x=%.0f y=%.0f scroll=%.1f src=%s", MotionEvent.actionToString(ev.getActionMasked()),
                    ev.getX(), ev.getY(), ev.getAxisValue(MotionEvent.AXIS_VSCROLL), sources(s)));
        }
        return super.dispatchGenericMotionEvent(ev);
    }

    @Override public boolean dispatchTouchEvent(MotionEvent ev) {
        if (ev.getActionMasked() == MotionEvent.ACTION_DOWN)
            add(String.format("TOUCH/CLICK x=%.0f y=%.0f src=%s (hand pinch / controller / mouse)", ev.getX(), ev.getY(), sources(ev.getSource())));
        return super.dispatchTouchEvent(ev);
    }
}
