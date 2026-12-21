/* Who the recap is talking to. In the app it speaks to you ("Your 2026", "You played"). An exported website can
   carry a name instead, so whoever it is shared with reads "Mark's 2026" and "Mark played".
   Only RePlay's own wording is changed here: track, artist and album names are never touched.
   No dependencies and no DOM, so it can be tested on its own. */
(() => {
  "use strict";

  /**
   * The pieces of a sentence that change with the reader. `esc` makes the name safe to put in HTML.
   * With no name, these are the ordinary second-person words, so the app reads exactly as it always has.
   */
  function speaker(name, esc = (s) => s) {
    const who = String(name || "").trim();
    if (!who) {
      return { named: false, long: false, You: "You", you: "you", Your: "Your", your: "your",
               Youre: "You're", youve: "you've", youhavent: "you haven't", s: "" };
    }
    const n = esc(who), p = `${n}'s`;
    return { named: true, long: `${who}'s`.length > 8, You: n, you: n, Your: p, your: p,
             Youre: `${n} is`, youve: `${n} has`, youhavent: `${n} hasn't`, s: "s" };
  }

  /* Sentences the server writes into the report in the second person, and what they say about a named person.
     {N} is the name and {P} the name's possessive. "$1" is whatever the sentence had in that spot (a number). */
  const REPORT_THIRD = [
    [/^Devoted: a small circle of artists took most of your year$/, "Devoted: a small circle of artists took most of {P} year"],
    [/^Wide-ranging: your plays were spread across a huge range of artists$/, "Wide-ranging: {P} plays were spread across a huge range of artists"],
    [/^brand new to your history$/, "brand new to {P} history"],
    [/^You kept hunting for something new\.$/, "{N} kept hunting for something new."],
    [/^(.+) artists you'd never played before$/, "$1 artists {N} had never played before"],
    [/^You know what you love and you stick with it\.$/, "{N} knows what they love and sticks with it."],
    [/^Your top 5 artists made up (.+)% of your plays$/, "{P} top 5 artists made up $1% of their plays"],
    [/^When a track lands, you play it until it's part of you\.$/, "When a track lands, {N} plays it until it's part of them."],
    [/^Your best listening starts after dark\.$/, "{P} best listening starts after dark."],
    [/^Music is part of how you start the day\.$/, "Music is part of how {N} starts the day."],
    [/^Saturdays and Sundays are your stage\.$/, "Saturdays and Sundays are {P} stage."],
    [/^When you press play, you're in it for the long haul\.$/, "When {N} presses play, they're in it for the long haul."],
    [/^You listen the way the artist intended: in order\.$/, "{N} listens the way the artist intended: in order."],
    [/^No single habit defines you\. Your taste goes everywhere\.$/, "No single habit defines {N}. {P} taste goes everywhere."],
    [/^Suggestions come from your own Plex library and your top genres\. (.*)$/, "Suggestions come from {P} own Plex library and top genres. $1"],
  ];

  /** Plain text from the report, reworded for a named person. Unknown text is returned unchanged. */
  function said(name, text) {
    const who = String(name || "").trim();
    if (!who || !text) return text;
    for (const [re, to] of REPORT_THIRD) {
      if (re.test(text)) return text.replace(re, to).split("{N}").join(who).split("{P}").join(`${who}'s`);
    }
    return text;
  }

  window.ReplayWording = { speaker, said };
})();
