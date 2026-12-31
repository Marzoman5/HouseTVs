package house.today;

import android.content.Context;
import android.graphics.*;
import android.text.*;
import android.view.View;
import java.text.SimpleDateFormat;
import java.util.*;

/** Draws the whole screen on a fixed 1078 x 674 layout, scaled to fit. */
public class TodayView extends View {
    static final float W = 1078, H = 674;
    private final TextPaint p = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    private final Typeface bold = Typeface.create("sans-serif", Typeface.BOLD), medium = Typeface.create("sans-serif-medium", Typeface.NORMAL);
    String message = "";
    boolean night;

    public TodayView(Context c) { super(c); }

    static String part(int h) { return h < 12 ? "Morning" : h < 17 ? "Afternoon" : "Evening"; }

    private void line(Canvas c, String s, float top, float size, int color, Typeface f) {
        p.setTypeface(f); p.setTextSize(size); p.setColor(color); p.setTextAlign(Paint.Align.CENTER);
        float w = p.measureText(s);
        if (w > W - 60) p.setTextSize(size * (W - 60) / w);
        c.drawText(s, W / 2, top + size * .8f, p);
    }

    private static String f(String pattern, Date d) { return new SimpleDateFormat(pattern, Locale.US).format(d); }

    @Override protected void onDraw(Canvas c) {
        Calendar now = Calendar.getInstance();
        Date d = now.getTime();
        int h = now.get(Calendar.HOUR_OF_DAY), ink = 0xFF14211D, green = 0xFF14463A, amber = 0xFFC98A4B;
        // After a power cut the clock can be wrong until Wi-Fi returns. A wrong day is worse than none.
        boolean clockOk = now.get(Calendar.YEAR) >= 2026;
        boolean night = clockOk && this.night;
        c.drawColor(night ? Color.BLACK : 0xFFFFFDF5);
        float s = Math.min(getWidth() / W, getHeight() / H);
        c.translate((getWidth() - W * s) / 2, (getHeight() - H * s) / 2);
        c.scale(s, s);
        if (!clockOk) { line(c, "One moment", 270, 110, ink, bold); return; }
        if (night) {
            line(c, "It is night time", 150, 84, amber, bold);
            line(c, f("h:mm a", d), 270, 180, amber, bold);
            line(c, "Time to be in bed", 480, 60, amber, medium);
            return;
        }
        if (message.isEmpty()) {
            line(c, f("EEEE", d), 70, 180, ink, bold);
            line(c, part(h), 262, 98, green, bold);
            line(c, f("h:mm a", d), 390, 140, ink, bold);
            line(c, f("MMMM d, yyyy", d), 550, 62, ink, medium);
            return;
        }
        line(c, f("EEEE", d), 34, 132, ink, bold);
        line(c, part(h), 176, 64, green, bold);
        line(c, f("h:mm a", d), 258, 110, ink, bold);
        line(c, f("MMMM d, yyyy", d), 376, 46, ink, medium);
        p.setTypeface(bold); p.setTextAlign(Paint.Align.LEFT);
        float size = 56; StaticLayout l;
        do { p.setTextSize(size); l = new StaticLayout(message, p, 900, Layout.Alignment.ALIGN_CENTER, 1.05f, 0, false); size -= 2; } while (l.getHeight() > 170 && size > 30);
        p.setColor(green); c.drawRoundRect(48, 444, W - 48, 648, 20, 20, p);
        p.setColor(Color.WHITE); c.translate((W - 900) / 2, 546 - l.getHeight() / 2f); l.draw(c);
    }
}
