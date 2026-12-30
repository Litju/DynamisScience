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
const vectors = read("identity-3.json");
for (const v of vectors.accepted) {
  assert.equal(canonical(v.value), v.canonical);
  assert.equal(hash(v.value), v.sha256);
}
for (const v of vectors.refusedDocuments) assert.throws(() => parse(v.document));
for (const rev of ["0.1.0", "0.2.0", "0.3.0", "0.3.1"]) {
  const {catalogue_sha256, ...body} = read("catalogue-" + rev + ".json");
  assert.equal(hash(body), catalogue_sha256);
}
const {contract_sha256, ...contract} = read("contracts-0.3.1.json");
assert.equal(hash(contract), contract_sha256);
for (const {request, result} of vectors.evidence) {
  const {evidence_sha256, ...body} = result;
  assert.equal(hash(body), evidence_sha256);
  if (body.provenance) assert.equal(hash(request), body.provenance.request_sha256);
  if (body.status === "ok") assert.equal(hash(body.value), body.result_sha256);
}
console.log("Verified four catalogues, contract, evidence and canonical vectors");
// Exercise only the published input fragments, without a network validator.
function eligible(s: any, x: any): boolean {
  if (s.not && eligible(s.not, x)) return false;
  if (s.anyOf && !s.anyOf.some((v: any) => eligible(v, x))) return false;
  if ("const" in s && x !== s.const || s.enum && !s.enum.includes(x)) return false;
  if (s.if && !eligible((eligible(s.if, x) ? s.then : s.else) ?? {}, x)) return false;
  if (s.type === "array" || s.items) {
    return Array.isArray(x) && !(x.length < s.minItems || x.length > s.maxItems)
      && (!s.uniqueItems || new Set(x.map(canonical)).size === x.length)
      && (!s.contains || x.some(y => eligible(s.contains, y)))
      && x.every(y => eligible(s.items, y));
  }
  if (s.type === "object" || s.properties) {
    return x !== null && typeof x === "object" && !Array.isArray(x)
      && (s.required ?? []).every((k: string) => Object.hasOwn(x, k))
      && Object.keys(x).every(k => Object.hasOwn(s.properties, k)
        ? eligible(s.properties[k], x[k]) : s.additionalProperties !== false);
  }
  if (s.type === "integer" || s.type === "number" || "exclusiveMinimum" in s) {
    return (s.type === "integer" ? Number.isSafeInteger(x) : Number.isFinite(x))
      && !(x < s.minimum || x > s.maximum || x <= s.exclusiveMinimum || x >= s.exclusiveMaximum);
  }
  if (s.type === "null") return x === null;
  if (s.type === "string") return typeof x === "string" && new RegExp(s.pattern).test(x);
  if (s.type === "boolean") return typeof x === "boolean";
  if (s.type) throw Error(s.type);
  return true;
}
const cases = read("eligibility-0.3.1.json");
assert.deepEqual(cases.map((c: any) => c.request.reference.method),
  contract.methods.filter((m: any) => m.serialized).map((m: any) => m.id));
for (const {request, sha256} of cases) {
  const {inputs, reference} = request;
  const method = contract.methods.find((m: any) => m.id === reference.method);
  const schema = method.input_schema;
  assert.equal(hash(request), sha256);
  assert(eligible(schema, inputs), method.id);
  for (const [key, value] of Object.entries<any>(inputs)) {
    const rule = schema.properties[key];
    const bad: any[] = [typeof value === "boolean" ? 1 : false];
    if (rule.minItems) bad.push(value.slice(0, -1));
    if (rule.type === "integer") bad.push(value - 1, value + .5, 2**53);
    for (const v of bad) assert(!eligible(schema, {...inputs, [key]: v}), method.id + "." + key);
  }
  if (method.id === "association.pearson_interval") {
    const hashes = ["10","10.0","1e1"].map(token => {
      const r = parse(canonical(request).replace('"n":5', '"n":' + token));
      assert.equal(r.inputs.n, 10);
      assert(eligible(schema, r.inputs));
      return hash(r);
    });
    assert.equal(new Set(hashes).size, 1);
  }
}
console.log("Verified input eligibility and request hashes for", cases.length, "serialized methods");
