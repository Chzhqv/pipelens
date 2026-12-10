"use strict";
// Stand-in for the openai package: the classifier answers from keywords, no network, no key.

function category(text) {
  const t = String(text).toLowerCase();
  if (t.includes("order")) return "shipping";
  if (["bill", "invoice", "charge", "refund"].some((w) => t.includes(w))) return "billing";
  return "other";
}

class OpenAI {
  constructor() {
    this.chat = {
      completions: {
        async create({ model, messages = [] } = {}) {
          const user = messages.filter((m) => m.role === "user").map((m) => m.content).join(" ");
          return { model, choices: [{ index: 0, message: { role: "assistant", content: category(user) } }] };
        },
      },
    };
  }
}

module.exports = OpenAI;
module.exports.OpenAI = OpenAI;
module.exports.default = OpenAI;
