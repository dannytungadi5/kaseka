const fs = require("fs");
const gate = require("../site/gate.js");
const path = process.argv[2];
const bundle = JSON.parse(fs.readFileSync(path, "utf8"));
const out = { check: [], attack: [] };
for (const vec of bundle.check) out.check.push(gate.check(vec.payload));
for (const vec of bundle.attack) out.attack.push(gate.attack(vec.text, bundle.base));
process.stdout.write(JSON.stringify(out));
