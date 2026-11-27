# Puzzle pieces and designs

The TrustRoom is built from **pieces** (building blocks such as "Until payday", "Your goal", "Mortgage") and
**designs** (looks for a whole page). When the customer clicks a piece's title or an open point, the
**composer** fits the matching pieces together into one page, in one design, so the result reads as one picture:

```
click "Japan trip"            →  POST /api/compose {piece: "dream"}
                                  app/compose.py: the clicked piece first, then its curated links
                                  (spending, money left, cash flow), help and overview last,
                                  one design ("story"), the goal's colour as accent
                              →  web/js/composer.js lays it out; every piece in it can be clicked again
```

When Apertus is configured (`LLM_*` in `trustroom/.env`), the rule-based page appears first and Apertus'
arrangement replaces it a moment later: Apertus picks and orders the pieces from the same allowed list, picks
the design and writes the connecting sentences. The server checks everything it returns (known pieces only, the
clicked piece stays first, help stays when money is tight) and falls back to the rules for anything that fails.
Apertus never writes a figure itself: it writes placeholders such as `{goal_saved}` and the server fills in the value,
and each sentence may only use the placeholders of its own piece (`app/slots.py`).

## Add a design

1. Create `web/js/designs/<name>.js`:

   ```js
   import { registerDesign } from "../puzzle.js";

   registerDesign("sunset", {
     label: "Sunset",
     mood: "Warm evening colours, big headlines; for goals and travel.", // Apertus reads this to choose
     fits: ["dream", "goal"],          // optional: piece ids or topics this design is made for (wins over the rules)
     tokens: { "--accent": "#e4572e", "--bg": "#fff8f0", "--surface": "#ffffff", "--radius": "20px" },
     css: "static/designs/sunset.css", // optional: your own stylesheet, loaded once when first used
   });
   ```

2. Import it in `web/js/designs/index.js`: `import "./sunset.js";`
3. If you use `css`, put the file in `web/designs/` and scope every rule to your design class, so it never
   leaks into the rest of the page: `.design-sunset .compose-piece { … }`.

Useful CSS variables (see the top of `web/styles.css`): `--accent`, `--primary`, `--bg`, `--surface`,
`--surface-muted`, `--border`, `--text`, `--muted`, `--radius`, `--shadow`. Useful classes inside a composed page:
`.compose-sheet` (the page), `.compose-head`, `.compose-intro`, `.compose-pieces` (the grid),
`.compose-piece` (one piece, `.anchor` for the clicked one), `.compose-lead` (the sentence above a piece),
`.module-<piece id>` (a specific piece).

The design ids `default`, `story` and `calm` are built in.

## Add a piece

A piece has two halves with the same id (a-z, 0-9, `_`, `-`):

1. **What it looks like**: `web/js/pieces/<name>.js`, then `import "./<name>.js";` in `web/js/pieces/index.js`:

   ```js
   import { registerPiece } from "../puzzle.js";
   import { chf, h } from "../util.js";

   registerPiece("trip_budget", (ctx) => {
     const d = ctx.facts.dream; // all numbers come from the facts (app/insights.py), never computed by a model
     return {
       body: h("div", {}, h("p", {}, `Saved so far: ${chf(d.saved, { round: true })}`)),
       trace: d.account_path ? { label: "Open the account", path: d.account_path } : null, // optional link to the bookings
     };
   });
   ```

   `ctx` is `{ facts, mode, tone, narrative, nav(path), track(kind, extra) }`; `mode` is `"simple"`, `"balanced"`
   or `"detailed"`. Build DOM with `h(tag, attrs, ...children)` from `util.js`: it sets text as text, never as
   HTML. To make an element inside your piece open a composition, give it
   `"data-compose": JSON.stringify({ piece: "spending" })`.

2. **What the composer needs to know**: an entry in `EXTRA` in `app/pieces.py`:

   ```python
   "trip_budget": Piece("Trip budget",
                        about="What the trip costs and what is saved so far.",  # Apertus reads this
                        lead="What your trip costs, step by step.",             # shown above it; no numbers
                        role="plan", topics=("goal",), links=("dream", "spending"),
                        requires=lambda f: bool(f.get("dream"))),
   ```

   `role` is one of `cause`, `detail`, `plan`, `action`, `help`, `overview`. `links` are the pieces it leads to,
   most fitting first. To make other pieces lead to yours, add its id to their `links`.

3. **Optional, the figures Apertus may mention about it**: a function in `PIECE_SLOTS` in `app/slots.py`, returning
   named, formatted values from the facts, e.g.
   `{"trip_saved": Slot(_chf(d["saved"]), "Saved so far for the trip")}`. Without an entry, the sentence above your
   piece may not contain any figure (safe default).

The composer only uses pieces that exist on both sides. To show a new piece on the dashboard too (not only in
composed pages), it also needs an entry in `MODULES` in `app/layout.py`.

## Check your work

```bash
# from src/
docker compose up -d --build
docker compose run --rm trustroom python -m unittest discover -s tests -v
```

The tests check, among other things, that every piece has an `about` and a number-free `lead`, that its links
exist, and that every piece the customer can see can be composed.
