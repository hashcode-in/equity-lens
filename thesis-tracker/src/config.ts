import { z } from "zod";

const envSchema = z.object({
  PORT: z.coerce.number().default(3001),
  DATABASE_URL: z.string().url(),

  // LLM — set one of these based on your provider
  LLM_PROVIDER: z.enum(["openai", "anthropic", "google"]).default("openai"),
  LLM_MODEL: z.string().default("gpt-4o-mini"),

  // API keys — only the one matching LLM_PROVIDER needs to be set
  OPENAI_API_KEY: z.string().optional(),
  ANTHROPIC_API_KEY: z.string().optional(),
  GOOGLE_API_KEY: z.string().optional(),

  ALERT_RELEVANCE_THRESHOLD: z.coerce.number().min(0).max(1).default(0.65),
  LOG_LEVEL: z.enum(["debug", "info", "warn", "error"]).default("info"),
});

const parsed = envSchema.safeParse(process.env);
if (!parsed.success) {
  console.error("Invalid environment variables:", parsed.error.flatten().fieldErrors);
  process.exit(1);
}

export const config = parsed.data;
