import { defineConfig, devices } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  use: { baseURL: "http://localhost:3000" },
  projects: [
    {
      name: "Chromium",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1440, height: 900 },
      },
    },
  ],
  webServer: [
    {
      command: "uv run python scripts/fake_model_api.py --port 8423",
      cwd: "../backend",
      port: 8423,
      reuseExistingServer: false,
    },
    {
      command: "uv run uvicorn src.main:app --port 8421",
      cwd: "../backend",
      port: 8421,
      reuseExistingServer: false,
      env: {
        HARNESS_BUILDER_EMBEDDINGS_ENABLED: "true",
        OPENAI_API_KEY: "stand-in-key-not-real",
        HARNESS_BUILDER_EMBEDDINGS_BASE_URL: "http://127.0.0.1:8423/v1",
        HARNESS_BUILDER_SPEECH_ENABLED: "true",
        DEEPGRAM_API_KEY: "stand-in-key-not-real",
        HARNESS_BUILDER_SPEECH_BASE_URL: "http://127.0.0.1:8423",
        HARNESS_BUILDER_LIVE_ENABLED: "true",
        ANTHROPIC_API_KEY: "stand-in-key-not-real",
        HARNESS_BUILDER_MODEL: "stand-in-model",
        HARNESS_BUILDER_MODEL_BASE_URL: "http://127.0.0.1:8423",
        HARNESS_BUILDER_LIVE_RUNS_PER_HOUR: "100",
        // Every test connects from this machine: the public limits would refuse the later ones.
        HARNESS_BUILDER_CONNECTS_PER_MINUTE: "600",
        HARNESS_BUILDER_RUNS_PER_HOUR: "1000",
      },
    },
    { command: "pnpm dev", port: 3000, reuseExistingServer: false },
  ],
});
