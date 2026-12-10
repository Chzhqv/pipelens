"use strict";
// Stand-in for @ai-sdk/openai: a model is only a name here.

function openai(modelId) {
  return { provider: "openai-standin", modelId };
}

module.exports = { openai };
