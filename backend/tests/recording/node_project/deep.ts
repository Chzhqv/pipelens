// node deep.ts N: recursion N levels deep.
function down(n: number): number {
  return n <= 0 ? 0 : 1 + down(n - 1);
}

console.log(down(Number(process.argv[2] || 5)));
