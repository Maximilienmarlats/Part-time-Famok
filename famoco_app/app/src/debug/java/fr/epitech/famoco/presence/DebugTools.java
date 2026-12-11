package fr.epitech.famoco.presence;

import android.app.Activity;
import android.graphics.Color;
import android.text.InputType;
import android.util.TypedValue;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import fr.epitech.famoco.presence.reader.CardReader;
import fr.epitech.famoco.presence.reader.CardReaders;
import fr.epitech.famoco.presence.reader.CompositeCardReader;

/**
 * VERSION DEBUG (src/debug). La version release (src/release) a les mêmes méthodes, sans simulateur.
 * Gradle ne compile qu'une des deux selon le type de build : le mode simulé est absent de l'APK release.
 */
public final class DebugTools {
    public static final boolean ENABLED = true;

    private DebugTools() {
    }

    /** Lecteur réel (s'il existe) + lecteur simulé piloté par le panneau DEBUG. */
    public static CardReader createCardReader(Activity activity) {
        return new CompositeCardReader(CardReaders.production(activity), new MockCardReader());
    }

    /** Adresse proposée au premier lancement : la machine hôte vue depuis l'émulateur Android. */
    public static String defaultServerUrl() {
        return "http://10.0.2.2:8000";
    }

    /** Ajoute le panneau « DEBUG · SIMULER LE SCAN » sur l'écran d'appel. */
    public static void attachPanel(Activity activity, ViewGroup container, CardReader reader) {
        final MockCardReader mock = reader instanceof CompositeCardReader
                ? ((CompositeCardReader) reader).find(MockCardReader.class) : null;
        if (mock == null || container == null) return;
        int pad = dp(activity, 8);
        LinearLayout panel = new LinearLayout(activity);
        panel.setOrientation(LinearLayout.HORIZONTAL);
        panel.setBackgroundColor(Color.parseColor("#FFF3CD"));
        panel.setPadding(pad, pad, pad, pad);

        TextView label = new TextView(activity);
        label.setText("DEBUG");
        label.setTextColor(Color.parseColor("#8A5A00"));
        label.setPadding(0, 0, pad, 0);

        final EditText input = new EditText(activity);
        input.setHint("Card ID, ex. DEMO-CARD-001");
        input.setSingleLine(true);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS);
        input.setLayoutParams(new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        Button simulate = new Button(activity);
        simulate.setText("SIMULER LE SCAN");
        simulate.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                if (!mock.simulate(input.getText().toString())) input.setError("Identifiant vide ou lecteur arrêté");
            }
        });

        panel.addView(label);
        panel.addView(input);
        panel.addView(simulate);
        container.addView(panel);
        container.setVisibility(View.VISIBLE);
    }

    private static int dp(Activity activity, int value) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value, activity.getResources().getDisplayMetrics());
    }
}
