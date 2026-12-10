// Writes its pid to REC_TEST_PIDFILE, calls tick, then waits for ever. With "spawn" it also starts napper.ts.
import { writeFileSync } from "node:fs";
import { spawn } from "node:child_process";

function tick(): number { return 1; }

function waitForever(spawnChild: boolean): void {
  writeFileSync(process.env.REC_TEST_PIDFILE as string, String(process.pid));
  if (spawnChild) spawn(process.execPath, ["napper.ts"], { stdio: "ignore" });
  tick();
  setInterval(() => {}, 1000);
}

waitForever(process.argv.includes("spawn"));
