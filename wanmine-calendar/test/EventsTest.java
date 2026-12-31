package house.today;
import java.text.SimpleDateFormat;
import java.util.*;
public class EventsTest {
    static int bad = 0;
    static long at(String s) throws Exception { return new SimpleDateFormat("yyyy-MM-dd HH:mm").parse(s).getTime(); }
    static String ev(String body) { return "BEGIN:VEVENT\r\nDTSTAMP:20261231T000000Z\r\n" + body + "\r\nEND:VEVENT\r\n"; }
    static String NY = ";TZID=America/New_York:";
    static String cal(String... evs) { StringBuilder b = new StringBuilder("BEGIN:VCALENDAR\r\nPRODID:-//Google Inc//Google Calendar 70.9054//EN\r\nVERSION:2.0\r\nX-WR-TIMEZONE:America/New_York\r\nBEGIN:VTIMEZONE\r\nTZID:America/New_York\r\nBEGIN:DAYLIGHT\r\nTZOFFSETFROM:-0500\r\nTZOFFSETTO:-0400\r\nTZNAME:EDT\r\nDTSTART:19700308T020000\r\nRRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU\r\nEND:DAYLIGHT\r\nBEGIN:STANDARD\r\nTZOFFSETFROM:-0400\r\nTZOFFSETTO:-0500\r\nTZNAME:EST\r\nDTSTART:19701101T020000\r\nRRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU\r\nEND:STANDARD\r\nEND:VTIMEZONE\r\n"); for (String e : evs) b.append(e); return b + "END:VCALENDAR\r\n"; }
    static void check(String name, String cal, String now, String want) throws Exception {
        long n = at(now); String got = Events.sentence(Events.parse(cal, n - Events.DAY, n + 10 * Events.DAY), n).replace("\n", " | ");
        boolean ok = got.equals(want); if (!ok) bad++;
        System.out.println((ok ? "ok   " : "FAIL ") + name + ": " + got + (ok ? "" : "   WANTED " + want));
    }
    static void night(String name, String cal, String now, boolean want) throws Exception {
        long n = at(now); boolean got = Events.isNight(Events.parse(cal, n - Events.DAY, n + 10 * Events.DAY), n);
        if (got != want) bad++;
        System.out.println((got == want ? "ok   " : "FAIL ") + "night? " + name + ": " + got);
    }
    public static void main(String[] a) throws Exception {
        TimeZone.setDefault(TimeZone.getTimeZone("America/New_York"));
        String game = ev("UID:1\r\nDTSTART:20261231T010000Z\r\nDTEND:20261231T020000Z\r\nSUMMARY:game night "), tv = ev("UID:2\r\nDTSTART:20261231T020000Z\r\nDTEND:20261231T030000Z\r\nSUMMARY:Watch TV");
        String dentist = ev("UID:3\r\nDTSTART:20270104T160000Z\r\nDTEND:20270104T170000Z\r\nSUMMARY:Dentist (A + B)\\, bring your card"), eye = ev("UID:4\r\nDTSTART:20270108T173000Z\r\nDTEND:20270108T183000Z\r\nSUMMARY:Eye doctor in town");
        String art = ev("UID:5\r\nDTSTART;VALUE=DATE:20270202\r\nDTEND;VALUE=DATE:20270203\r\nRRULE:FREQ=WEEKLY;BYDAY=TU,TH\r\nEXDATE;VALUE=DATE:20270302\r\nSUMMARY:Art class"), lunch = ev("UID:6\r\nDTSTART:20270202T174500Z\r\nDTEND:20270202T180000Z\r\nSUMMARY:Lunch\\, with Sam (A)");
        String all = cal(game, tv, dentist, eye, art, lunch);
        check("tonight", all, "2026-12-30 19:30", "Game night | Today at 8:00 in the evening");
        check("during", all, "2026-12-30 20:10", "Game night | Now");
        check("next after it ends", all, "2026-12-30 21:00", "Watch TV | Now");
        check("few days ahead", all, "2026-12-31 09:00", "Dentist (A + B), bring your card | Monday at 11:00 in the morning");
        check("day before", all, "2027-01-03 09:00", "Dentist (A + B), bring your card | Tomorrow at 11:00 in the morning");
        check("half past noon", all, "2027-01-07 23:30", "Eye doctor in town | Tomorrow at 12:30 in the afternoon");
        check("nothing within 6 days", all, "2027-01-10 09:00", "");
        check("same weekday next week stays hidden", all, "2027-01-01 09:00", "Dentist (A + B), bring your card | Monday at 11:00 in the morning");
        check("timed beats all-day", all, "2027-02-02 08:00", "Lunch, with Sam (A) | Today at 12:45 in the afternoon");
        check("then all-day", all, "2027-02-02 14:00", "Art class | Today");
        check("all-day gone next day", all, "2027-02-03 00:01", "Art class | Tomorrow");
        check("skipped date", all, "2027-03-01 09:00", "Art class | Thursday");
        String weekly = ev("UID:7\r\nDTSTART" + NY + "20270301T090000\r\nDTEND" + NY + "20270301T100000\r\nRRULE:FREQ=WEEKLY\r\nSUMMARY:Exercise class");
        check("repeat before clocks change", cal(weekly), "2027-03-07 12:00", "Exercise class | Tomorrow at 9:00 in the morning");
        check("repeat after clocks change", cal(weekly), "2027-03-14 12:00", "Exercise class | Tomorrow at 9:00 in the morning");
        check("day count over clock change", cal(weekly), "2027-03-13 23:30", "Exercise class | Monday at 9:00 in the morning");
        String movedOne = ev("UID:7\r\nRECURRENCE-ID" + NY + "20270308T090000\r\nDTSTART" + NY + "20270309T140000\r\nDTEND" + NY + "20270309T150000\r\nSUMMARY:Exercise class");
        check("one date moved", cal(weekly, movedOne), "2027-03-08 07:00", "Exercise class | Tomorrow at 2:00 in the afternoon");
        check("cancelled", cal(ev("UID:8\r\nSTATUS:CANCELLED\r\nDTSTART:20270104T160000Z\r\nSUMMARY:Gone")), "2027-01-04 08:00", "");
        check("no end time", cal(ev("UID:9\r\nDTSTART:20270104T160000Z\r\nSUMMARY:Call Sam")), "2027-01-04 11:05", "Call Sam | Now");
        check("several-day visit", cal(ev("UID:10\r\nDTSTART;VALUE=DATE:20270104\r\nDTEND;VALUE=DATE:20270107\r\nSUMMARY:Sam is staying")), "2027-01-05 10:00", "Sam is staying | Today");
        check("one broken event", cal(ev("UID:11\r\nDTSTART:garbage\r\nSUMMARY:Broken"), dentist), "2027-01-04 08:00", "Dentist (A + B), bring your card | Today at 11:00 in the morning");
        check("empty calendar", cal(), "2027-01-04 08:00", "");
        night("8:59 pm", all, "2026-12-30 20:59", false);
        night("event 9 to 10, at 9:00", all, "2026-12-30 21:00", false);
        night("still on at 9:59", all, "2026-12-30 21:59", false);
        night("over at 10:00", all, "2026-12-30 22:00", true);
        night("nothing on, 9:00", all, "2026-12-31 21:00", true);
        night("6:59 am", all, "2026-12-31 06:59", true);
        night("7:00 am", all, "2026-12-31 07:00", false);
        night("all-day event does not hold it", all, "2027-02-04 21:00", true);
        night("tomorrow's event does not hold it", all, "2027-01-03 21:00", true);
        String late = ev("UID:20\r\nDTSTART" + NY + "20270104T223000\r\nDTEND" + NY + "20270105T013000\r\nSUMMARY:Party");
        night("later event, 9:15", cal(late), "2027-01-04 21:15", false);
        night("runs past midnight", cal(late), "2027-01-05 00:01", true);
        System.out.println(bad == 0 ? "ALL PASSED" : bad + " FAILED"); System.exit(bad);
    }
}
