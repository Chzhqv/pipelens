/**
 * Pick a handler for each category.
 *
 * The handler is looked up in an object at run time, so a parser cannot know for
 * sure which function runs. The importer should mark this call as uncertain.
 */

import type { Category } from "./classify";
import { handleBilling, handleOther, handleShipping } from "./handlers";

const handlers = {
  billing: handleBilling,
  shipping: handleShipping,
  other: handleOther,
};

/** Run the handler that belongs to the category. */
export async function route(kind: Category, text: string): Promise<string> {
  return handlers[kind](text);
}
