package fr.epitech.famoco.presence.logic;

import java.util.Calendar;
import java.util.Locale;
import java.util.TimeZone;

/**
 * Dates ISO 8601 échangées avec l'API. java.time n'existe pas sur Android 6 (API 26+),
 * et SimpleDateFormat n'y connaît pas le motif "X" (API 24+) : lecture et écriture manuelles.
 */
public final class Times {
    private Times() {
    }

    /** "2026-10-05T05:00:00Z", "2026-10-05T05:00:00.123456Z" ou "...+04:00" -> millisecondes epoch. */
    public static long parse(String iso) {
        if (iso == null || iso.length() < 19) throw new IllegalArgumentException("Date invalide : " + iso);
        Calendar c = Calendar.getInstance(TimeZone.getTimeZone("UTC"), Locale.US);
        c.clear();
        c.set(Integer.parseInt(iso.substring(0, 4)), Integer.parseInt(iso.substring(5, 7)) - 1,
                Integer.parseInt(iso.substring(8, 10)), Integer.parseInt(iso.substring(11, 13)),
                Integer.parseInt(iso.substring(14, 16)), Integer.parseInt(iso.substring(17, 19)));
        long millis = c.getTimeInMillis();
        int i = 19;
        if (i < iso.length() && iso.charAt(i) == '.') {
            int start = ++i;
            while (i < iso.length() && Character.isDigit(iso.charAt(i))) i++;
            String fraction = (iso.substring(start, i) + "000").substring(0, 3);
            millis += Integer.parseInt(fraction);
        }
        String zone = iso.substring(i);
        if (zone.isEmpty() || zone.equals("Z")) return millis;
        if (zone.length() == 6 && (zone.charAt(0) == '+' || zone.charAt(0) == '-') && zone.charAt(3) == ':') {
            int minutes = Integer.parseInt(zone.substring(1, 3)) * 60 + Integer.parseInt(zone.substring(4, 6));
            return millis - (zone.charAt(0) == '+' ? 1 : -1) * minutes * 60000L;
        }
        throw new IllegalArgumentException("Fuseau invalide : " + iso);
    }

    /** Millisecondes -> "HH:mm" dans le fuseau donné (celui du terminal en production). */
    public static String hourMinute(long millis, TimeZone zone) {
        Calendar c = Calendar.getInstance(zone, Locale.FRANCE);
        c.setTimeInMillis(millis);
        return String.format(Locale.FRANCE, "%02d:%02d", c.get(Calendar.HOUR_OF_DAY), c.get(Calendar.MINUTE));
    }

    public static String range(String startIso, String endIso, TimeZone zone) {
        return hourMinute(parse(startIso), zone) + " – " + hourMinute(parse(endIso), zone);
    }

    /** Millisecondes -> "2026-10-05T05:00:00Z". */
    public static String utcIso(long millis) {
        Calendar c = Calendar.getInstance(TimeZone.getTimeZone("UTC"), Locale.US);
        c.setTimeInMillis(millis);
        return String.format(Locale.US, "%04d-%02d-%02dT%02d:%02d:%02dZ", c.get(Calendar.YEAR), c.get(Calendar.MONTH) + 1,
                c.get(Calendar.DAY_OF_MONTH), c.get(Calendar.HOUR_OF_DAY), c.get(Calendar.MINUTE), c.get(Calendar.SECOND));
    }

    /** Début (minuit) de la journée locale contenant `millis`, décalée de `dayOffset` jours. */
    public static long startOfDay(long millis, int dayOffset, TimeZone zone) {
        Calendar c = Calendar.getInstance(zone, Locale.FRANCE);
        c.setTimeInMillis(millis);
        c.set(Calendar.HOUR_OF_DAY, 0);
        c.set(Calendar.MINUTE, 0);
        c.set(Calendar.SECOND, 0);
        c.set(Calendar.MILLISECOND, 0);
        c.add(Calendar.DAY_OF_MONTH, dayOffset);
        return c.getTimeInMillis();
    }

    /** {début, fin} ISO UTC de la journée locale : fenêtre envoyée à GET /famocos/{id}/activities. */
    public static String[] dayWindow(long millis, int dayOffset, TimeZone zone) {
        long start = startOfDay(millis, dayOffset, zone);
        long end = startOfDay(millis, dayOffset + 1, zone); // gère aussi les jours de 23 h / 25 h
        return new String[]{utcIso(start), utcIso(end)};
    }
}
