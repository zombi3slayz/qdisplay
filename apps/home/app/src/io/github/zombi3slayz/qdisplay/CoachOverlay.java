package io.github.zombi3slayz.qdisplay;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffXfermode;
import android.graphics.Rect;
import android.graphics.RectF;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

/** Full-screen dim with a highlighted hole around the target view, plus a card with Back / Next / Skip. */
final class CoachOverlay extends FrameLayout implements InputInfo.Listener {
    private final BaseActivity act;
    private final Ui.Palette pal;
    private final Dim dim;
    private final LinearLayout card;
    private final TextView stepTxt, title, body, soon, hint, detected, practiceDone;
    private final LinearLayout practiceRow;
    private final TextView back, next, skip;
    private final Handler h = new Handler(Looper.getMainLooper());
    private View target;
    private boolean cardOnTop = false, attached;
    private final boolean[] practiced = new boolean[3];

    private final Runnable tick = new Runnable() { public void run() { if (!attached) return; reposition(); dim.invalidate(); h.postDelayed(this, 120); } };

    CoachOverlay(BaseActivity a) {
        super(a);
        act = a; pal = a.pal;
        setClickable(true); setFocusable(false);
        dim = new Dim(); addView(dim, new LayoutParams(-1, -1));

        card = new LinearLayout(a); card.setOrientation(LinearLayout.VERTICAL);
        card.setBackground(Ui.rect(a, pal.surface, pal.accent, 3));
        int p = Ui.dp(a, 20); card.setPadding(p, p, p, p);
        stepTxt = Ui.text(a, "", 13, pal.sub);
        title = Ui.bold(Ui.text(a, "", 24, pal.text));
        soon = Ui.bold(Ui.text(a, Tutorial.text(a, "tut_coming_soon"), 12, pal.warn));
        body = Ui.text(a, "", 17, pal.text);
        practiceRow = new LinearLayout(a); practiceRow.setGravity(Gravity.CENTER);
        practiceDone = Ui.bold(Ui.text(a, Tutorial.text(a, "tut_practice_done"), 16, pal.ok));
        hint = Ui.text(a, "", 15, pal.accent);
        detected = Ui.text(a, "", 13, pal.sub);
        card.addView(stepTxt); card.addView(title); card.addView(soon); card.addView(body);
        card.addView(practiceRow); card.addView(practiceDone); card.addView(hint); card.addView(detected);
        for (int i = 0; i < 3; i++) {
            final int k = i;
            TextView t = Ui.target(a, pal, Ui.text(a, String.valueOf(i + 1), 28, pal.text));
            t.setGravity(Gravity.CENTER); t.setContentDescription("practice " + (i + 1));
            t.setOnClickListener(v -> { practiced[k] = true; ((TextView) v).setText("✓"); ((TextView) v).setTextColor(pal.ok); updatePractice(); });
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(Ui.dp(a, 96), Ui.dp(a, 96)); lp.setMargins(Ui.dp(a, 10), Ui.dp(a, 12), Ui.dp(a, 10), Ui.dp(a, 8));
            practiceRow.addView(t, lp);
        }
        LinearLayout btns = new LinearLayout(a); btns.setGravity(Gravity.END | Gravity.CENTER_VERTICAL);
        skip = btn(Tutorial.text(a, "tut_skip"), v -> Tutorial.skip(act));
        back = btn(Tutorial.text(a, "tut_back"), v -> Tutorial.prev(act));
        next = btn("", v -> Tutorial.next(act));
        btns.addView(skip); btns.addView(back); btns.addView(next);
        LinearLayout.LayoutParams bl = new LinearLayout.LayoutParams(-1, -2); bl.topMargin = Ui.dp(a, 14);
        card.addView(btns, bl);
        int w = Math.min(Ui.dp(a, 640), (int) (a.getResources().getDisplayMetrics().widthPixels * 0.9f));
        LayoutParams cp = new LayoutParams(w, -2, Gravity.CENTER); cp.setMargins(Ui.dp(a, 16), Ui.dp(a, 16), Ui.dp(a, 16), Ui.dp(a, 16));
        addView(card, cp);
    }

    private TextView btn(String s, OnClickListener l) {
        TextView t = Ui.target(act, pal, Ui.text(act, s, 17, pal.text));
        t.setGravity(Gravity.CENTER); t.setOnClickListener(l); t.setContentDescription(s);
        t.setPadding(Ui.dp(act, 16), Ui.dp(act, 8), Ui.dp(act, 16), Ui.dp(act, 8));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2); lp.leftMargin = Ui.dp(act, 8);
        t.setLayoutParams(lp);
        return t;
    }

    void showStep() {
        Tutorial.Step s = Tutorial.STEPS[Tutorial.idx];
        act.tutorialPrepare(s.id);
        stepTxt.setText(Tutorial.text(act, "tut_step_of", Tutorial.idx + 1, Tutorial.STEPS.length));
        title.setText(Tutorial.text(act, "tut_" + s.id + "_title"));
        body.setText(Tutorial.text(act, "tut_" + s.id + "_body"));
        soon.setVisibility(Tutorial.COMING_SOON.contains(s.id) ? VISIBLE : GONE);
        boolean practice = s.id.equals("practice");
        practiceRow.setVisibility(practice ? VISIBLE : GONE);
        practiceDone.setVisibility(GONE);
        String nextLabel = Tutorial.text(act, Tutorial.idx == Tutorial.STEPS.length - 1 ? "tut_done" : "tut_next");
        next.setText(nextLabel); next.setContentDescription(nextLabel);
        back.setVisibility(Tutorial.idx == 0 ? GONE : VISIBLE);
        skip.setVisibility(Tutorial.idx == Tutorial.STEPS.length - 1 ? GONE : VISIBLE);
        updateHint();
        target = null;
        // Wait a beat for layout (e.g. after switching a settings section), then scroll the target into view.
        h.removeCallbacksAndMessages(null);
        h.postDelayed(() -> {
            target = Tutorial.findTarget(act, s);
            if (target != null) target.requestRectangleOnScreen(new Rect(0, 0, target.getWidth(), target.getHeight()), false);
            reposition();
            next.requestFocus();
            h.post(tick);
        }, 220);
        next.requestFocus();
        TeamLink.screen = act.screenName() + " [tutorial:" + s.id + "]";
        TeamLink.focused = "tutorial_card";
    }

    private void updatePractice() {
        boolean all = practiced[0] && practiced[1] && practiced[2];
        practiceDone.setVisibility(all ? VISIBLE : GONE);
        if (all) next.requestFocus();
    }

    private void updateHint() {
        String src = InputInfo.active;
        hint.setText(Tutorial.text(act, "hint_" + src));
        detected.setText(Tutorial.text(act, "tut_detected", Tutorial.text(act, "src_" + src)));
    }

    @Override public void onSourceChanged(String source) { updateHint(); }

    private void reposition() {
        if (target == null || !target.isShown()) { setGravityIfNeeded(false, true); return; }
        int[] a = new int[2], b = new int[2]; target.getLocationInWindow(a); getLocationInWindow(b);
        float cy = a[1] - b[1] + target.getHeight() / 2f;
        setGravityIfNeeded(cy > getHeight() / 2f, false);
    }

    private void setGravityIfNeeded(boolean top, boolean center) {
        LayoutParams lp = (LayoutParams) card.getLayoutParams();
        int g = center ? Gravity.CENTER : (top ? Gravity.TOP : Gravity.BOTTOM) | Gravity.CENTER_HORIZONTAL;
        if (lp.gravity != g) { lp.gravity = g; card.setLayoutParams(lp); }
    }

    void onAttach() { attached = true; InputInfo.addListener(this); h.post(tick); }
    void onDetach() { attached = false; InputInfo.removeListener(this); h.removeCallbacksAndMessages(null); }

    private final class Dim extends View {
        private final Paint dimPaint = new Paint(), clear = new Paint(Paint.ANTI_ALIAS_FLAG), stroke = new Paint(Paint.ANTI_ALIAS_FLAG);
        Dim(){ super(act);
            dimPaint.setColor(pal.light ? 0xB0000000 : 0xCC000000);
            clear.setXfermode(new PorterDuffXfermode(PorterDuff.Mode.CLEAR));
            stroke.setStyle(Paint.Style.STROKE); stroke.setColor(pal.accent); stroke.setStrokeWidth(Ui.dp(act, 4));
            setLayerType(LAYER_TYPE_HARDWARE, null);
        }
        @Override protected void onDraw(Canvas c) {
            int sc = c.saveLayer(0, 0, getWidth(), getHeight(), null);
            c.drawRect(0, 0, getWidth(), getHeight(), dimPaint);
            if (target != null && target.isShown()) {
                int[] a = new int[2], b = new int[2]; target.getLocationInWindow(a); getLocationInWindow(b);
                int m = Ui.dp(act, 8);
                RectF r = new RectF(a[0] - b[0] - m, a[1] - b[1] - m, a[0] - b[0] + target.getWidth() + m, a[1] - b[1] + target.getHeight() + m);
                r.intersect(0, 0, getWidth(), getHeight());
                float rad = Ui.dp(act, 18);
                c.drawRoundRect(r, rad, rad, clear);
                c.restoreToCount(sc);
                c.drawRoundRect(r, rad, rad, stroke);
            } else c.restoreToCount(sc);
        }
    }
}
