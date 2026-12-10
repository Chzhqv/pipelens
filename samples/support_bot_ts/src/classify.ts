/** Decide what a ticket is about. */

import OpenAI from "openai";

export const CATEGORIES = ["billing", "shipping", "other"] as const;
export type Category = (typeof CATEGORIES)[number];

const client = new OpenAI();

/** Ask a model which category a ticket belongs to. */
export async function classifyTicket(text: string): Promise<Category> {
  const response = await client.chat.completions.create({
    model: "gpt-4o-mini",
    temperature: 0,
    messages: [
      { role: "system", content: "Reply with one word: billing, shipping or other." },
      { role: "user", content: text },
    ],
  });
  return normalise(response.choices[0].message.content ?? "");
}

/** Turn the model's reply into a known category. */
function normalise(answer: string): Category {
  const word = answer.trim().toLowerCase().replace(/\.$/, "");
  return (CATEGORIES as readonly string[]).includes(word) ? (word as Category) : "other";
}
