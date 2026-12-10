/** Command line entry point: handle one ticket and print the reply. */

import { handleTicket } from "./bot";

async function main(): Promise<void> {
  const text = process.argv.slice(2).join(" ") || "Where is my order 1234?";
  console.log(await handleTicket(text));
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
