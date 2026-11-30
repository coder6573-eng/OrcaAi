package ai.orca.commandcenter;

import android.content.Context;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;
import android.content.ContentValues;
import android.database.Cursor;

public final class LocalDb extends SQLiteOpenHelper {
    private static final String NAME = "orca_local.db";
    private static final int VERSION = 1;

    public LocalDb(Context c) { super(c, NAME, null, VERSION); }

    @Override public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE projects(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,description TEXT,created_at INTEGER NOT NULL)");
        db.execSQL("CREATE TABLE requests(id INTEGER PRIMARY KEY AUTOINCREMENT,project_id INTEGER NOT NULL,text TEXT NOT NULL,plan TEXT,status TEXT NOT NULL,created_at INTEGER NOT NULL)");
        db.execSQL("CREATE TABLE agents(id INTEGER PRIMARY KEY AUTOINCREMENT,request_id INTEGER NOT NULL,name TEXT NOT NULL,role TEXT NOT NULL,status TEXT NOT NULL)");
        ContentValues v = new ContentValues();
        v.put("name", "Orca Playground");
        v.put("description", "Local-first Orca AI workspace");
        v.put("created_at", System.currentTimeMillis());
        db.insert("projects", null, v);
    }

    @Override public void onUpgrade(SQLiteDatabase db, int oldVersion, int newVersion) {}

    public long createProject(String name, String description) {
        ContentValues v = new ContentValues();
        v.put("name", name);
        v.put("description", description);
        v.put("created_at", System.currentTimeMillis());
        return getWritableDatabase().insert("projects", null, v);
    }

    public Cursor projects() {
        return getReadableDatabase().rawQuery("SELECT id,name,description FROM projects ORDER BY id DESC", null);
    }

    public long createRequest(long projectId, String text) {
        ContentValues v = new ContentValues();
        v.put("project_id", projectId);
        v.put("text", text);
        v.put("plan", "");
        v.put("status", "planning");
        v.put("created_at", System.currentTimeMillis());
        return getWritableDatabase().insert("requests", null, v);
    }

    public void savePlan(long requestId, String plan) {
        ContentValues v = new ContentValues();
        v.put("plan", plan);
        v.put("status", "planned");
        getWritableDatabase().update("requests", v, "id=?", new String[]{String.valueOf(requestId)});
    }

    public void setStatus(long requestId, String status) {
        ContentValues v = new ContentValues();
        v.put("status", status);
        getWritableDatabase().update("requests", v, "id=?", new String[]{String.valueOf(requestId)});
    }

    public void createAgent(long requestId, String name, String role) {
        ContentValues v = new ContentValues();
        v.put("request_id", requestId);
        v.put("name", name);
        v.put("role", role);
        v.put("status", "queued");
        getWritableDatabase().insert("agents", null, v);
    }

    public Cursor agents(long requestId) {
        return getReadableDatabase().rawQuery("SELECT name,role,status FROM agents WHERE request_id=? ORDER BY id", new String[]{String.valueOf(requestId)});
    }
}
