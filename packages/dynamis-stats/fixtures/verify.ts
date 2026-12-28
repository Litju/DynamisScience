// Node 22+   node --experimental-strip-types fixtures/verify.ts
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import assert from "node:assert/strict";

function canonical(value: any): string {
  if (typeof value === "number" && !Number.isFinite(value)) throw Error("nonfinite");
  if (typeof value === "string" && /[\uD800-\uDFFF]/u.test(value)) throw Error("surrogate");
  if (Array.isArray(value)) return "[" + value.map(canonical).join(",") + "]";
  if (value && typeof value === "object") {
    if (Object.hasOwn(value, "__proto__")) throw Error("reserved member");
    return "{" + Object.keys(value).sort().map(k => canonical(k) + ":" + canonical(value[k])).join(",") + "}";
  }
  return JSON.stringify(value);
}

function parse(document: string) {
  const value = JSON.parse(document);
  // JSON.parse checks syntax but collapses duplicate keys. Scan the intact tokens too.
  const stack: Set<string>[] = [];
  for (const [token] of document.matchAll(/"(?:[^"\\]|\\.)*"\s*:?|[{}]|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g)) {
    if (token === "{") stack.push(new Set());
    else if (token === "}") stack.pop();
    else if (token.endsWith(":")) {
      const k = JSON.parse(token.slice(0, -1));
      if (stack.at(-1)!.has(k)) throw Error("duplicate");
      stack.at(-1)!.add(k);
    } else if (/^-?\d+$/.test(token) && BigInt(token) !== BigInt(Number(token))) throw Error("integer");
  }
  canonical(value);
  return value;
}
const read = (name: string) => parse(readFileSync(new URL(name, import.meta.url), "utf8"));
const hash = (x: any) => createHash("sha256").update(canonical(x)).digest("hex");
const vectors = read("identity-2.json");
for (const v of vectors.accepted) {
  assert.equal(canonical(v.value), v.canonical);
  assert.equal(hash(v.value), v.sha256);
}
for (const v of vectors.refusedDocuments) assert.throws(() => parse(v.document));
for (const rev of ["0.1.0", "0.2.0", "0.3.0"]) {
  const {catalogue_sha256, ...body} = read("catalogue-" + rev + ".json");
  assert.equal(hash(body), catalogue_sha256);
}
const {contract_sha256, ...contract} = read("contracts-0.3.0.json");
assert.equal(hash(contract), contract_sha256);
for (const {request, result} of vectors.evidence) {
  const {evidence_sha256, ...body} = result;
  assert.equal(hash(body), evidence_sha256);
  if (body.provenance) assert.equal(hash(request), body.provenance.request_sha256);
  if (body.status === "ok") assert.equal(hash(body.value), body.result_sha256);
}
console.log("Verified three catalogues, contract, evidence and canonical vectors");
