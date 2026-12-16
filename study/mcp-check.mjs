// Independent stdio client. Pass the path to an installed @modelcontextprotocol/sdk.
import assert from "node:assert/strict"
import { mkdtemp, readFile, writeFile, rm } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const [sdk, binary] = process.argv.slice(2)
const sdkFile = p => pathToFileURL(join(resolve(sdk), "dist/esm/client", p)).href
const { Client } = await import(sdkFile("index.js"))
const { StdioClientTransport } = await import(sdkFile("stdio.js"))
const root = await mkdtemp(join(tmpdir(), "fresh-mcp-"))
async function connect(edit) {
  const client = new Client({ name: "workspace-check", version: "1" })
  const args = ["mcp", "--root", root, "--session", "sample", ...(edit ? ["--allow-edits"] : [])]
  await client.connect(new StdioClientTransport({command: resolve(binary), args, cwd: root}))
  return client
}
let client
async function call(name, args = {}) {
  const reply = await client.callTool({name: "fresh_" + name, arguments: args})
  assert(!reply.isError, reply.content[0].text)
  return JSON.parse(reply.content[0].text)
}
try {
  await writeFile(join(root, "one.py"), "price(2)")
  client = await connect(false)
  assert(!(await client.listTools()).tools.some(t => t.name === "fresh_edit"))
  await call("run", {code: 'def paths():\n    return {p: read(p) for p in glob("*.py")}\nindex = paths()'})
  const first = await call("get", {name: "index"})
  await client.close()
  await writeFile(join(root, "two.py"), "price(3) # price for partner")
  client = await connect(true)
  assert.equal((await call("compact")).bindings.length, 2)
  assert.equal((await call("inspect", {name: "index"})).status, "stale")
  const current = await call("get", {name: "index"})
  const calls = await call("callers", {symbol: "price"})
  assert.deepEqual(calls.calls, {"one.py": [1], "two.py": [1]})
  assert.equal(Object.keys(calls.tokens).length, 1)
  assert.notEqual(first.token, current.token)
  const changes = Object.fromEntries(Object.entries(current.value).map(([p, s]) =>
    [p, {before: current.proof["file:" + p], text: s.replace("price", "rate")}]))
  const failed = await client.callTool({name:"fresh_edit", arguments:{tokens:{index:first.token}, changes}})
  assert(failed.isError)
  const proposal = await call("rename_plan", {old:"price", new:"rate"})
  assert.deepEqual(proposal.tokens, calls.tokens)
  assert.deepEqual(proposal.changes, changes)
  assert.equal(await readFile(join(root, "two.py"), "utf8"), "price(3) # price for partner")
  await call("edit", {tokens:proposal.tokens, changes:proposal.changes})
  assert.equal(await readFile(join(root, "two.py"), "utf8"), "rate(3) # price for partner")
  assert.equal(await readFile(join(root, "one.py"), "utf8"), "rate(2)")
  console.log("MCP client verified read-only defaults, reconnect, stale refusal, rename preview and two guarded writes")
} finally {
  await client?.close()
  await rm(root, {recursive:true, force:true})
}
