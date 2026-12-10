// node loop.ts N: calls tick and tock in turn, N times each (so nothing folds).
function tick(i: number): number { return i + 1; }
function tock(i: number): number { return i - 1; }

function loop(n: number): void {
  let s = 0;
  for (let i = 0; i < n; i++) { s += tick(i); s += tock(i); }
  console.log(s);
}

loop(Number(process.argv[2] || 3));
