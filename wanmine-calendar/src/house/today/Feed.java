package house.today;

import android.content.Context;
import android.util.Log;
import java.io.*;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.*;

/** Reads the Family calendar (read only) and keeps the last good copy for when Wi-Fi is down. */
class Feed {
    private final File link, copy;
    volatile List<Events.Event> events = new ArrayList<Events.Event>();

    Feed(Context c) { link = new File(c.getFilesDir(), "calendar-link.txt"); copy = new File(c.getFilesDir(), "calendar.ics"); }

    private static String read(InputStream in) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream(); byte[] buf = new byte[16384]; int n;
        try { while ((n = in.read(buf)) > 0) b.write(buf, 0, n); } finally { in.close(); }
        return b.toString("UTF-8");
    }

    private void load() {
        if (!copy.exists()) { events = new ArrayList<Events.Event>(); return; }
        try {
            long now = System.currentTimeMillis();
            events = Events.parse(read(new FileInputStream(copy)), now - Events.DAY, now + 10 * Events.DAY);
        } catch (Exception e) { Log.w("Today", "saved copy: " + e.getClass().getSimpleName()); }
    }

    /** Call off the main thread. The link is private, so it is never logged. */
    synchronized boolean refresh() {
        boolean ok = false;
        if (!link.exists()) { copy.delete(); load(); return true; }
        HttpURLConnection h = null;
        try {
            String url = read(new FileInputStream(link)).trim();
            if (!url.startsWith("https://")) throw new IOException("link");
            h = (HttpURLConnection) new URL(url).openConnection();
            h.setConnectTimeout(15000); h.setReadTimeout(30000); h.setUseCaches(false);
            if (h.getResponseCode() != 200) throw new IOException("HTTP " + h.getResponseCode());
            String text = read(h.getInputStream());
            // Only a complete calendar may replace the saved copy.
            if (!text.contains("BEGIN:VCALENDAR") || !text.trim().endsWith("END:VCALENDAR")) throw new IOException("incomplete");
            File tmp = new File(copy.getPath() + ".new");
            FileOutputStream o = new FileOutputStream(tmp);
            try { o.write(text.getBytes("UTF-8")); o.getFD().sync(); } finally { o.close(); }
            ok = tmp.renameTo(copy);
        } catch (Exception e) {
            String m = e.getMessage();
            Log.w("Today", "calendar not refreshed: " + (m != null && m.startsWith("HTTP ") ? m : e.getClass().getSimpleName()));
        } finally { if (h != null) h.disconnect(); }
        load();
        Log.i("Today", "calendar " + (ok ? "refreshed" : "from saved copy") + ", events in range: " + events.size());
        return ok;
    }
}
