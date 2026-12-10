// Calls a function with a value and the secret named REC_TEST_SECRET, fetches a URL from a local server
// it starts itself, and writes the secret to stderr (it must come back masked).
import { createServer } from "node:http";

function greet(name: string, secret: string): string {
  return "hello " + name + " " + secret.length;
}

async function values(): Promise<void> {
  greet("world", process.env.REC_TEST_SECRET || "");
  const server = createServer((_, response) => response.end("ok")).listen(0, "127.0.0.1");
  await new Promise((done) => server.once("listening", done));
  const port = (server.address() as { port: number }).port;
  await fetch(`http://127.0.0.1:${port}/orders/1234`).then((r) => r.text());
  server.close();
  console.error("using " + (process.env.REC_TEST_SECRET || ""));
}

values();
