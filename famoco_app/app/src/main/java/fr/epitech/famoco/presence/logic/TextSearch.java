package fr.epitech.famoco.presence.logic;

import java.text.Normalizer;
import java.util.Locale;

/** Recherche d'un étudiant par nom sur le terminal : sans accents ni majuscules (« noe » trouve « Noé »). */
public final class TextSearch {
    private TextSearch() {
    }

    public static String fold(String text) {
        String plain = Normalizer.normalize(text == null ? "" : text, Normalizer.Form.NFD).replaceAll("\\p{M}+", "");
        return plain.toLowerCase(Locale.FRANCE).trim();
    }
}
