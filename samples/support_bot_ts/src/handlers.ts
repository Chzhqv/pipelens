import { buildReply } from "@lib/answer";

import { fetchOrderStatus } from "./tools";

const { findOrderId } = require("./orderId.cjs");

/** Answer a billing question. */
export async function handleBilling(text: string): Promise<string> {
  return buildReply(text, "The customer asks about billing.");
}

/** Answer a shipping question, with the live order status. */
export async function handleShipping(text: string): Promise<string> {
  const orderId: string = findOrderId(text);
  const status = orderId ? await fetchOrderStatus(orderId) : "unknown";
  return buildReply(text, `Order status: ${status}`);
}

/** Answer anything else. */
export async function handleOther(text: string): Promise<string> {
  return buildReply(text);
}
