package fr.epitech.famoco.presence.ui;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.DialogInterface;
import android.content.Intent;
import android.widget.LinearLayout;
import android.widget.TextView;

import fr.epitech.famoco.presence.DebugTools;
import fr.epitech.famoco.presence.R;
import fr.epitech.famoco.presence.reader.CardReader;
import fr.epitech.famoco.presence.reader.IntentCardReader;

/**
 * Fenêtre « Badgez votre carte encadrant » : lit UNE carte et la rend à l'appelant (v4).
 * L'activité hôte doit transmettre ses onNewIntent à {@link #handleIntent} (lecture NFC par foreground dispatch)
 * et appeler {@link #cancel} dans onPause. En build debug, le panneau de simulation apparaît dans la fenêtre.
 *
 * Le terminal ne vérifie rien : il transmet le badge au serveur, qui seul sait s'il appartient à un encadrant actif.
 */
public final class BadgePrompt implements CardReader.Listener {
    public interface Callback {
        void onBadge(String cardId);
    }

    private final Activity activity;
    private CardReader reader;
    private AlertDialog dialog;
    private TextView status;
    private Callback callback;
    private boolean[] delivered = new boolean[1]; // propre à chaque fenêtre (la fermeture d'Android est différée)

    public BadgePrompt(Activity activity) {
        this.activity = activity;
    }

    public boolean isShowing() {
        return dialog != null && dialog.isShowing();
    }

    public void show(String reason, Callback callback) {
        show(reason, callback, null);
    }

    /** onCancelled : appelé si la fenêtre se ferme SANS badge (Annuler, retour, écran quitté). */
    public void show(String reason, Callback callback, Runnable onCancelled) {
        cancel();
        this.callback = callback;
        final boolean[] mine = new boolean[1];
        final Runnable cancelled = onCancelled;
        this.delivered = mine;
        LinearLayout content = new LinearLayout(activity);
        content.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) (16 * activity.getResources().getDisplayMetrics().density);
        content.setPadding(pad, pad / 2, pad, 0);
        TextView text = new TextView(activity);
        text.setText(activity.getString(R.string.badge_prompt_message, reason));
        text.setTextSize(16);
        status = new TextView(activity);
        status.setTextColor(activity.getColor(R.color.danger));
        content.addView(text);
        content.addView(status);
        reader = DebugTools.createCardReader(activity);
        DebugTools.attachPanel(activity, content, reader); // debug : saisie simulée du badge
        dialog = new AlertDialog.Builder(activity)
                .setTitle(R.string.badge_prompt_title)
                .setView(content)
                .setNegativeButton(R.string.cancel, null)
                .setOnDismissListener(new DialogInterface.OnDismissListener() {
                    @Override
                    public void onDismiss(DialogInterface d) {
                        if (delivered == mine) stopReader(); // pas celui d'une fenêtre ouverte depuis
                        if (!mine[0] && cancelled != null) cancelled.run();
                    }
                })
                .create();
        dialog.show();
        reader.start(this);
    }

    /** À appeler depuis onNewIntent de l'activité hôte. true si la carte était pour cette fenêtre. */
    public boolean handleIntent(Intent intent) {
        return isShowing() && reader instanceof IntentCardReader && ((IntentCardReader) reader).handleIntent(intent);
    }

    public void cancel() {
        if (dialog != null && dialog.isShowing()) dialog.dismiss();
        stopReader();
        dialog = null;
    }

    private void stopReader() {
        if (reader != null) reader.stop();
        reader = null;
    }

    @Override
    public void onCardDetected(String cardId) {
        Callback target = callback;
        callback = null;
        delivered[0] = true; // la fermeture qui suit n'est pas une annulation
        cancel();
        if (target != null) target.onBadge(cardId);
    }

    @Override
    public void onReaderStatus(String problem) {
        if (status != null) status.setText(problem == null ? "" : problem);
    }
}
