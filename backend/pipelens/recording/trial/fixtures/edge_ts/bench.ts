// Hot-loop timing for the recorder trial: one small function called many times.
function add(a: number, b: number): number {
  return a + b;
}

async function step(i: number): Promise<number> {
  return add(i, 1);
}

async function bench(): Promise<void> {
  const t = process.hrtime.bigint();
  let s = 0;
  for (let i = 0; i < 1_000_000; i++) s = add(s, i) % 1000;
  const sync = Number(process.hrtime.bigint() - t) / 1e6;
  const t2 = process.hrtime.bigint();
  for (let i = 0; i < 100_000; i++) s += await step(i);
  const asyncMs = Number(process.hrtime.bigint() - t2) / 1e6;
  console.log(JSON.stringify({ sync_ms_1M_calls: Math.round(sync), async_ms_100k_calls: Math.round(asyncMs), s }));
}

bench();
