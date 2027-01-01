// inkwalk.mjs STORY.ink|STORY.json OUT.json [--cap 3000] [--seed 1]: walks an ink story choice by choice and writes every state it can
// be in as a graph for `pcg.py dialogue --check OUT.json`: traps, places where the text runs out, run-time errors.
// Needs inkjs (MIT) in the folder you start it from: npm i inkjs. Includes are read from beside the story.
// A state is the place, the variables and which parts were seen: yes or no, not how often, so a gate on a count
// ("asked four times") may show as never open. Chance is fixed to one seed: walk a story with RANDOM or shuffles
// under several. Functions of the game use their fallback in the story, or answer 0 (named on the screen; not for a compiled story).
// harvestwright: dynamic-story-scripting-language Cox (2021), ch. 2 tier A 2027-01-01
import {createRequire} from 'module';
import fs from 'fs';
import path from 'path';

const args = process.argv.slice(2);
const flag = (name, or) => { const at = args.indexOf(name); return at < 0 ? or : +args.splice(at, 2)[1]; };
const cap = flag('--cap', 3000), seed = flag('--seed', 1);
const [file, out] = args;
const stop = m => { console.error('inkwalk: ' + m); process.exit(2); };
if (!out || !(cap > 0) || !(seed >= 0)) stop('usage: node inkwalk.mjs STORY.ink|STORY.json OUT.json [--cap 3000] [--seed 1]');
const need = createRequire(path.join(process.cwd(), 'x.js'));
let ink, Compiler, story;
try { ink = need('inkjs'); ({Compiler} = need('inkjs/compiler/Compiler')); } catch { stop('inkjs is not in this folder: npm i inkjs'); }

const all = [], wrong = [];
const read = f => { try { all.push(fs.readFileSync(f, 'utf8').replace(/^\uFEFF/, '')); } catch { stop('cannot read ' + f); } return all.at(-1); };
const text = read(file);
try {
  story = /\.json$/i.test(file) ? new ink.Story(text) : new Compiler(text, {
    errorHandler: (m, kind) => { if (kind === 2) wrong.push(m); },
    fileHandler: {ResolveInkFilename: f => path.join(path.dirname(file), f), LoadInkFileContents: read},
  }).Compile();
} catch (e) { wrong.push(e.message); }
if (wrong.length || !story) stop('the story does not compile: ' + wrong.slice(0, 3).join(' / '));
let fault = '';
const source = all.join('\n'), asked = new Set([...source.matchAll(/^\s*EXTERNAL\s+(\w+)/gm)].map(m => m[1]));
for (const f of asked) { // the game is not here to answer
  if (new RegExp(`^\\s*==+\\s*function\\s+${f}\\b`, 'm').test(source)) continue;
  story.BindExternalFunction(f, () => 0, true);
  console.log(`the game's function ${f}() has no fallback in the story; it answers 0 here`);
}
story.allowExternalFunctionFallbacks = true;
story.onError = (m, kind) => {
  if (/ran out of content/i.test(m)) fault ||= 'the text runs out';
  else if (kind === 2) fault ||= String(m).slice(0, 120);
};

story.state.storySeed = seed;
if (/RANDOM\s*\(|\{\s*~[^\n{}]*\||\{\s*shuffle|"s?rnd"/.test(source)) console.log(`this story uses chance: one seed (${seed}) was walked, try --seed 2, 3 ... before you believe a trap`);

const noise = new Set(['outputStream', 'turnIndices', 'turnIdx', 'previousRandom', 'originalThreadIndex', 'threadIndex', 'threadCounter', 'previousContentObject', 'index']);
const key = () => {
  const s = JSON.parse(story.state.toJson());
  for (const k in s.visitCounts) s.visitCounts[k] = 1;
  return JSON.stringify(s, (k, v) => noise.has(k) ? undefined : k === 'choiceThreads' ? Object.values(v) : v);
};
const nodes = {}, ids = new Map(), todo = [];
let from = 'start';
const node = (name, said, choices) => { nodes[name] = {text: said.trim().slice(-80), choices}; return {goto: name}; };
const arrive = () => { // read on to the next choice, and say where that is
  let said = '', n = 0;
  fault = '';
  try {
    while (!fault && story.canContinue) {
      story.ContinueAsync(3000); // three seconds for one line, or 5,000 lines: a round of diverts without a choice
      if (!story.asyncContinueComplete || ++n > 5000) { fault = 'text without end'; story._asyncContinueActive = false; }
      else said += story.currentText;
    }
  } catch (e) { fault ||= e.message.slice(0, 120); }
  if (fault) return node(`${from} > ${fault}`, said, []);
  const c = story.currentChoices;
  if (!c.length) return {end: 'end'};
  const k = key();
  if (!ids.has(k)) {
    const id = `${c[0].sourcePath.split(/\.(?=\d|c-|g-)/)[0].replace(/^\d.*/, 'top')}#${ids.size}`;
    ids.set(k, id);
    node(id, said, c.map(x => ({text: x.text.slice(0, 60)})));
    todo.push([id, story.state.toJson()]);
  }
  return {goto: ids.get(k)};
};
const first = arrive();
for (let i = 0; i < todo.length; i++) {
  if (ids.size > cap) stop(`more than ${cap} states; raise --cap, or walk one file of the story at a time`);
  const [id, was] = todo[i];
  nodes[id].choices.forEach((c, j) => { from = id; story.state.LoadJson(was); story.ChooseChoiceIndex(j); Object.assign(c, arrive()); });
}
if (first.end) node('start', '', [{text: '', end: 'end'}]);
try { fs.writeFileSync(out, JSON.stringify({start: first.goto || 'start', nodes}, null, 1)); } catch { stop('cannot write ' + out); }
console.log(`${ids.size} states, ${Object.values(nodes).reduce((n, x) => n + x.choices.length, 0)} choices -> ${out}`);
