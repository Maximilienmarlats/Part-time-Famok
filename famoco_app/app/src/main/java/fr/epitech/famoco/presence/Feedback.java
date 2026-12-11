package fr.epitech.famoco.presence;

import android.content.Context;
import android.media.AudioManager;
import android.media.ToneGenerator;
import android.os.Vibrator;

/** Son + vibration : l'étudiant sait si sa carte est acceptée sans lire l'écran. */
public final class Feedback {
    private final ToneGenerator tones;
    private final Vibrator vibrator;

    public Feedback(Context context) {
        ToneGenerator generator = null;
        try {
            generator = new ToneGenerator(AudioManager.STREAM_NOTIFICATION, 90);
        } catch (RuntimeException ignored) {
            // pas de sortie audio disponible : la vibration suffit
        }
        tones = generator;
        vibrator = (Vibrator) context.getSystemService(Context.VIBRATOR_SERVICE);
    }

    public void success() {
        if (tones != null) tones.startTone(ToneGenerator.TONE_PROP_ACK, 180);
        vibrate(new long[]{0, 60});
    }

    public void failure() {
        if (tones != null) tones.startTone(ToneGenerator.TONE_SUP_ERROR, 450);
        vibrate(new long[]{0, 120, 100, 120});
    }

    private void vibrate(long[] pattern) {
        if (vibrator != null && vibrator.hasVibrator()) vibrator.vibrate(pattern, -1);
    }

    public void release() {
        if (tones != null) tones.release();
    }
}
