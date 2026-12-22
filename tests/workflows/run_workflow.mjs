// ABOUTME: Runs a .claude/workflows/*.js file under node with every agent stubbed, so a run costs nothing.
// ABOUTME: Reads { path, args, replies } as JSON on stdin; prints { result, error, logs, calls } as JSON.
//
// `replies` maps an agent's label to what it returns; a missing label is an error, so a test
// cannot pass on a call it did not foresee. A reply of { __throw: "why" } makes the agent fail.
// `dropped` lists the positions of the items the pipeline loses, as when a stage of it throws.
// `parallel` and `pipeline` follow the Workflow tool's documented contract: an exception inside
// either becomes a null in its place, and never reaches the script.

import { readFileSync } from 'node:fs'

const { path, args, replies, dropped } = JSON.parse(readFileSync(0, 'utf8'))
const source = readFileSync(path, 'utf8')
if (!/^(\/\/.*\n|\s*\n)*export const meta = \{/.test(source)) throw new Error('the file must open with `export const meta = {`')

const logs = []
const calls = []

async function agent(prompt, options) {
  const { label } = options
  calls.push({ label, prompt, schema: options.schema ?? null })
  if (!(label in replies)) throw new Error(`no reply stubbed for ${label}`)
  const reply = replies[label]
  if (reply && reply.__throw) throw new Error(reply.__throw)
  return reply
}

const orNull = (promise) => promise.catch(() => null)
const parallel = (thunks) => Promise.all(thunks.map((thunk) => orNull((async () => thunk())())))
const pipeline = (items, ...stages) => Promise.all(items.map((item, index) => orNull((async () => {
  if (dropped.includes(index)) throw new Error('dropped')
  let value = item
  for (const stage of stages) value = await stage(value, item, index)
  return value
})())))

const AsyncFunction = (async () => {}).constructor
const body = source.replace('export const meta', 'const meta')
const script = new AsyncFunction('args', 'agent', 'parallel', 'pipeline', 'phase', 'log', body)

let result = null
let error = null
try {
  result = await script(args, agent, parallel, pipeline, () => {}, (line) => logs.push(line))
} catch (thrown) {
  error = String(thrown.message)
}
process.stdout.write(JSON.stringify({ result, error, logs, calls }))
