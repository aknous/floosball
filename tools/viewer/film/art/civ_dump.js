const rig = require('./civ_rig.js');
const S = {
  coach: { cap: true, headset: true, belly: true },
  coachSheet: { cap: true, headset: true, belly: true, sheet: true },
  asst: { hair: true },
  ref: { cap: true, stripes: true },
  refPole: { cap: true, stripes: true, pole: true },
  refBox: { cap: true, stripes: true, pole: true, box: true },
  bench: { player: true, hair: true },
  benchHelmet: { player: true, hair: true, helmetInHand: true },
};
const want = {
  coachSheet: ['stand', 'walk'], coach: ['clap', 'celebrate', 'frustrated'],
  asst: ['stand', 'celebrate', 'clap'],
  refPole: ['hold', 'walkHold'], refBox: ['hold'], ref: ['stand'],
  benchHelmet: ['stand'], bench: ['celebrate', 'kneel'],
};
const out = {};
for (const [k, names] of Object.entries(want)) { out[k] = {}; for (const n of names) out[k][n] = rig.civFrames(S[k], n); }
console.log(JSON.stringify(out));
