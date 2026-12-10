# support_bot_ts

The pipelens sample support bot, in TypeScript. pipelens only reads it; nothing here is installed or run by the importer.

- `npm start -- "Where is my order 1234?"` handles one ticket on the command line (`src/cli.ts`).
- `npm run serve` starts an Express server with `POST /tickets` (`src/server.ts`).

What it shows the importer: an Express route, a command-line entry, an openai call, an AI SDK call,
a `fetch` call, a tsconfig path alias (`@lib/*`), one CommonJS file (`src/orderId.cjs`) and one
`handlers[kind]()` dispatch that parsing cannot pin down.
