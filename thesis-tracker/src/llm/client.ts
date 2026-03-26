/**
 * Unified LLM client for the Thesis Tracker.
 * Dispatches to OpenAI, Anthropic, or Google based on LLM_PROVIDER env var.
 */
import { config } from "../config";

export interface Message {
  role: "system" | "user" | "assistant";
  content: string;
}

export async function llmChat(
  messages: Message[],
  options: { jsonMode?: boolean; maxTokens?: number } = {}
): Promise<string> {
  const { jsonMode = false, maxTokens = 500 } = options;

  switch (config.LLM_PROVIDER) {
    case "openai":
      return _openaiChat(messages, jsonMode, maxTokens);
    case "anthropic":
      return _anthropicChat(messages, jsonMode, maxTokens);
    case "google":
      return _googleChat(messages, jsonMode, maxTokens);
    default:
      throw new Error(`Unknown LLM_PROVIDER: ${config.LLM_PROVIDER}`);
  }
}

// ── OpenAI ────────────────────────────────────────────────────────────────────

async function _openaiChat(messages: Message[], jsonMode: boolean, maxTokens: number): Promise<string> {
  const { default: OpenAI } = await import("openai");
  const client = new OpenAI({ apiKey: config.OPENAI_API_KEY });

  const response = await client.chat.completions.create({
    model: config.LLM_MODEL,
    messages,
    temperature: 0,
    max_tokens: maxTokens,
    ...(jsonMode ? { response_format: { type: "json_object" as const } } : {}),
  });
  return response.choices[0]?.message?.content ?? "";
}

// ── Anthropic ─────────────────────────────────────────────────────────────────

async function _anthropicChat(messages: Message[], jsonMode: boolean, maxTokens: number): Promise<string> {
  const Anthropic = (await import("@anthropic-ai/sdk")).default;
  const client = new Anthropic({ apiKey: config.ANTHROPIC_API_KEY });

  const systemMessages = messages.filter((m) => m.role === "system");
  const userMessages = messages.filter((m) => m.role !== "system");

  let system = systemMessages.map((m) => m.content).join("\n");
  if (jsonMode) system += "\nRespond ONLY with valid JSON — no markdown fences, no prose.";

  const response = await client.messages.create({
    model: config.LLM_MODEL,
    max_tokens: maxTokens,
    system: system || undefined,
    messages: userMessages as { role: "user" | "assistant"; content: string }[],
  });

  return response.content[0]?.type === "text" ? response.content[0].text : "";
}

// ── Google Gemini ─────────────────────────────────────────────────────────────

async function _googleChat(messages: Message[], jsonMode: boolean, maxTokens: number): Promise<string> {
  const { GoogleGenerativeAI } = await import("@google/generative-ai");
  const genai = new GoogleGenerativeAI(config.GOOGLE_API_KEY!);

  const model = genai.getGenerativeModel({
    model: config.LLM_MODEL,
    generationConfig: {
      temperature: 0,
      maxOutputTokens: maxTokens,
      responseMimeType: jsonMode ? "application/json" : "text/plain",
    },
  });

  // Merge system message into first user turn (Gemini doesn't have a system role)
  const systemParts = messages.filter((m) => m.role === "system").map((m) => m.content);
  const turns = messages.filter((m) => m.role !== "system");

  if (systemParts.length > 0 && turns.length > 0) {
    turns[0] = { ...turns[0], content: systemParts.join("\n") + "\n\n" + turns[0].content };
  }

  const history = turns.slice(0, -1).map((m) => ({
    role: m.role === "assistant" ? "model" : "user",
    parts: [{ text: m.content }],
  }));

  const lastMessage = turns[turns.length - 1]?.content ?? "";
  const chat = model.startChat({ history });
  const result = await chat.sendMessage(lastMessage);
  return result.response.text();
}
