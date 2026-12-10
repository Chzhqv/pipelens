/** Calls to other services. */

const ORDER_API = "https://api.example.com/orders/";

/** Ask the order service where an order is. */
export async function fetchOrderStatus(orderId: string): Promise<string> {
  const response = await fetch(ORDER_API + orderId, { method: "GET" });
  if (!response.ok) {
    throw new Error(`Order service answered ${response.status}`);
  }
  const body = (await response.json()) as { status: string };
  return body.status;
}
