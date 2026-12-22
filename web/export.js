/* RePlay export: packs the recap on screen into a small static website (.zip) that can be hosted anywhere,
   for example on Vercel. It runs entirely in the browser and only re-uses data this page already has
   (the report and the artwork), so it needs no extra server access. No dependencies, no external requests. */
(() => {
  "use strict";

  const enc = new TextEncoder();
  const MAX_FILE = 24 * 1024 * 1024; // GitHub's web upload refuses files over 25 MB

  /* ---------------- zip (stored, no compression: the images are already compressed) ---------------- */
  const CRC_TABLE = (() => {
    const t = new Uint32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1;
      t[n] = c >>> 0;
    }
    return t;
  })();
  const crc32 = (bytes) => {
    let c = 0xFFFFFFFF;
    for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xFF] ^ (c >>> 8);
    return (c ^ 0xFFFFFFFF) >>> 0;
  };

  /** files: [{ name, data: Uint8Array }]. Returns a Blob holding a standard .zip archive. */
  function zip(files, when = new Date()) {
    const time = (when.getHours() << 11) | (when.getMinutes() << 5) | (when.getSeconds() >> 1);
    const date = ((Math.max(when.getFullYear(), 1980) - 1980) << 9) | ((when.getMonth() + 1) << 5) | when.getDate();
    const parts = [], central = [];
    let offset = 0;
    for (const f of files) {
      const name = enc.encode(f.name), crc = crc32(f.data), size = f.data.length;
      const local = new DataView(new ArrayBuffer(30));
      local.setUint32(0, 0x04034b50, true);
      local.setUint16(4, 20, true);       // version needed
      local.setUint16(6, 0x0800, true);   // names are UTF-8
      local.setUint16(8, 0, true);        // method: stored
      local.setUint16(10, time, true); local.setUint16(12, date, true);
      local.setUint32(14, crc, true); local.setUint32(18, size, true); local.setUint32(22, size, true);
      local.setUint16(26, name.length, true); local.setUint16(28, 0, true);
      parts.push(new Uint8Array(local.buffer), name, f.data);

      const head = new DataView(new ArrayBuffer(46));
      head.setUint32(0, 0x02014b50, true);
      head.setUint16(4, 20, true); head.setUint16(6, 20, true); head.setUint16(8, 0x0800, true);
      head.setUint16(10, 0, true);
      head.setUint16(12, time, true); head.setUint16(14, date, true);
      head.setUint32(16, crc, true); head.setUint32(20, size, true); head.setUint32(24, size, true);
      head.setUint16(28, name.length, true);
      head.setUint32(42, offset, true);
      central.push(new Uint8Array(head.buffer), name);
      offset += 30 + name.length + size;
    }
    const cdSize = central.reduce((n, p) => n + p.length, 0);
    const end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true);
    end.setUint16(8, files.length, true); end.setUint16(10, files.length, true);
    end.setUint32(12, cdSize, true); end.setUint32(16, offset, true);
    return new Blob([...parts, ...central, new Uint8Array(end.buffer)], { type: "application/zip" });
  }

  /* ---------------- artwork ---------------- */
  const ART_RE = /\/art\/(artist|album)\/([^"?\s]+)\?w=(\d+)/g;

  /** Every image the recap (and its share picture) will ask for, read from the slides themselves. */
  function wantedArt(report, slides) {
    const want = new Map();
    const add = (kind, key, w) => { if (key) want.set(`${kind}:${key}:${w}`, { kind, key, w }); };
    for (const s of slides) {
      ART_RE.lastIndex = 0;
      let m;
      while ((m = ART_RE.exec(s.html || ""))) add(m[1], decodeURIComponent(m[2]), +m[3]);
    }
    const top = report.top || {};
    (top.artists || []).slice(0, 5).forEach((a) => add("artist", a.key, 160));   // the share picture
    (top.tracks || []).slice(0, 5).forEach((t) => add("album", t.album_key, 160));
    return [...want.values()];
  }

  function base64(bytes) {
    let s = "";
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(s);
  }

  async function imageDataUri(a) {
    const res = await fetch(`/art/${a.kind}/${encodeURIComponent(a.key)}?w=${a.w}`);
    if (!res.ok) return null;
    const blob = await res.blob();
    const type = blob.type && blob.type.startsWith("image/") ? blob.type : "image/jpeg";
    return `data:${type};base64,${base64(new Uint8Array(await blob.arrayBuffer()))}`;
  }

  async function pool(items, size, fn) {
    let i = 0;
    await Promise.all(Array.from({ length: Math.min(size, items.length) }, async () => {
      while (i < items.length) await fn(items[i++]);
    }));
  }

  async function text(path) {
    const res = await fetch(path, { cache: "no-cache" });
    if (!res.ok) throw new Error(`Couldn't read ${path} (${res.status})`);
    return res.text();
  }

  /* ---------------- the website ---------------- */
  const VERCEL_JSON = JSON.stringify({
    headers: [{
      source: "/(.*)",
      headers: [
        { key: "X-Robots-Tag", value: "noindex, nofollow" },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Referrer-Policy", value: "no-referrer" },
        { key: "Content-Security-Policy", value: "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'" },
      ],
    }],
  }, null, 2) + "\n";

  const ROBOTS = "User-agent: *\nDisallow: /\n";

  const readme = (year, files) => `RePlay ${year}: your recap as a website
==========================================

This folder is a complete, self-contained website. It has no server, no database and no connection to
Plex. Everything in it was made from the recap you exported.

BEFORE YOU PUBLISH
  Anyone who has the web address can open it and see everything in this recap: your top artists and
  tracks, listening habits and totals. Only publish it if you are happy with that.
  Search engines are asked not to list it, but treat the address like a private link rather than a secret.

PUT IT ON VERCEL (free) USING GITHUB
  1. Unzip this file. You need the files inside, not the .zip itself.
  2. On github.com create a new repository. Make it Private: Vercel can still deploy it.
  3. In the new repository choose Add file > Upload files, drag in everything from the unzipped
     folder (READ-ME-FIRST.txt is optional), then Commit changes.
  4. On vercel.com choose Add New > Project, import that repository and click Deploy.
     Leave "Framework Preset" as Other and leave the build settings empty: there is nothing to build.
  5. Vercel gives you an address ending in .vercel.app. Choose an unusual project name to make it
     harder to guess.

SIMPLER OPTIONS WITHOUT GITHUB
  * From the unzipped folder, run  npx vercel --prod  (needs Node.js and a free Vercel account).
  * Or drag the unzipped folder onto a static host's upload page, such as Netlify Drop or Cloudflare
    Pages (direct upload).

TAKING IT DOWN
  Delete the project in Vercel. If you want a changed recap, export again and upload the new files over
  the old ones.

FILES
${files.map((f) => `  ${f.name}`).join("\n")}
  READ-ME-FIRST.txt
`;

  /**
   * Build the website. Returns { blob, filename, files, art: { found, missing } }.
   * report/slides: what is on screen. name: what to call the person, for whoever the site is shared with
   * ("Mark's 2026, in music"); empty keeps "Your 2026". pronouns: he | she | they, said on slides that don't repeat the
   * name. includeSuggestions: false leaves out the "Suggestions" slide, its data and its artwork (they come from the Plex
   * library rather than the listening history, so they may mean little to the viewer). The Plex account name is never included.
   */
  async function build({ report, slides, name = "", pronouns = "they", includeSuggestions = true, onProgress = () => {} }) {
    const year = report.meta.year;
    const who = String(name || "").replace(/\s+/g, " ").trim().slice(0, 24);
    const pronoun = ["he", "she", "they"].includes(pronouns) ? pronouns : "they";  // used when the site doesn't say the name

    // Left out means gone: not just the slide, but its data and the artwork it would have embedded.
    const shown = includeSuggestions ? slides : slides.filter((s) => s.id !== "next-up");
    const need = wantedArt(report, shown);
    const art = {};
    let done = 0, missing = 0;
    await pool(need, 6, async (a) => {
      try {
        const uri = await imageDataUri(a);
        if (uri) art[`${a.kind}:${a.key}:${a.w}`] = uri; else missing++;
      } catch { missing++; }  // the letter tile shows instead
      onProgress(++done, need.length);
    });

    // A copy of the report with the details that identify the person or place removed.
    const data = JSON.parse(JSON.stringify(report));
    data.meta.account = { id: 0, name: "" };  // the name only lives in payload.name
    data.meta.timezone = "";
    if (!includeSuggestions) data.recommendations = null;  // the app builds no Suggestions slide without it

    let index = await text("index.html");
    const swap = (from, to) => {
      if (!index.includes(from)) throw new Error("index.html has changed shape; can't build the export.");
      index = index.replace(from, () => to);
    };
    const escHtml = (t) => t.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    swap("<title>RePlay</title>", `<title>${escHtml(who ? `${who}'s ` : "")}${year} in music · RePlay</title>\n<meta name="robots" content="noindex, nofollow">`);
    swap('<script src="setup.js"></script>', '<script src="data.js"></script>');
    index = index.replace(/<script src="export\.js"><\/script>\n?/, "");

    const dataJs = `window.REPLAY_STATIC = ${JSON.stringify({ year, account: 0, name: who, pronouns: pronoun, exported_at: Math.floor(Date.now() / 1000), report: data, art })};\n`;
    const [appJs, styleCss, shareJs, wordingJs] = await Promise.all(["app.js", "style.css", "share.js", "wording.js"].map(text));

    const files = [
      ["index.html", index], ["app.js", appJs], ["share.js", shareJs], ["wording.js", wordingJs], ["style.css", styleCss],
      ["data.js", dataJs], ["vercel.json", VERCEL_JSON], ["robots.txt", ROBOTS],
    ].map(([name, body]) => ({ name, data: enc.encode(body) }));
    const biggest = Math.max(...files.map((f) => f.data.length));
    if (biggest > MAX_FILE) throw new Error("This recap's artwork is too big for GitHub's web upload (25 MB per file).");
    files.push({ name: "READ-ME-FIRST.txt", data: enc.encode(readme(year, files)) });

    return {
      blob: zip(files), filename: `replay-${year}.zip`,
      files: files.map((f) => ({ name: f.name, size: f.data.length })),
      art: { found: Object.keys(art).length, missing },
    };
  }

  window.ReplayExport = { build, zip, crc32, wantedArt };
})();
