// Writes the names of the environment variables it got to the file named in REC_TEST_OUT.
import { writeFileSync } from "node:fs";

function report(): void {
  writeFileSync(process.env.REC_TEST_OUT as string, Object.keys(process.env).sort().join("\n"));
}

report();
