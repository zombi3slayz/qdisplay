package io.github.zombi3slayz.qdisplay;

import android.view.InputDevice;
import android.view.KeyEvent;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;

/** Classifies input devices (hand / controller / gamepad / keyboard / mouse / pointer) and remembers the active one. */
final class InputInfo {
    interface Listener { void onSourceChanged(String source); }
    private static final List<Listener> LISTENERS = new CopyOnWriteArrayList<>();
    static volatile String active = "unknown";      // rich: hand, controller, gamepad, keyboard, mouse, pointer, unknown
    static volatile String activeDevice = "";

    /** Best-effort. Quest does not document how hand/controller pointers appear, so names are used as hints. */
    static String classify(InputDevice d, int src, boolean isKey) {
        String n = d == null || d.getName() == null ? "" : d.getName().toLowerCase();
        if (n.contains("hand")) return "hand";
        if (n.contains("touch controller") || n.contains("oculus") || n.contains("meta quest") || (n.contains("quest") && n.contains("controller")) || n.contains("vrcontroller")) return "controller";
        if ((src & InputDevice.SOURCE_GAMEPAD) == InputDevice.SOURCE_GAMEPAD || (src & InputDevice.SOURCE_JOYSTICK) == InputDevice.SOURCE_JOYSTICK) return "gamepad";
        if ((src & InputDevice.SOURCE_MOUSE) == InputDevice.SOURCE_MOUSE) return "mouse";
        if ((src & InputDevice.SOURCE_KEYBOARD) == InputDevice.SOURCE_KEYBOARD && isKey) return "keyboard";
        if ((src & (InputDevice.SOURCE_TOUCHSCREEN | InputDevice.SOURCE_TOUCHPAD)) != 0 || !isKey) return "pointer"; // hand pinch or controller ray (can't tell)
        return "unknown";
    }

    static void note(String source, String deviceName) {
        activeDevice = deviceName == null ? "" : deviceName;
        if (!source.equals(active)) { active = source; for (Listener l : LISTENERS) l.onSourceChanged(source); }
    }
    static void addListener(Listener l) { LISTENERS.add(l); }
    static void removeListener(Listener l) { LISTENERS.remove(l); }

    /** Value for the Team link contract: hand, controller, gamepad, keyboard or unknown. */
    static String contractSource() {
        switch (active) { case "hand": case "controller": case "gamepad": case "keyboard": return active; default: return "unknown"; }
    }

    static List<String> gamepads() {
        List<String> out = new ArrayList<>();
        for (int id : InputDevice.getDeviceIds()) {
            InputDevice d = InputDevice.getDevice(id);
            if (d == null || d.isVirtual()) continue;
            int s = d.getSources();
            if (((s & InputDevice.SOURCE_GAMEPAD) == InputDevice.SOURCE_GAMEPAD || (s & InputDevice.SOURCE_JOYSTICK) == InputDevice.SOURCE_JOYSTICK)
                    && classify(d, s, false).equals("gamepad")) out.add(d.getName());
        }
        return out;
    }

    /** Key name that is safe to share: letters/digits/symbols are redacted so typed text can't leak. */
    static String safeKeyName(int code) {
        if ((code >= KeyEvent.KEYCODE_A && code <= KeyEvent.KEYCODE_Z) || (code >= KeyEvent.KEYCODE_0 && code <= KeyEvent.KEYCODE_9)
                || (code >= KeyEvent.KEYCODE_NUMPAD_0 && code <= KeyEvent.KEYCODE_NUMPAD_9)
                || (code >= KeyEvent.KEYCODE_COMMA && code <= KeyEvent.KEYCODE_SLASH && code != KeyEvent.KEYCODE_ALT_LEFT && code != KeyEvent.KEYCODE_ALT_RIGHT
                    && code != KeyEvent.KEYCODE_SHIFT_LEFT && code != KeyEvent.KEYCODE_SHIFT_RIGHT && code != KeyEvent.KEYCODE_TAB && code != KeyEvent.KEYCODE_SPACE
                    && code != KeyEvent.KEYCODE_SYM && code != KeyEvent.KEYCODE_EXPLORER && code != KeyEvent.KEYCODE_ENVELOPE && code != KeyEvent.KEYCODE_ENTER
                    && code != KeyEvent.KEYCODE_DEL)) return "CHAR_KEY(redacted)";
        return KeyMap.name(code);
    }
}
