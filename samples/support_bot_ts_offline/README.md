# support_bot_ts_offline

Run the `samples/support_bot_ts` sample with plain Node, **without `npm install`, without the
network and without a key**. The sample itself is not changed.

From the sample folder (Node 22.18 or newer; on 22.15–22.17 add `--experimental-strip-types`):

    node --import ../support_bot_ts_offline/offline.mjs src/cli.ts Where is my order 1234?
    node --import ../support_bot_ts_offline/offline.mjs src/server.ts

If the system Node is older, `npx -y -p node@22 node --import …` runs the same with a Node 22.

What `offline.mjs` does (all with `module.registerHooks`, in the one Node process):

- `openai`, `ai`, `@ai-sdk/openai` and `express` resolve to the stand-ins in `stubs/` (plain
  CommonJS, a few lines each). The folder is not called `node_modules` because the repository's
  `.gitignore` hides every `node_modules` folder.
- What `tsx` would do for this sample: extensionless relative imports (`./bot` → `./bot.ts`) and the
  `paths` aliases of `tsconfig.json` (`@lib/*` → `src/lib/*`). Node strips the types itself.
- `src/handlers.ts` is ESM (`import`) but also calls `require("./orderId.cjs")`, which only works when a
  compiler turns the file into CommonJS. The launcher prepends a `createRequire` line to such files,
  **on their first line**, so no line number moves.
- `globalThis.fetch` answers `GET …/orders/<id>` with `{"status": "shipped"}` and refuses any other URL.

The stand-ins answer with fixed text: a ticket that mentions an "order" is classified as
"shipping", one about a bill, invoice, charge or refund as "billing", anything else as "other".
The Express stand-in opens no socket: `listen()` calls its callback, then sends one `POST` to the
first route with the ticket from `PIPELENS_OFFLINE_TICKET` (default "Where is my order 1234?").
