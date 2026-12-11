package fr.epitech.famoco.presence.ui;

import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;

import fr.epitech.famoco.presence.Config;
import fr.epitech.famoco.presence.DebugTools;
import fr.epitech.famoco.presence.R;
import fr.epitech.famoco.presence.api.ApiException;
import fr.epitech.famoco.presence.api.Models;
import fr.epitech.famoco.presence.logic.SettingsRules;

/**
 * Réglages du terminal : adresse du serveur, identifiant Famoco, jeton, code d'accès.
 * Sécurité (v6) : le jeton enregistré n'est jamais affiché ni envoyé à une nouvelle adresse ; hors build de
 * développement, https:// et code d'accès (6 chiffres) sont obligatoires (voir logic/SettingsRules).
 */
public class SettingsActivity extends BaseActivity {
    private EditText serverUrl, famocoId, deviceToken, adminPin;
    private TextView result;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_settings);
        serverUrl = (EditText) findViewById(R.id.settings_server_url);
        famocoId = (EditText) findViewById(R.id.settings_famoco_id);
        deviceToken = (EditText) findViewById(R.id.settings_device_token);
        adminPin = (EditText) findViewById(R.id.settings_admin_pin);
        result = (TextView) findViewById(R.id.settings_result);

        serverUrl.setText(config.serverUrl.isEmpty() ? DebugTools.defaultServerUrl() : config.serverUrl);
        if (config.famocoId > 0) famocoId.setText(String.valueOf(config.famocoId));
        // Le jeton enregistré n'est jamais réaffiché : champ vide = le garder (si l'adresse ne change pas).
        if (!config.deviceToken.isEmpty()) deviceToken.setHint(R.string.settings_token_kept);
        adminPin.setText(config.adminPin);

        ((Button) findViewById(R.id.settings_test)).setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                test();
            }
        });
        ((Button) findViewById(R.id.settings_save)).setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                Config form = readForm(true);
                if (form == null) return;
                form.save(SettingsActivity.this);
                restartFromInit();
            }
        });
    }

    /** Formulaire vérifié, ou null (le message est affiché). `saving` : le code d'accès est aussi contrôlé. */
    private Config readForm(boolean saving) {
        int id;
        try {
            id = Integer.parseInt(famocoId.getText().toString().trim());
        } catch (NumberFormatException e) {
            id = 0;
        }
        String url = serverUrl.getText().toString().trim();
        String urlError = SettingsRules.checkUrl(url, DebugTools.ENABLED);
        if (id <= 0 || urlError != null) {
            result.setText(urlError != null ? urlError : getString(R.string.settings_invalid));
            return null;
        }
        String token = SettingsRules.resolveToken(config.serverUrl, config.deviceToken, url, deviceToken.getText().toString());
        if (token == null) { // nouvelle adresse : le jeton enregistré ne part pas vers elle
            result.setText(R.string.settings_token_again);
            return null;
        }
        String pinError = saving ? SettingsRules.checkPin(adminPin.getText().toString(), !DebugTools.ENABLED) : null;
        if (pinError != null) {
            result.setText(pinError);
            return null;
        }
        return new Config(url, id, token, adminPin.getText().toString());
    }

    private void test() {
        final Config form = readForm(false);
        if (form == null) return;
        result.setText(R.string.settings_testing);
        runAsync(new Task<Models.FamocoInfo>() {
            @Override
            public Models.FamocoInfo run() throws ApiException {
                return form.api().famoco();
            }
        }, new Callback<Models.FamocoInfo>() {
            @Override
            public void onSuccess(Models.FamocoInfo famoco) {
                result.setText(getString(R.string.settings_test_ok, famoco.nom, famoco.salle));
            }

            @Override
            public void onError(ApiException error) {
                result.setText(getString(R.string.settings_test_ko, error.getMessage()));
            }
        });
    }
}
