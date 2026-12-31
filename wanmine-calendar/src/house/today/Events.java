package house.today;

import biweekly.Biweekly;
import biweekly.ICalendar;
import biweekly.component.VEvent;
import biweekly.util.ICalDate;
import biweekly.util.com.google.ical.compat.javautil.DateIterator;
import java.text.SimpleDateFormat;
import java.util.*;

/** Turns calendar text into one plain sentence. No Android classes here, so it can be tested on a computer. */
public class Events {
    static final long DAY = 86400000L;
    /** Six days ahead at most, so a weekday name always means the coming one. */
    static final int DAYS_AHEAD = 6;

    static class Event {
        final long start, end; final String title; final boolean allDay;
        Event(long s, long e, String t, boolean a) { start = s; end = e; title = t; allDay = a; }
    }

    static List<Event> parse(String text, long from, long to) {
        List<Event> out = new ArrayList<Event>();
        for (ICalendar cal : Biweekly.parse(text).all()) {
            Set<String> moved = new HashSet<String>();
            for (VEvent e : cal.getEvents()) if (e.getRecurrenceId() != null && e.getRecurrenceId().getValue() != null) moved.add(uid(e) + e.getRecurrenceId().getValue().getTime());
            for (VEvent e : cal.getEvents()) {
                try { expand(cal, e, moved, from, to, out); } catch (RuntimeException bad) { /* one odd event must not hide the others */ }
            }
        }
        Collections.sort(out, new Comparator<Event>() {
            @Override public int compare(Event a, Event b) { return a.start < b.start ? -1 : a.start > b.start ? 1 : 0; }
        });
        return out;
    }

    private static String uid(VEvent e) { return e.getUid() == null ? "" : e.getUid().getValue() + "|"; }

    private static void expand(ICalendar cal, VEvent e, Set<String> moved, long from, long to, List<Event> out) {
        if (e.getStatus() != null && e.getStatus().isCancelled()) return;
        if (e.getDateStart() == null || e.getDateStart().getValue() == null) return;
        String title = e.getSummary() == null || e.getSummary().getValue() == null ? "" : e.getSummary().getValue().trim().replaceAll("\\s+", " ");
        if (title.isEmpty()) return;
        ICalDate start = e.getDateStart().getValue();
        boolean allDay = !start.hasTime();
        long length = e.getDateEnd() != null && e.getDateEnd().getValue() != null ? e.getDateEnd().getValue().getTime() - start.getTime()
                : e.getDuration() != null && e.getDuration().getValue() != null ? e.getDuration().getValue().toMillis() : allDay ? DAY : 0;
        if (e.getRecurrenceId() != null || (e.getRecurrenceRule() == null && e.getRecurrenceDates().isEmpty())) { add(out, start.getTime(), length, title, allDay, from, to); return; }
        TimeZone tz = null;
        if (!allDay && cal.getTimezoneInfo().getTimezone(e.getDateStart()) != null) tz = cal.getTimezoneInfo().getTimezone(e.getDateStart()).getTimeZone();
        if (tz == null) tz = allDay ? TimeZone.getDefault() : TimeZone.getTimeZone("UTC");
        DateIterator it = e.getDateIterator(tz);
        it.advanceTo(new Date(from - Math.max(0, length)));
        for (int guard = 0; it.hasNext() && guard < 500; guard++) {
            long s = it.next().getTime();
            if (s >= to) break;
            if (!moved.contains(uid(e) + s)) add(out, s, length, title, allDay, from, to);
        }
    }

    private static void add(List<Event> out, long s, long length, String title, boolean allDay, long from, long to) {
        if (s < to && s + Math.max(length, 1) > from) out.add(new Event(s, s + length, title, allDay));
    }

    private static Calendar midnight(long t) {
        Calendar c = Calendar.getInstance(); c.setTimeInMillis(t);
        c.set(Calendar.HOUR_OF_DAY, 0); c.set(Calendar.MINUTE, 0); c.set(Calendar.SECOND, 0); c.set(Calendar.MILLISECOND, 0);
        return c;
    }

    /** Whole calendar days between two moments; rounding absorbs the 23 and 25 hour days when clocks change. */
    static int daysBetween(long now, long then) { return Math.round((midnight(then).getTimeInMillis() - midnight(now).getTimeInMillis()) / (float) DAY); }

    static final int NIGHT_FROM = 21, NIGHT_TO = 7;

    /** Past its end, but always shown for at least 15 minutes. */
    static boolean over(Event e, long now) { return e.allDay ? e.end <= now : now >= Math.max(e.end, e.start + 15 * 60000L); }

    /** Night starts at 9, or later when something timed is still on or still to come today. Never later than midnight. */
    static boolean isNight(List<Event> events, long now) {
        Calendar c = Calendar.getInstance(); c.setTimeInMillis(now);
        int h = c.get(Calendar.HOUR_OF_DAY);
        if (h < NIGHT_TO) return true;
        if (h < NIGHT_FROM) return false;
        for (Event e : events) if (!e.allDay && daysBetween(now, e.start) == 0 && !over(e, now)) return false;
        return true;
    }

    /** "Title\nWhen", or "" when nothing is coming up. Timed events win over all-day ones on the same day. */
    static String sentence(List<Event> events, long now) {
        Event best = null; int bestDay = 99;
        for (Event e : events) {
            if (over(e, now)) continue;
            int day = Math.max(0, daysBetween(now, e.start));
            if (day > DAYS_AHEAD) continue;
            if (best == null || day < bestDay || (day == bestDay && best.allDay && !e.allDay)) { best = e; bestDay = day; }
        }
        if (best == null) return "";
        String title = best.title.substring(0, 1).toUpperCase(Locale.US) + best.title.substring(1);
        if (!best.allDay && best.start <= now) return title + "\nNow";
        String day = bestDay == 0 ? "Today" : bestDay == 1 ? "Tomorrow" : new SimpleDateFormat("EEEE", Locale.US).format(new Date(best.start));
        if (best.allDay) return title + "\n" + day;
        Calendar c = Calendar.getInstance(); c.setTimeInMillis(best.start);
        int h = c.get(Calendar.HOUR_OF_DAY);
        String time = new SimpleDateFormat("h:mm", Locale.US).format(new Date(best.start));
        return title + "\n" + day + " at " + time + (h < 12 ? " in the morning" : h < 17 ? " in the afternoon" : h < 21 ? " in the evening" : " at night");
    }
}
