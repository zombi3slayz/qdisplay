package io.github.zombi3slayz.qdisplay;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/**
 * adb shell am broadcast -a io.github.zombi3slayz.qdisplay.TEAMLINK_SNAPSHOT -p io.github.zombi3slayz.qdisplay   (one status.json write, no continuous logging)
 * adb shell am broadcast -a io.github.zombi3slayz.qdisplay.TEAMLINK_ON   -p io.github.zombi3slayz.qdisplay
 * adb shell am broadcast -a io.github.zombi3slayz.qdisplay.TEAMLINK_OFF  -p io.github.zombi3slayz.qdisplay
 */
public class TeamLinkReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context c, Intent i) {
        String a = i == null ? null : i.getAction();
        if (a == null) return;
        TeamLink.init(c);
        switch (a) {
            case TeamLink.ACTION_SNAPSHOT: TeamLink.snapshotNow(c); break;
            case TeamLink.ACTION_ON: TeamLink.setEnabled(c, true, "broadcast"); TeamLink.snapshotNow(c); break;
            case TeamLink.ACTION_OFF: TeamLink.setEnabled(c, false, "broadcast"); break;
            default: break;
        }
    }
}
