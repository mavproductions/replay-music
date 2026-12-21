// Runs web/wording.js under Node. stdin: JSON list of [name, text]; stdout: JSON with the speaker and each reworded text.
const fs = require("fs"), path = require("path"), vm = require("vm");
const box = { window: {} }; box.window = box; vm.createContext(box);
vm.runInContext(fs.readFileSync(path.join(process.argv[2], "wording.js"), "utf8"), box);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const input = JSON.parse(fs.readFileSync(0, "utf8"));
console.log(JSON.stringify({
  speakers: input.names.map((n) => box.ReplayWording.speaker(n, esc)),
  said: input.said.map(([name, text]) => box.ReplayWording.said(name, text)),
}));
