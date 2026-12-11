package fr.epitech.famoco.presence.ui;

import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.ListView;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.List;

import fr.epitech.famoco.presence.R;
import fr.epitech.famoco.presence.api.ApiClient;
import fr.epitech.famoco.presence.api.ApiException;
import fr.epitech.famoco.presence.api.Models;

/** Écrans 5 et 7 : appel terminé, résultat tel qu'enregistré par le serveur (présents / absents). */
public class SummaryActivity extends BaseActivity {
    private static final String EXTRA_SESSION_ID = "session_id";
    private int sessionId;
    private TextView title, presentCount, absentCount, message;
    private ListView list;

    public static Intent intent(Context context, int sessionId) {
        return new Intent(context, SummaryActivity.class).putExtra(EXTRA_SESSION_ID, sessionId);
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_summary);
        sessionId = getIntent().getIntExtra(EXTRA_SESSION_ID, 0);
        title = (TextView) findViewById(R.id.summary_activity);
        presentCount = (TextView) findViewById(R.id.summary_present);
        absentCount = (TextView) findViewById(R.id.summary_absent);
        message = (TextView) findViewById(R.id.summary_message);
        list = (ListView) findViewById(R.id.summary_list);
        ((Button) findViewById(R.id.summary_new)).setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                restartFromInit();
            }
        });
        load();
    }

    @Override
    public void onBackPressed() {
        restartFromInit();
    }

    private void load() {
        message.setText(R.string.loading);
        final ApiClient api = config.api();
        runAsync(new Task<Models.SessionState>() {
            @Override
            public Models.SessionState run() throws ApiException {
                return api.session(sessionId);
            }
        }, new Callback<Models.SessionState>() {
            @Override
            public void onSuccess(Models.SessionState s) {
                title.setText(s.activityNom + " · " + s.salle);
                presentCount.setText(String.valueOf(s.counts.present));
                absentCount.setText(String.valueOf(s.counts.absent));
                List<String> lines = new ArrayList<String>();
                for (Models.StudentRecord r : s.records) if (!r.isPresent()) lines.add("✕  " + r.nom);
                for (Models.StudentRecord r : s.records) if (r.isPresent()) lines.add("✓  " + r.nom);
                list.setAdapter(new ArrayAdapter<String>(SummaryActivity.this, R.layout.item_summary, lines));
                message.setText(s.isOpen() ? getString(R.string.summary_still_open) : getString(R.string.summary_saved));
            }

            @Override
            public void onError(ApiException error) {
                message.setText(error.getMessage());
            }
        });
    }
}
