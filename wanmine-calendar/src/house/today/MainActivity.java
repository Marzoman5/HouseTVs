package house.today;

import android.app.*;
import android.content.*;
import android.os.*;
import android.provider.Settings;
import android.view.*;

public class MainActivity extends Activity {
    static MainActivity live;
    private static final long RETURN_AFTER = 10 * 60 * 1000;
    private static final long REFRESH_EVERY = 2 * 60 * 1000, RETRY_AFTER = 60 * 1000;
    private final Handler handler = new Handler();
    private HandlerThread worker;
    private Handler background;
    private Feed feed;
    private TodayView view;
    private boolean leaving;
    private int corner1, corner2;
    private long firstTap;

    private final BroadcastReceiver refresh = new BroadcastReceiver() {
        @Override public void onReceive(Context c, Intent i) {
            show();
            if (!Intent.ACTION_TIME_TICK.equals(i.getAction())) refreshSoon(3000);
        }
    };
    private final Runnable readCalendar = new Runnable() {
        @Override public void run() {
            boolean ok = false;
            try { ok = feed.refresh(); } catch (RuntimeException e) { android.util.Log.w("Today", "refresh", e); }
            background.removeCallbacks(this);
            background.postDelayed(this, ok ? REFRESH_EVERY : RETRY_AFTER);
            handler.post(new Runnable() { @Override public void run() { show(); } });
        }
    };

    void refreshSoon(long delay) { background.removeCallbacks(readCalendar); background.postDelayed(readCalendar, delay); }

    /** Whoever is setting things up may walk away, so the day screen always comes back. */
    private final Runnable comeBack = new Runnable() {
        @Override public void run() { 
            // A power button press must not leave them with a black screen.
            ((PowerManager) getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.SCREEN_BRIGHT_WAKE_LOCK | PowerManager.ACQUIRE_CAUSES_WAKEUP, "today:wake").acquire(3000);
            // Wanmine is also a home app; only moving our own task brings us in front of it.
            ((ActivityManager) getSystemService(ACTIVITY_SERVICE)).moveTaskToFront(getTaskId(), 0);
            startActivity(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        }
    };

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON | WindowManager.LayoutParams.FLAG_DISMISS_KEYGUARD
                | WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED | WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON);
        view = new TodayView(this);
        setContentView(view);
        live = this;
        feed = new Feed(this);
        worker = new HandlerThread("calendar");
        worker.start();
        background = new Handler(worker.getLooper());
        IntentFilter f = new IntentFilter(Intent.ACTION_TIME_TICK);
        f.addAction(Intent.ACTION_TIME_CHANGED);
        f.addAction(Intent.ACTION_TIMEZONE_CHANGED);
        f.addAction(android.net.ConnectivityManager.CONNECTIVITY_ACTION);
        registerReceiver(refresh, f);
        refreshSoon(0);
    }

    @Override protected void onDestroy() { if (live == this) live = null; unregisterReceiver(refresh); handler.removeCallbacks(comeBack); worker.quit(); super.onDestroy(); }

    @Override protected void onResume() {
        super.onResume();
        handler.removeCallbacks(comeBack);
        leaving = false;
        show();
    }

    /** Something covered the screen (or the power button was pressed) and it was not the family menu: come straight back. */
    @Override protected void onStop() {
        super.onStop();
        if (!leaving) handler.postDelayed(comeBack, 5000);
    }

    @Override public void onWindowFocusChanged(boolean has) { super.onWindowFocusChanged(has); if (has) hideBars(); }

    private void hideBars() {
        view.setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
    }

    void show() {
        long now = System.currentTimeMillis();
        view.message = Events.sentence(feed.events, now);
        view.night = Events.isNight(feed.events, now);
        WindowManager.LayoutParams a = getWindow().getAttributes();
        float want = view.night ? 0.02f : WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE;
        if (a.screenBrightness != want) { a.screenBrightness = want; getWindow().setAttributes(a); }
        view.invalidate();
    }

    @Override public void onBackPressed() {}

    /** Family menu: 5 taps in the top-left corner, then 5 in the bottom-right, within 15 seconds. */
    @Override public boolean dispatchTouchEvent(MotionEvent e) {
        if (e.getActionMasked() == MotionEvent.ACTION_DOWN) {
            long now = SystemClock.elapsedRealtime();
            if (now - firstTap > 15000) { corner1 = corner2 = 0; firstTap = now; }
            float w = view.getWidth() * .16f, h = view.getHeight() * .22f;
            if (e.getX() < w && e.getY() < h) { if (corner1 == 0) firstTap = now; corner1++; corner2 = 0; }
            else if (corner1 >= 5 && e.getX() > view.getWidth() - w && e.getY() > view.getHeight() - h) { if (++corner2 >= 5) { corner1 = corner2 = 0; menu(); } }
            else corner1 = corner2 = 0;
        }
        return super.dispatchTouchEvent(e);
    }

    private void menu() {
        final AlertDialog d = new AlertDialog.Builder(this).setTitle("Family menu").setItems(new String[]{"Wi-Fi settings", "All settings", "Connect to laptop", "Open Wanmine", "Back to the day screen"},
            new DialogInterface.OnClickListener() {
                @Override public void onClick(DialogInterface x, int i) {
                    if (i == 0) leave(new Intent(Settings.ACTION_WIFI_SETTINGS));
                    else if (i == 1) leave(new Intent(Settings.ACTION_SETTINGS));
                    else if (i == 2) connectLaptop();
                    else if (i == 3) leave(getPackageManager().getLaunchIntentForPackage("com.hxzl.wanminedev"));
                }
            }).create();
        d.setOnDismissListener(new DialogInterface.OnDismissListener() {
            @Override public void onDismiss(DialogInterface x) { hideBars(); }
        });
        d.show();
        handler.postDelayed(new Runnable() { @Override public void run() { if (d.isShowing()) d.dismiss(); } }, 30000);
    }

    /** Wanmine switches USB debugging off whenever it starts; this puts it back (permission granted once over adb). */
    private void connectLaptop() {
        String said = "Ready. Plug in the USB cable.";
        try {
            Settings.Global.putInt(getContentResolver(), Settings.Global.ADB_ENABLED, 0);
            Settings.Global.putInt(getContentResolver(), Settings.Global.ADB_ENABLED, 1);
        } catch (SecurityException e) { said = "Not allowed yet. Use All settings, Developer options."; }
        android.widget.Toast.makeText(this, said, android.widget.Toast.LENGTH_LONG).show();
    }

    private void leave(Intent i) {
        if (i == null) return;
        leaving = true;
        startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        handler.postDelayed(comeBack, RETURN_AFTER);
    }
}
