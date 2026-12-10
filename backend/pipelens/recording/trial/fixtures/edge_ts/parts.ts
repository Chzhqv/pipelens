export class Shop {
  name: string;
  constructor(name: string) { this.name = name; }
  sell(n: number): number {
    return this.price() * n;
  }
  private price(): number { return 2; }
  static make(): Shop { return new Shop("b"); }
}

export const double = (x: number): number => x * 2;

export function* gen(n: number): Generator<number> {
  for (let i = 0; i < n; i++) yield i;
}

export async function slow(tag: string, ms: number): Promise<string> {
  await new Promise((r) => setTimeout(r, ms));
  return inner(tag);
}

function inner(tag: string): string { return tag.toUpperCase(); }

export function fails(): never {
  throw new RangeError("no");
}
