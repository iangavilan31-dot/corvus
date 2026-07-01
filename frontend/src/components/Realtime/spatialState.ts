// Tiny shared singleton bridging the 3D scene's grab logic and the DOM
// hand-cursor overlay, so contextual hints appear only when relevant.
export const spatial = {
  hovering: false,   // hand is over a grabbable object
  grabbed: false,    // an object is currently held (pinched)
}
