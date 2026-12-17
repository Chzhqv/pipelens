# The frontend

```
app/       puts the screens together: address bar, keys, the workspace frame
features/  one folder per thing a person uses; they never import each other
engine/    the 3D renderer: plain TypeScript and three, no React, no stores, no network
model/     the project graph, the layout, runs and their signals, the stores; no components
ui/        design tokens (tokens.css) and small components that know nothing of pipelens
shared/    the API client, generated types, colours, formats
classic/   the old pipeline builder, frozen, at "/?classic"
```

Imports point downwards only: app → features → model → shared, with engine and ui beside the model.
`architecture.test.ts` checks this, the length of files, and that colours come from the tokens.

## How it stays fast

- Three, ELK and the old builder are loaded when they are first needed. `npm run check:size` checks the first load.
- The layout of a project runs in a Web Worker. It uses no random numbers: the same project looks the same every time.
- The engine draws each kind of thing in one draw call, and only when something moved.
- What is lit lives in two small textures. A frame of a run uploads those and leaves the geometry alone.
- The clock of a run (`model/clock.ts`) is outside React: playing does not render components, except the step counter.
- Long lists draw only the rows in view (`ui/VirtualList.tsx`).

## Where to change what

| To change | Go to |
|---|---|
| a colour, a size, a font | `ui/tokens.css`; the parts' tints: `shared/palette.ts` |
| where things sit in space | `model/layout.ts` |
| how a signal moves, fires and fades | `model/signals.ts`; its timing: `model/script.ts` |
| how it is drawn | `engine/shaders.ts`, `engine/layers.ts` |
| a key or a command | `app/shortcuts.ts` |
| a new view on the stage | a folder in `features/`, then `STAGES` in `app/Workspace.tsx` |
