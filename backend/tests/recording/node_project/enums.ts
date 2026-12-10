// An enum: Node cannot strip its types, so the recorder leaves this file alone (and Node refuses it).
enum Colour { Red, Green }

function pick(): Colour { return Colour.Red; }

console.log(pick());
