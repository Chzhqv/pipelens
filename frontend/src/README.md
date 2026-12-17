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

## The windows over the stage

`features/windows` shows the code windows on the 3D map and on the diagram. It knows neither of them. A view says two
things to `model/stage.ts`: `setStage(plan)`, which boxes it has and which function is in which box, and
`stageView.tell(view)`, where they are on the screen. Any new view that does this gets the windows.

- What is in a window comes from `model/hubs.ts` (what most code goes through) and `model/chain.ts` (the calls of a run, or the way a person clicked).
- `model/callSite.ts` finds the called name in the line the importer knows. That is what is underlined.
- `place.ts` chooses the places, as plain functions. `Placer.ts` moves the windows, outside React.
- A box with `docked: true` has room for its list inside, as on the diagram. Other windows stand beside their box.
- A plan with `beside: true` keeps windows off the drawing: `useStage().beside` says which boxes have one, and the view makes room and reports the free place in `StageView.beside`.
- `wheel.ts` decides who gets a turn of the wheel: a window keeps it, so code scrolls and nothing below changes its size.

## Groups inside a part

`model/groups.ts` divides a part by folder, file and class, always the largest group first. `model/layout.ts` gives each
group its own side of the ball. `engine/nearby.ts` opens them as the ball gets large on the screen.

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
| what belongs together in a part, and its name | `model/groups.ts` |
| what can be traced, and in which order it is listed | `model/tasks.ts` |
| how a signal moves, fires and fades | `model/signals.ts`; its timing: `model/script.ts` |
| how it is drawn | `engine/shaders.ts`, `engine/layers.ts` |
| a key or a command | `app/shortcuts.ts` |
| what a window shows, or where it stands | `features/windows/`, see above |
| a new view on the stage | a folder in `features/`, then `STAGES` in `app/Workspace.tsx` |
