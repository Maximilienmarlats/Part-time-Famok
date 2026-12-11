package fr.epitech.famoco.presence.logic;

import fr.epitech.famoco.presence.api.Models;

import java.util.List;

/** Présélection sur l'écran de choix : l'activité suggérée par le serveur, sinon aucune. */
public final class ActivitySelection {
    private ActivitySelection() {
    }

    public static int defaultIndex(List<Models.RoomActivity> activities) {
        for (int i = 0; i < activities.size(); i++) {
            if (activities.get(i).suggested && !activities.get(i).isCallClosed()) return i;
        }
        return -1; // pas de devinette : l'utilisateur choisit
    }

    public static boolean canStart(Models.RoomActivity activity) {
        return activity != null && !activity.isCallClosed();
    }
}
