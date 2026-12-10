// Edge cases: a class, an expression arrow, a generator, overlapping async calls, a throw, CommonJS, an alias.
import { Shop, double, gen, slow, fails } from "./parts";
import { shout } from "@lib/util";

const { legacy } = require("./legacy.cjs");

interface Opts { n: number }

async function main(opts: Opts): Promise<void> {
  const shop = new Shop("a");
  shop.sell(opts.n);
  const xs = [1, 2].map(double);
  for (const v of gen(2)) xs.push(v);
  await Promise.all([slow("x", 30), slow("y", 5)]);
  try { fails(); } catch { /* expected */ }
  console.log(shout(String(legacy(xs.length))), Shop.make().name);
}

main({ n: 3 });
