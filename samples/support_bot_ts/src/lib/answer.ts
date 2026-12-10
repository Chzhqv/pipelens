/** Write the reply to the customer. */

import { openai } from "@ai-sdk/openai";
import { generateText } from "ai";

import { search } from "./retrieve";

/** Answer a question using the FAQ and any extra context. */
export async function buildReply(question: string, context = ""): Promise<string> {
  const faqText = search(question)
    .map((entry) => entry.answer)
    .join("\n");
  const { text } = await generateText({
    model: openai("gpt-4o-mini"),
    system: "You are a friendly support agent. Use only the facts given.",
    prompt: `${faqText}\n${context}\n\n${question}`,
    maxTokens: 300,
  });
  return text;
}
