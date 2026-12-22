// Runs web/export.js under Node with a fake browser and writes the zip it builds. Used by test_export.py.
const fs = require("fs"), path = require("path"), vm = require("vm");
const [web, out, name, pronouns, suggestions] = process.argv.slice(2);
const files = { "index.html": null, "app.js": null, "share.js": null, "wording.js": null, "style.css": null };
for (const f of Object.keys(files)) files[f] = fs.readFileSync(path.join(web, f), "utf8");

const requested = [];
const jpeg = (n) => new Uint8Array([0xff, 0xd8, 0xff, n, 1, 2, 3, 4]);
const fakeFetch = async (url) => {
  const u = String(url);
  if (u.startsWith("/art/")) {
    requested.push(u);
    if (u.includes("missing")) return { ok: false, status: 404 };
    return { ok: true, status: 200, blob: async () => new Blob([jpeg(u.length)], { type: "image/jpeg" }) };
  }
  const name = u.replace(/^\//, "");
  return name in files ? { ok: true, status: 200, text: async () => files[name] } : { ok: false, status: 404 };
};

const sandbox = { window: {}, fetch: fakeFetch, TextEncoder, Blob, btoa, Uint8Array, Uint32Array, DataView, ArrayBuffer,
                  JSON, Date, Math, Map, Array, Object, String, Number, Error, Promise, decodeURIComponent, encodeURIComponent };
sandbox.window = sandbox;
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(web, "export.js"), "utf8"), sandbox);

const report = {
  meta: { year: 2025, account: { id: 7, name: "Secret Name" }, timezone: "Europe/London", generated_at: 1, partial: false, label: "x" },
  top: { artists: [{ key: "ar1", name: "A" }, { key: "ar2", name: "B" }], tracks: [{ album_key: "al9", name: "T" }] },
  recommendations: { unplayed_artists: [{ key: "lib1", name: "Library Only Artist" }], unexplored_albums: [{ key: "lib2", name: "Library Only Album" }], note: "n" },
};
const slides = [
  { id: "a", html: `<img src="/art/artist/ar1?w=160"><img src="/art/artist/ar1?w=480"><img src="/art/album/al%2F2?w=160">` },
  { id: "b", html: `<img src="/art/album/missing1?w=160"><img src="/art/artist/ar1?w=160">` },
  { id: "next-up", html: `<img src="/art/artist/lib1?w=160"><img src="/art/album/lib2?w=160">` },
];
(async () => {
  const res = await sandbox.ReplayExport.build({ report, slides, name: name || "", pronouns: pronouns || undefined, includeSuggestions: suggestions !== "0", onProgress: () => {} });
  fs.writeFileSync(out, Buffer.from(await res.blob.arrayBuffer()));
  fs.writeFileSync(out + ".json", JSON.stringify({ filename: res.filename, files: res.files, art: res.art, requested }));
})().catch((e) => { console.error(e); process.exit(1); });
