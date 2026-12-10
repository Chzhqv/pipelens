import OpenAI from "openai";

const client = new OpenAI();
const ORDERS_API = "http://localhost:8000/orders/";

/** Answer one ticket, with the order status from the Python service when the ticket names an order. */
export async function handleTicket(text: string): Promise<string> {
  const orderId = /\d+/.exec(text)?.[0];
  const status = orderId ? await orderStatus(orderId) : "unknown";
  const response = await client.chat.completions.create({
    model: "gpt-4o-mini",
    messages: [
      { role: "system", content: "You are a friendly support agent." },
      { role: "user", content: `Order status: ${status}\n\n${text}` },
    ],
  });
  return response.choices[0].message.content ?? "";
}

/** Ask the Python orders service. */
async function orderStatus(orderId: string): Promise<string> {
  const response = await fetch(ORDERS_API + orderId);
  const body = (await response.json()) as { status: string };
  return body.status;
}
