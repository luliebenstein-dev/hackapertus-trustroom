// The designs a composed page can wear. The server picks one per page (by rules, or Apertus chooses);
// all pieces on that page then share it, so the page reads as one picture.
// How to add a design: see ../pieces/README.md, section "Designs".

import { registerDesign } from "../puzzle.js";

registerDesign("default", { label: "Default", mood: "Clear white cards on a light background, like the rest of the TrustRoom." });
registerDesign("story", { label: "Story", mood: "One column that reads top to bottom like a short story, in the goal's colour." });
registerDesign("calm", { label: "Calm", mood: "Soft colours, large text and lots of space, for when money feels tight." });

// Designs from the team, one file each:
// import "./sunset.js";
