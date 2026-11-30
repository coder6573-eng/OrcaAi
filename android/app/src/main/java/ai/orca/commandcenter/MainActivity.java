package ai.orca.commandcenter;

import android.app.Activity;
import android.os.Bundle;
import android.content.SharedPreferences;
import android.graphics.Typeface;
import android.graphics.Color;
import android.view.Gravity;
import android.view.View;
import android.widget.*;
import android.text.InputType;
import android.database.Cursor;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

public class MainActivity extends Activity {
    private static final String PREFS = "orca_setup";
    private LinearLayout root;
    private LocalDb db;
    private LlmClient llm;
    private SharedPreferences prefs;

    private int dp(float v) { return (int)(v * getResources().getDisplayMetrics().density + 0.5f); }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        db = new LocalDb(this);
        llm = new LlmClient();
        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        showSetup();
    }

    private TextView text(String s, float size, int color) {
        TextView t = new TextView(this);
        t.setText(s); t.setTextSize(size); t.setTextColor(color);
        t.setPadding(dp(4), dp(4), dp(4), dp(4));
        return t;
    }

    private Button button(String label) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        return b;
    }

    private EditText input(String hint, boolean password) {
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setTextSize(16);
        e.setPadding(dp(12), dp(10), dp(12), dp(10));
        if (password) e.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        return e;
    }

    private LinearLayout column() {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.VERTICAL);
        l.setPadding(dp(20), dp(24), dp(20), dp(24));
        return l;
    }

    private void base() {
        root = column();
        root.setBackgroundColor(Color.rgb(11,14,20));
        setContentView(root);
    }

    private void showSetup() {
        base();
        TextView title = text("◈ orca.ai", 30, Color.WHITE);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        root.addView(title);
        TextView sub = text("Local AI engineering command center", 17, Color.LTGRAY);
        root.addView(sub);
        root.addView(text("\nFirst-run setup. Nothing here uses a WebView. The interface, database and orchestration state live on this device.", 15, Color.GRAY));

        LinearLayout card = column();
        card.setBackgroundColor(Color.rgb(20,25,34));
        card.setPadding(dp(16),dp(16),dp(16),dp(16));
        root.addView(card);

        card.addView(text("AI provider", 18, Color.WHITE));
        RadioGroup rg = new RadioGroup(this);
        RadioButton kilo = new RadioButton(this); kilo.setText("Kilo Auto Free — no API key"); kilo.setTextColor(Color.WHITE); kilo.setChecked(true);
        RadioButton gem = new RadioButton(this); gem.setText("Google Gemini — your API key"); gem.setTextColor(Color.WHITE);
        rg.addView(kilo); rg.addView(gem);
        card.addView(rg);

        EditText key = input("Gemini API key (only needed for Gemini)", true);
        key.setVisibility(View.GONE);
        card.addView(key);
        gem.setOnClickListener(v -> key.setVisibility(View.VISIBLE));
        kilo.setOnClickListener(v -> key.setVisibility(View.GONE));

        EditText model = input("Model (Kilo: kilo-auto/free | Gemini: gemini-3.8-flash)", false);
        model.setText("kilo-auto/free");
        card.addView(model);

        TextView note = text("Kilo Auto Free currently supports anonymous free-model access, subject to rate limits. Gemini availability and free quotas depend on the Google project/account.", 12, Color.GRAY);
        card.addView(note);

        Button start = button("Start Orca locally");
        start.setOnClickListener(v -> {
            String provider = gem.isChecked() ? "gemini" : "kilo";
            if ("gemini".equals(provider) && key.getText().toString().trim().isEmpty()) {
                Toast.makeText(this, "Enter your Gemini API key.", Toast.LENGTH_SHORT).show();
                return;
            }
            prefs.edit().putBoolean("configured", true).putString("provider", provider)
                    .putString("api_key", key.getText().toString().trim())
                    .putString("model", model.getText().toString().trim()).apply();
            showHome();
        });
        root.addView(start);
    }

    private void showHome() {
        base();
        LinearLayout top = new LinearLayout(this);
        top.setGravity(Gravity.CENTER_VERTICAL);
        TextView title = text("◈ Orca AI", 25, Color.WHITE); title.setTypeface(Typeface.DEFAULT_BOLD);
        top.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        Button settings = button("Settings");
        settings.setOnClickListener(v -> showSetup());
        top.addView(settings);
        root.addView(top);

        root.addView(text("Local command center", 15, Color.GRAY));

        LinearLayout stats = new LinearLayout(this);
        stats.setPadding(0,dp(14),0,dp(14));
        stats.addView(stat("LOCAL", "ON"));
        stats.addView(stat("AI", prefs.getString("provider","kilo").toUpperCase()));
        stats.addView(stat("STATE", "PERSISTENT"));
        root.addView(stats);

        TextView h = text("Projects", 20, Color.WHITE); h.setTypeface(Typeface.DEFAULT_BOLD);
        root.addView(h);
        ScrollView projectScroll = new ScrollView(this);
        LinearLayout projects = column(); projects.setPadding(dp(4),dp(4),dp(4),dp(8));
        Cursor c = db.projects();
        while (c.moveToNext()) {
            long id = c.getLong(0);
            String name = c.getString(1);
            String desc = c.getString(2);
            Button p = button(name + "\n" + (desc == null ? "" : desc));
            p.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
            p.setOnClickListener(v -> showProject(id, name));
            projects.addView(p);
        }
        c.close();
        projectScroll.addView(projects);
        root.addView(projectScroll, new LinearLayout.LayoutParams(-1, 0, 1));

        LinearLayout actions = new LinearLayout(this);
        Button newProject = button("+ New project");
        newProject.setOnClickListener(v -> showNewProject());
        Button newRequest = button("+ Development request");
        newRequest.setOnClickListener(v -> showRequest(1, "Orca Playground"));
        actions.addView(newProject, new LinearLayout.LayoutParams(0,-2,1));
        actions.addView(newRequest, new LinearLayout.LayoutParams(0,-2,1));
        root.addView(actions);
    }

    private LinearLayout stat(String a, String b) {
        LinearLayout l = column(); l.setPadding(dp(8),dp(8),dp(8),dp(8));
        TextView x=text(a,10,Color.GRAY); TextView y=text(b,14,Color.WHITE); y.setTypeface(Typeface.DEFAULT_BOLD);
        l.addView(x); l.addView(y); return l;
    }

    private void showNewProject() {
        base();
        root.addView(text("New project", 26, Color.WHITE));
        EditText name=input("Project name",false), desc=input("Description",false);
        root.addView(name); root.addView(desc);
        Button save=button("Create project");
        save.setOnClickListener(v -> {
            if(name.getText().toString().trim().isEmpty()) return;
            long id=db.createProject(name.getText().toString().trim(),desc.getText().toString().trim());
            showProject(id,name.getText().toString().trim());
        });
        root.addView(save);
        Button back=button("Back"); back.setOnClickListener(v->showHome()); root.addView(back);
    }

    private void showProject(long projectId, String name) {
        base();
        TextView title=text(name,26,Color.WHITE); title.setTypeface(Typeface.DEFAULT_BOLD); root.addView(title);
        root.addView(text("Everything below is stored locally in SQLite on this device.",14,Color.GRAY));
        Button request=button("+ New development request");
        request.setOnClickListener(v->showRequest(projectId,name));
        root.addView(request);
        root.addView(text("Recent requests",19,Color.WHITE));
        root.addView(text("The first request will create a Manager plan using the selected AI provider.",13,Color.GRAY));
        Button back=button("← Projects"); back.setOnClickListener(v->showHome()); root.addView(back);
    }

    private void showRequest(long projectId, String projectName) {
        base();
        root.addView(text("Main Agent Manager",25,Color.WHITE));
        root.addView(text("Project: "+projectName,14,Color.GRAY));
        EditText req=input("What should Orca build or change?",false);
        req.setMinLines(7); root.addView(req);
        Button send=button("Generate plan");
        TextView result=text("",14,Color.LTGRAY);
        result.setPadding(dp(8),dp(16),dp(8),dp(8));
        send.setOnClickListener(v -> {
            String prompt=req.getText().toString().trim();
            if(prompt.length()<8){ Toast.makeText(this,"Describe the request in more detail.",Toast.LENGTH_SHORT).show(); return; }
            send.setEnabled(false); result.setText("Manager is planning…");
            long requestId=db.createRequest(projectId,prompt);
            String system="You are Orca AI's permanent Main Agent Manager. Create a practical software-engineering plan. Identify specialist agents, responsibilities, dependencies, acceptance criteria, and a safe execution order. Be concise but concrete. This is a local Android client.";
            llm.complete(prefs.getString("provider","kilo"),prefs.getString("api_key",""),prefs.getString("model","kilo-auto/free"),system,prompt,new LlmClient.Callback(){
                public void onResult(String plan){
                    db.savePlan(requestId,plan);
                    createAgentsFromPlan(requestId,plan);
                    result.setText("PLAN\n\n"+plan+"\n\nAGENTS\n"+agentList(requestId));
                    send.setText("Plan generated");
                }
                public void onError(String err){
                    db.setStatus(requestId,"failed");
                    result.setText("Manager error:\n"+err);
                    send.setEnabled(true);
                }
            });
        });
        root.addView(send);
        ScrollView sc=new ScrollView(this); sc.addView(result); root.addView(sc,new LinearLayout.LayoutParams(-1,0,1));
        Button back=button("← Project"); back.setOnClickListener(v->showProject(projectId,projectName)); root.addView(back);
    }

    private void createAgentsFromPlan(long requestId,String plan){
        String lower=plan.toLowerCase();
        if(lower.contains("frontend")||lower.contains("ui")) db.createAgent(requestId,"Frontend Agent","UI / client implementation");
        if(lower.contains("backend")||lower.contains("api")) db.createAgent(requestId,"Backend Agent","API / server implementation");
        if(lower.contains("database")||lower.contains("db")) db.createAgent(requestId,"Data Agent","Database and persistence");
        if(lower.contains("test")) db.createAgent(requestId,"Test Agent","Testing and verification");
        if(lower.contains("security")) db.createAgent(requestId,"Security Agent","Security review");
        if(db.agents(requestId).getCount()==0) db.createAgent(requestId,"Implementation Agent","General implementation");
        if(lower.contains("ui")||lower.contains("frontend")) db.createAgent(requestId,"Review Agent","Integration review");
    }

    private String agentList(long id){
        StringBuilder b=new StringBuilder();
        Cursor c=db.agents(id);
        while(c.moveToNext()) b.append("• ").append(c.getString(0)).append(" — ").append(c.getString(1)).append(" [").append(c.getString(2)).append("]\n");
        c.close(); return b.toString().trim();
    }

    @Override protected void onDestroy(){ super.onDestroy(); }
}
