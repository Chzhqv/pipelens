"use strict";
// Stand-in for the AI SDK: generateText answers with fixed text built from the prompt, no network.

async function generateText({ prompt = "" } = {}) {
  const facts = String(prompt).split("\n").filter((line) => line.trim()).slice(0, -1).join(" ");
  const text = "Thanks for writing in. " + (facts || "We will look into it.");
  return { text, finishReason: "stop", usage: { promptTokens: 0, completionTokens: 0 } };
}

module.exports = { generateText };
