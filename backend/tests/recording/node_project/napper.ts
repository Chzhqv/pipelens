// Started by sleeper.ts: writes its pid to REC_TEST_PIDFILE + ".child" and waits for ever.
import { writeFileSync } from "node:fs";

function napperMain(): void {
  writeFileSync(process.env.REC_TEST_PIDFILE + ".child", String(process.pid));
  setInterval(() => {}, 1000);
}

napperMain();
