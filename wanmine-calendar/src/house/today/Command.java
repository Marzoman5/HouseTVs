package house.today;

import android.content.*;

/** Laptop only: adb shell am broadcast -n house.today/.Command  (read the calendar again now) */
public class Command extends BroadcastReceiver {
    @Override public void onReceive(Context c, Intent i) {
        if (MainActivity.live != null) MainActivity.live.refreshSoon(0);
        setResultData("refreshing");
    }
}
