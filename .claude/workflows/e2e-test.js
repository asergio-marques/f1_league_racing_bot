export const meta = {
  name: 'e2e-test',
  description: 'Run end-to-end specs against the fake Discord server on this machine, and judge what each run recorded: one executor for all of them, then one verifier for each spec',
  whenToUse: 'Run by the e2e-tester skill, which prepares the report folder and has the tool write the report from the result. Requires args {checkout, python, report, repo, specs}: absolute paths, the GitHub repository as owner/name, and the names of the specs that have a script, in order. With verify set to a list of {spec, folder} it runs nothing and judges those runs, as when another machine made them. It files, posts and pushes nothing.',
  phases: [
    { title: 'Run', detail: 'the executor plays the specs one after another, waiting for each' },
    { title: 'Verify', detail: 'one verifier for each spec that ran, side by side, from its folder alone' },
  ],
}

// Nothing tests the control flow below (CLAUDE.md, "Testing"). It decides nothing: which steps went unjudged, each
// spec's result and the verdict are worked out by tools/e2e/report.py, from the runs' own records.

// The invoking runtime may hand args over as a JSON string; accept both.
const ARGS = typeof args === 'string' ? (() => { try { return JSON.parse(args) } catch (e) { return args } })() : args

const USAGE = 'e2e-test requires args {checkout, python, report, repo, specs}, or {checkout, python, report, repo, verify}. checkout, python and report are absolute paths; repo is owner/name; specs is a list of names, 00-base first; verify is a list of {spec, folder}, the folders absolute.'

if (!ARGS || !['checkout', 'python', 'report'].every(k => typeof ARGS[k] === 'string' && ARGS[k].startsWith('/')) || !/^[\w.-]+\/[\w.-]+$/.test(ARGS.repo || '')) throw new Error(USAGE)
const { checkout, python, report, repo } = ARGS
const named = s => typeof s === 'string' && /^\d\d-[a-z0-9-]+$/.test(s)
const given = ARGS.verify
if (given !== undefined && !(Array.isArray(given) && given.length && given.every(r => r && named(r.spec) && String(r.folder).startsWith('/')))) throw new Error(USAGE)
if (!given && !(Array.isArray(ARGS.specs) && ARGS.specs.length && ARGS.specs.every(named) && ARGS.specs[0] === '00-base')) throw new Error(USAGE)

// Set explicitly, so that a session on another model or effort still judges alike. The executor runs commands and
// copies what they print. The verifiers' word decides a release, and nothing after them would catch what they miss.
const EXECUTOR = { model: 'sonnet', effort: 'low' }
const VERIFIER = { model: 'opus', effort: 'high' }

const RUNS_SCHEMA = {
  type: 'object',
  required: ['runs'],
  properties: {
    runs: {
      type: 'array',
      items: {
        type: 'object',
        required: ['spec', 'ended', 'exit', 'folder', 'note'],
        properties: {
          spec: { type: 'string' },
          ended: { type: 'string', enum: ['by itself', 'stopped as hung', 'not started'] },
          exit: { type: ['integer', 'null'], description: 'the exit code, or null where there is none' },
          folder: { type: ['string', 'null'], description: 'the absolute path the last line starting with "Run: " in its log gives, or null where it has none' },
          note: { type: 'string', description: 'why it was stopped or not started, or empty' },
        },
      },
    },
  },
}

const VERIFIED_SCHEMA = {
  type: 'object',
  required: ['findings', 'looked_at', 'log_read', 'not_judged', 'notes'],
  properties: {
    findings: {
      type: 'array',
      items: {
        type: 'object',
        required: ['id', 'title', 'step', 'expected', 'happened', 'blame', 'reason', 'bot_shown_right', 'status', 'issue', 'milestone', 'compared_with', 'kind', 'priority', 'fit', 'items', 'evidence', 'draft'],
        properties: {
          id: { type: 'string', pattern: '^F\\d+$', description: 'F1, F2 and on' },
          title: { type: 'string', description: 'what is wrong, in a line, as it would head an issue' },
          step: { type: ['integer', 'null'], description: 'the first step it shows in, or null where it belongs to none' },
          expected: { type: 'string', description: 'what the step expects, the words that matter quoted' },
          happened: { type: 'string', description: 'what came instead, the words that matter quoted' },
          blame: { type: 'string', enum: ['bot', 'spec', 'tool', 'unknown'] },
          reason: { type: 'string', description: 'why it is laid there, and what shows it; for unknown, what would settle it' },
          bot_shown_right: { type: 'boolean', description: 'for the spec or the tool: whether the record shows that the bot did as it is meant to. False otherwise' },
          status: { type: 'string', enum: ['new', 'tracked', 'regression'] },
          issue: { type: ['integer', 'null'], description: 'the issue that tracks it, or that had put it right' },
          milestone: { type: ['string', 'null'], description: 'the title of that issue\'s milestone, or null where it is on none' },
          compared_with: { type: 'string', description: 'in two sentences at most: what was searched, and which earlier runs it was held against, or that there were none' },
          kind: { type: 'string', enum: ['defect', 'feature-request'] },
          priority: { type: 'string', enum: ['Critical', 'High', 'Medium', 'Low'] },
          fit: { type: ['boolean', 'null'], description: 'for a feature request: whether a league would notice it, or its fix is small and quick. Null for a defect' },
          items: { type: 'array', items: { type: 'string', pattern: '^[WP]\\d+$' }, description: 'every entry of the two lists that it explains' },
          evidence: { type: 'array', maxItems: 6, items: { type: 'string' }, description: 'the few that show it best: lines of the record or the log, file:line in the checkout, and the names of pictures, those in the evidence folder included' },
          draft: { type: 'string', description: 'the issue or the correction in full, in Markdown; empty where it is tracked already' },
        },
      },
    },
    looked_at: { type: 'array', items: { type: 'string', pattern: '^P\\d+$' }, description: 'each picture of the list that was opened and looked at' },
    log_read: { type: 'boolean', description: 'whether host.log was read from its first line to its last' },
    not_judged: {
      type: 'array',
      items: { type: 'object', required: ['step', 'why'], properties: { step: { type: ['integer', 'null'] }, why: { type: 'string' } } },
    },
    notes: { type: 'array', items: { type: 'string' }, description: 'only what the maintainer must know and no finding says' },
  },
}

const executorPrompt = () => `Run these end-to-end specs, in this order: ${ARGS.specs.join(', ')}.

- CHECKOUT: ${checkout}
- PYTHON: ${python}
- RUNS: ${report}/runs

Give one entry for each spec, in the same order.`

const verifierPrompt = r => `Judge the run of the end-to-end spec ${r.spec}.

- Its folder: ${r.folder}
- The checkout it was run from: ${checkout}. The spec is tests/e2e/${r.spec}.md in it.
- What is to be judged: ${r.folder}/to_judge.json. Where a run cut short has none, this makes it: cd ${checkout} && ${python} tools/e2e to-judge ${r.folder} > /dev/null
- The evidence folder, which you make if you need it: ${report}/evidence. Start each file's name with ${r.spec}.
- Earlier reports on this machine: the other folders beside ${report}, where there are any.
- The repository on GitHub: ${repo}. Name it in every gh command, as gh issue list --repo ${repo}: the checkout may be a copy.
- To crop a picture, use ${python}, which has Pillow. Never run the bot's code.${r.ended && r.ended !== 'by itself' ? `\n- The run did not end by itself: ${r.ended}. ${r.note}` : ''}`

let runs = given
let executor = null
if (!given) {
  phase('Run')
  log(`Running ${ARGS.specs.join(', ')}. On a small machine this can take hours.`)
  executor = await agent(executorPrompt(), { ...EXECUTOR, label: 'run', phase: 'Run', agentType: 'e2e-executor', schema: RUNS_SCHEMA })
  if (!executor) {
    // The runs may still have been made, and be judged with `verify`.
    return { runs: null, specs: {}, failed: ['run'] }
  }
  runs = executor.runs.filter(r => ARGS.specs.includes(r.spec) && r.folder)
  const without = ARGS.specs.filter(s => !runs.some(r => r.spec === s))
  if (without.length) log(`Not run: ${without.join(', ')}`)
}

phase('Verify')
const judged = await parallel(runs.map(r => () =>
  agent(verifierPrompt(r), { ...VERIFIER, label: `verify:${r.spec}`, phase: 'Verify', agentType: 'e2e-verifier', schema: VERIFIED_SCHEMA })))

const specs = {}
// The report holds each verifier's word against the folder it judged, and no other.
runs.forEach((r, i) => { specs[r.spec] = judged[i] ? { ...judged[i], folder: r.folder } : null })
const failed = runs.filter(r => !specs[r.spec]).map(r => r.spec)
if (failed.length) log(`No verifier's word on: ${failed.join(', ')}. Resume this run, or judge them again with verify.`)
return { runs: executor ? executor.runs : null, specs, failed }
