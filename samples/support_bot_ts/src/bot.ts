import { classifyTicket } from "./classify";
import { route } from "./router";

/** Classify one ticket and send it to the right handler. */
export async function handleTicket(text: string): Promise<string> {
  const category = await classifyTicket(text);
  return route(category, text);
}
