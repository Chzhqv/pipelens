// Pick the first number out of a ticket (a CommonJS file).

function findOrderId(text) {
  const match = /\d+/.exec(text);
  return match ? match[0] : "";
}

module.exports = { findOrderId };
