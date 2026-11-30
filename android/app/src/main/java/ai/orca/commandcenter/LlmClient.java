package ai.orca.commandcenter;

import android.os.Handler;
import android.os.Looper;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class LlmClient {
    public interface Callback {
        void onResult(String text);
        void onError(String message);
    }

    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());

    public void complete(String provider, String apiKey, String model, String system, String prompt, Callback cb) {
        executor.execute(() -> {
            try {
                String result;
                if ("gemini".equals(provider)) {
                    result = gemini(apiKey, model, system, prompt);
                } else {
                    result = kilo(model, system, prompt);
                }
                main.post(() -> cb.onResult(result));
            } catch (Exception e) {
                String message = e.getMessage();
                if (message == null || message.isEmpty()) message = e.getClass().getSimpleName();
                final String m = message;
                main.post(() -> cb.onError(m));
            }
        });
    }

    private String kilo(String model, String system, String prompt) throws Exception {
        URL url = new URL("https://ai-gateway.kilo.ai/api/v1/chat/completions");
        JSONObject body = new JSONObject();
        body.put("model", model == null || model.isEmpty() ? "kilo-auto/free" : model);
        JSONArray messages = new JSONArray();
        messages.put(new JSONObject().put("role", "system").put("content", system));
        messages.put(new JSONObject().put("role", "user").put("content", prompt));
        body.put("messages", messages);
        return post(url, body.toString(), null, "Kilo");
    }

    private String gemini(String apiKey, String model, String system, String prompt) throws Exception {
        if (apiKey == null || apiKey.trim().isEmpty()) throw new Exception("Gemini API key is not configured.");
        String m = model == null || model.isEmpty() ? "gemini-3.8-flash" : model;
        URL url = new URL("https://generativelanguage.googleapis.com/v1beta/models/" + m + ":generateContent");
        JSONObject body = new JSONObject();
        JSONArray contents = new JSONArray();
        JSONObject user = new JSONObject();
        JSONArray parts = new JSONArray();
        parts.put(new JSONObject().put("text", system + "\n\nUSER REQUEST:\n" + prompt));
        user.put("role", "user");
        user.put("parts", parts);
        contents.put(user);
        body.put("contents", contents);
        JSONObject generation = new JSONObject();
        generation.put("temperature", 0.2);
        generation.put("maxOutputTokens", 4096);
        body.put("generationConfig", generation);
        return post(url, body.toString(), apiKey, "Gemini");
    }

    private String post(URL url, String json, String apiKey, String provider) throws Exception {
        HttpURLConnection c = (HttpURLConnection) url.openConnection();
        c.setRequestMethod("POST");
        c.setConnectTimeout(15000);
        c.setReadTimeout(60000);
        c.setDoOutput(true);
        c.setRequestProperty("Content-Type", "application/json");
        c.setRequestProperty("Accept", "application/json");
        if (apiKey != null && !apiKey.isEmpty()) c.setRequestProperty("x-goog-api-key", apiKey);

        try (OutputStream out = c.getOutputStream()) {
            out.write(json.getBytes(StandardCharsets.UTF_8));
        }

        int code = c.getResponseCode();
        InputStream stream = code >= 200 && code < 300 ? c.getInputStream() : c.getErrorStream();
        String response = read(stream);
        if (code < 200 || code >= 300) {
            throw new Exception(provider + " request failed (" + code + "): " + compactError(response));
        }

        JSONObject root = new JSONObject(response);
        if ("Gemini".equals(provider)) {
            JSONArray candidates = root.optJSONArray("candidates");
            if (candidates == null || candidates.length() == 0) throw new Exception("Gemini returned no candidates.");
            JSONObject content = candidates.getJSONObject(0).optJSONObject("content");
            if (content == null) throw new Exception("Gemini returned no content.");
            JSONArray parts = content.optJSONArray("parts");
            if (parts == null || parts.length() == 0) throw new Exception("Gemini returned no text.");
            return parts.getJSONObject(0).optString("text", "").trim();
        }

        JSONArray choices = root.optJSONArray("choices");
        if (choices == null || choices.length() == 0) throw new Exception("Kilo returned no choices.");
        JSONObject message = choices.getJSONObject(0).optJSONObject("message");
        if (message == null) throw new Exception("Kilo returned no message.");
        return message.optString("content", "").trim();
    }

    private String read(InputStream in) throws Exception {
        if (in == null) return "";
        StringBuilder b = new StringBuilder();
        try (BufferedReader r = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8))) {
            String line;
            while ((line = r.readLine()) != null) b.append(line);
        }
        return b.toString();
    }

    private String compactError(String body) {
        try {
            JSONObject o = new JSONObject(body);
            if (o.has("error")) return o.get("error").toString();
        } catch (Exception ignored) {}
        return body.length() > 500 ? body.substring(0, 500) : body;
    }
}
