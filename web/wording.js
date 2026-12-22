/* Who the recap is talking to. In the app it speaks to you ("Your 2026", "You played"). An exported website can
   carry a name instead, so whoever it is shared with reads "Mark's 2026" and "Mark played".
   To stop every slide repeating the name, a named recap rotates through three voices from slide to slide:
     name   "Mark's most-played artist was…"
     they   "He couldn't stop listening to…"   (he, she or they, whichever the person chose)
     plain  "The most-played album"   (headings; other wording falls back to the pronoun)
   Inside one slide the first mention uses the slide's voice and later mentions use the pronoun.
   Only RePlay's own wording is changed here: track, artist and album names are never touched.
   No dependencies and no DOM, so it can be tested on its own. */
(() => {
  "use strict";

  // The voice of slide 0, 1, 2... then repeating. Fixed, so a recap reads the same every time it is opened.
  // The cover (slide 0) always uses the name, and no voice runs for more than two slides in a row.
  const PATTERN = ["name", "name", "they", "plain", "name", "they", "plain", "they", "name", "plain", "they", "plain"];

  // sub/obj/pos: he / him / his. re: "he's". ve: "he's" (as in "he's barely touched"). hasnt: "he hasn't".
  // s: the verb ending that goes with the pronoun ("he knows", "they know").
  const PRONOUNS = {
    they: { sub: "they", obj: "them", pos: "their", re: "they're", ve: "they've", hasnt: "they haven't", s: "", es: "" },
    he: { sub: "he", obj: "him", pos: "his", re: "he's", ve: "he's", hasnt: "he hasn't", s: "s", es: "es" },
    she: { sub: "she", obj: "her", pos: "her", re: "she's", ve: "she's", hasnt: "she hasn't", s: "s", es: "es" },
  };

  const clean = (name) => String(name || "").trim();
  const cap = (w) => w.charAt(0).toUpperCase() + w.slice(1);
  const pronounsFor = (p) => PRONOUNS[p] || PRONOUNS.they;

  /**
   * The pieces of a sentence that change with the reader.
   * Lead words follow the voice: You/you (subject), youO (object), Your/your (possessive), Youre ("You're" / "Mark is"),
   * youve, youhavent, s (verb ending), YourOrThe (a heading that can also read "The top 10 tracks"), and TheirOrThe
   * ("The top 10 tracks" for a second heading on a slide that already said whose it is).
   * Later mentions in the same slide use They/they, Their/their, them, Theyre, theyve, theyhavent and ps (the verb ending
   * that goes with the pronoun), which are pronouns whenever there is a name. Sect is the section caption, which must
   * not change from slide to slide.
   * With no name every one of these is the ordinary second person, so the app reads as it always has.
   */
  function speaker(name, esc = (s) => s, voice = "name", pronouns = "they") {
    const who = clean(name);
    if (!who) {
      return { named: false, voice: "you", long: false, Sect: "Your", YourOrThe: "Your", TheirOrThe: "Your", s: "", ps: "",
               You: "You", you: "you", youO: "you", Your: "Your", your: "your", Youre: "You're", youve: "you've", youhavent: "you haven't",
               They: "You", they: "you", them: "you", Their: "Your", their: "your", Theyre: "You're", theyve: "you've", theyhavent: "you haven't",
               said: (text) => text, saidAfter: (text) => text };
    }
    const n = esc(who), p = `${n}'s`, pron = voice !== "name", pr = pronounsFor(pronouns);
    return {
      named: true, voice, long: !pron && `${who}'s`.length > 8, Sect: p, s: pron ? pr.s : "s", ps: pr.s,
      You: pron ? cap(pr.sub) : n, you: pron ? pr.sub : n, youO: pron ? pr.obj : n,
      Your: pron ? cap(pr.pos) : p, your: pron ? pr.pos : p,
      YourOrThe: voice === "plain" ? "The" : pron ? cap(pr.pos) : p,
      TheirOrThe: "The",  // a second heading on a slide that already said whose it is
      Youre: pron ? cap(pr.re) : `${n} is`, youve: pron ? pr.ve : `${n} has`, youhavent: pron ? pr.hasnt : `${n} hasn't`,
      They: cap(pr.sub), they: pr.sub, them: pr.obj, Their: cap(pr.pos), their: pr.pos, Theyre: cap(pr.re), theyve: pr.ve, theyhavent: pr.hasnt,
      said: (text) => said(who, text, voice, pronouns),
      saidAfter: (text) => said(who, text, "they", pronouns),  // for a sentence that follows the slide's own mention of the name
    };
  }

  /** voices(name, esc, pronouns)(k): the speaker for slide k. Without a name every slide gets the same second-person speaker. */
  function voices(name, esc, pronouns = "they") {
    const named = !!clean(name), cache = new Map();
    return (k) => {
      const voice = named ? PATTERN[((k % PATTERN.length) + PATTERN.length) % PATTERN.length] : "name";
      if (!cache.has(voice)) cache.set(voice, speaker(name, esc, voice, pronouns));
      return cache.get(voice);
    };
  }

  /* Sentences the server writes into the report in the second person, and what they say about a named person.
     {N} subject, {P} possessive, {O} object (the name, or the pronoun in the "they" voices); {s}/{es} verb endings that go
     with {N} ("know{s}", "press{es}"); {they} {them} {their} {they_re} {ps} always the pronoun (and its verb ending).
     "$1" is whatever the sentence had in that spot (a number). */
  const REPORT_THIRD = [
    [/^Devoted: a small circle of artists took most of your year$/, "Devoted: a small circle of artists took most of {P} year"],
    [/^Wide-ranging: your plays were spread across a huge range of artists$/, "Wide-ranging: {P} plays were spread across a huge range of artists"],
    [/^brand new to your history$/, "brand new to {P} history"],
    [/^You kept hunting for something new\.$/, "{N} kept hunting for something new."],
    [/^(.+) artists you'd never played before$/, "$1 artists {N} had never played before"],
    [/^You know what you love and you stick with it\.$/, "{N} know{s} what {they} love{ps} and stick{s} with it."],
    [/^Your top 5 artists made up (.+)% of your plays$/, "{P} top 5 artists made up $1% of {their} plays"],
    [/^When a track lands, you play it until it's part of you\.$/, "When a track lands, {N} play{s} it until it's part of {them}."],
    [/^Your best listening starts after dark\.$/, "{P} best listening starts after dark."],
    [/^Music is part of how you start the day\.$/, "Music is part of how {N} start{s} the day."],
    [/^Saturdays and Sundays are your stage\.$/, "Saturdays and Sundays are {P} stage."],
    [/^When you press play, you're in it for the long haul\.$/, "When {N} press{es} play, {they_re} in it for the long haul."],
    [/^You listen the way the artist intended: in order\.$/, "{N} listen{s} the way the artist intended: in order."],
    [/^No single habit defines you\. Your taste goes everywhere\.$/, "No single habit defines {O}. {P} taste goes everywhere."],
    [/^Suggestions come from your own Plex library and your top genres\. (.*)$/, "Suggestions come from {P} own Plex library and top genres. $1"],
  ];

  /** Plain text from the report, reworded for a named person in the given voice. Unknown text is returned unchanged. */
  function said(name, text, voice = "name", pronouns = "they") {
    const who = clean(name);
    if (!who || !text) return text;
    const pron = voice !== "name", pr = pronounsFor(pronouns);
    const value = {
      N: pron ? pr.sub : who, P: pron ? pr.pos : `${who}'s`, O: pron ? pr.obj : who,
      s: pron ? pr.s : "s", es: pron ? pr.es : "es",
      they: pr.sub, them: pr.obj, their: pr.pos, they_re: pr.re, ps: pr.s,
    };
    for (const [re, to] of REPORT_THIRD) {
      if (!re.test(text)) continue;
      return text.replace(re, to).replace(/\{(\w+)\}/g, (m, key, at, whole) => {
        const v = value[key];
        if (v === undefined) return m;
        const startsSentence = at === 0 || /[.!?]\s+$/.test(whole.slice(0, at));
        const isPronoun = /^(they|them|their|they_re)$/.test(key) || (pron && /^[NPO]$/.test(key));  // a typed name stays as typed
        return startsSentence && isPronoun ? cap(v) : v;
      });
    }
    return text;
  }

  window.ReplayWording = { speaker, voices, said, PATTERN, PRONOUNS: Object.keys(PRONOUNS) };
})();
