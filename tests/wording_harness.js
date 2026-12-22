// Runs web/wording.js under Node. stdin: JSON list of operations; stdout: JSON list of results (used by test_wording.py).
//   {op:"speaker", name, voice, pronouns} -> the speaker object (without its functions)
//   {op:"said", name, text, voice, pronouns} -> reworded text
//   {op:"saidAfter", name, text, voice, pronouns} -> a sentence that follows the slide's own mention of the name
//   {op:"voice", name, k}         -> the voice name used for slide k
//   {op:"pattern"}                -> the voice rotation
const fs = require("fs"), path = require("path"), vm = require("vm");
const box = { window: {} }; box.window = box; vm.createContext(box);
vm.runInContext(fs.readFileSync(path.join(process.argv[2], "wording.js"), "utf8"), box);
const W = box.ReplayWording;
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ops = JSON.parse(fs.readFileSync(0, "utf8"));
console.log(JSON.stringify(ops.map((o) => {
  if (o.op === "speaker") { const { said, saidAfter, ...rest } = W.speaker(o.name, esc, o.voice, o.pronouns); return rest; }
  if (o.op === "said") return W.said(o.name, o.text, o.voice, o.pronouns);
  if (o.op === "saidAfter") return W.speaker(o.name, esc, o.voice, o.pronouns).saidAfter(o.text);
  if (o.op === "voice") return W.voices(o.name, esc, o.pronouns)(o.k).voice;
  if (o.op === "pattern") return W.PATTERN;
  throw new Error("unknown op " + o.op);
})));
