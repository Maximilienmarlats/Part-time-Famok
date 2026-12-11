package fr.epitech.famoco.presence.ui;

import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.ProgressBar;
import android.widget.TextView;

import fr.epitech.famoco.presence.Config;
import fr.epitech.famoco.presence.Health;
import fr.epitech.famoco.presence.R;
import fr.epitech.famoco.presence.api.ApiClient;
import fr.epitech.famoco.presence.api.ApiException;
import fr.epitech.famoco.presence.api.Models;

/**
 * Écran 1 : initialisation. Identifie le terminal auprès de l'API (GET /famocos/{id}),
 * reprend un appel resté ouvert sur ce terminal, sinon tente la connexion automatique à l'activité de la salle
 * (dans moins de 15 minutes ou en cours), sinon passe au choix de l'activité.
 */
public class InitActivity extends BaseActivity {
    private TextView status;
    private ProgressBar progress;
    private View actions;

    private static final class Start {
        final Models.FamocoInfo famoco;
        final Models.SessionState openSession;
        final Models.AutoConnect auto; // null si un appel ouvert a été repris

        Start(Models.FamocoInfo famoco, Models.SessionState openSession, Models.AutoConnect auto) {
            this.famoco = famoco;
            this.openSession = openSession;
            this.auto = auto;
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_init);
        status = (TextView) findViewById(R.id.init_status);
        progress = (ProgressBar) findViewById(R.id.init_progress);
        actions = findViewById(R.id.init_actions);
        ((Button) findViewById(R.id.init_retry)).setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                load();
            }
        });
        ((Button) findViewById(R.id.init_settings)).setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                openSettingsProtected();
            }
        });
    }

    @Override
    protected void onResume() {
        super.onResume();
        config = Config.load(this);
        if (!config.isComplete()) {
            startActivity(new Intent(this, SettingsActivity.class));
            return;
        }
        load();
    }

    private void load() {
        status.setText(getString(R.string.init_loading, config.famocoId));
        progress.setVisibility(View.VISIBLE);
        actions.setVisibility(View.GONE);
        final ApiClient api = config.api();
        final android.content.Context context = getApplicationContext();
        runAsync(new Task<Start>() {
            @Override
            public Start run() throws ApiException {
                Models.FamocoInfo famoco = api.famoco();
                Health.maybeSend(context, api);
                Models.SessionState open = api.openSessionOfThisTerminal();
                return new Start(famoco, open, open == null ? api.autoConnect() : null);
            }
        }, new Callback<Start>() {
            @Override
            public void onSuccess(Start result) {
                if (result.openSession != null) {
                    startActivity(RollCallActivity.intent(InitActivity.this, result.openSession.id));
                } else if (result.auto != null && result.auto.hasSession()) {
                    toast(result.auto.message);
                    startActivity(RollCallActivity.intent(InitActivity.this, result.auto.session.id));
                } else {
                    startActivity(ActivityChoiceActivity.intent(InitActivity.this, result.famoco));
                }
                finish();
            }

            @Override
            public void onError(ApiException error) {
                progress.setVisibility(View.GONE);
                status.setText(error.getMessage());
                actions.setVisibility(View.VISIBLE);
            }
        });
    }
}
