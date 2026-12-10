/** Plain keyword search over the FAQ list. */

export interface FaqEntry {
  question: string;
  answer: string;
}

const FAQ: FaqEntry[] = [
  { question: "How do I get a refund?", answer: "Refunds are paid back within 5 days." },
  { question: "Where is my order?", answer: "Orders ship within 2 days; the status page shows where it is." },
  { question: "How do I change my billing address?", answer: "Change it under Account, then Billing." },
];

/** Return the FAQ entries that share the most words with the question. */
export function search(question: string, topK = 2): FaqEntry[] {
  const words = new Set(question.toLowerCase().split(/\s+/));
  return FAQ.map((entry) => ({ entry, score: overlap(words, entry.question) }))
    .filter((item) => item.score > 0)
    .sort((a, b) => b.score - a.score)
    .slice(0, topK)
    .map((item) => item.entry);
}

function overlap(words: Set<string>, text: string): number {
  return text
    .toLowerCase()
    .split(/\s+/)
    .filter((word) => words.has(word)).length;
}
