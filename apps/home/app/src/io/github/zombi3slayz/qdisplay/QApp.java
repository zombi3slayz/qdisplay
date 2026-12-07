package io.github.zombi3slayz.qdisplay;

import android.app.Application;

/** Process start: logging, Team link receiver state, crash handler. */
public class QApp extends Application {
    @Override public void onCreate() {
        super.onCreate();
        L.init(this);
        TeamLink.init(this);
    }
}
