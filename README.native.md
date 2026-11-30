# Orca AI Local Android V1

This build is a native Android client. It does not use WebView and does not download the Orca HTML frontend at runtime.

First launch:
1. Choose Kilo Auto Free or Gemini.
2. Kilo uses the Kilo Gateway free-model path and does not require an API key for free models.
3. Gemini accepts a user-supplied Gemini API key.
4. The app stores project/request/agent state in local SQLite.
5. Development requests are sent directly from the device to the selected AI provider and a Manager plan is persisted locally.

Kilo's anonymous free gateway access is rate-limited and its free model availability can change. Gemini free API access depends on the user's Google project eligibility and quotas.

This native V1 intentionally avoids embedding an API secret in the APK. If Gemini is selected, the user enters their own key on-device.
