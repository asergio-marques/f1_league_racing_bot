export const meta = {
  name: 'work-issue',
  description: 'Work one approved issue in stages, each ending at a gate the owner decides: check the plan against the architecture, the design files and the specs; make every test change, each with the scenario it tests, for the owner to approve before any code is written; then build, review and test until they pass',
  whenToUse: 'Run by the fix-issue, fix-issues and design-review skills, one stage per run. Requires args {stage, issue, plan, modules, ...}; the check at the head of the script says what each stage needs. Each role runs on the model and effort the script sets for it by default, which args models and efforts override. A check of an amended plan takes the last check result as previous. The check stage is read-only. The tests and build stages commit on the given branch in the given checkout, and never push or touch GitHub.',
  phases: [
    { title: 'Check', detail: 'architecture and design (issue-reviewer) side by side, then spec and acceptance (product-owner), which settles the business questions they met' },
    { title: 'Tests', detail: 'the builder makes every test change the work needs, those failing marked as expected to fail, and lists each with its scenario' },
    { title: 'Build', detail: 'the builder implements the plan, or fixes what the last round found' },
    { title: 'Review', detail: 'the issue reviewer, the code reviewer, the product owner and the tester; a design verifier where docs/design changed' },
    { title: 'Triage', detail: 'a question a checker raised outside its ground, or a builder asked part-way through a round, goes to the product owner (business) or the issue reviewer (engineering)' },
  ],
}

// Nothing tests the control flow below (CLAUDE.md, "Testing"): read a change to the loop through
// against every way a stage can end.

// The invoking runtime may hand args over as a JSON string; accept both.
const ARGS = typeof args === 'string' ? (() => { try { return JSON.parse(args) } catch (e) { return args } })() : args

// Each module's specification, the product owner's to judge, and its design file, the issue
// reviewer's.
const SPECS = {
  core: 'docs/specs/core_specification.md',
  results: 'docs/specs/results_module_specification.md',
  attendance: 'docs/specs/attendance_module_specification.md',
  signup: 'docs/specs/signup_module_specification.md',
  weather: 'docs/specs/weather_module_specification.md',
  image: 'docs/specs/image_module_specification.md',
  steward: 'docs/specs/steward_module_specification.md',
  stats: 'docs/specs/stats_module_specification.md',
}
// Only the design files that exist: the design-review skill adds a module here in the commit that
// lands its file. A check whose modules have none runs no design agent, since there is nothing to
// hold the plan to beyond architecture.md, which the architecture check already covers.
const DESIGN_FILES = {
  steward: 'docs/design/steward_module.md',
  core: 'docs/design/core.md',
  results: 'docs/design/results_module.md',
  attendance: 'docs/design/attendance_module.md',
  signup: 'docs/design/signup_module.md',
  weather: 'docs/design/weather_module.md',
  image: 'docs/design/image_module.md',
}

// Each role's model and effort. Every model and effort is set explicitly, so that a session on
// another model or effort still verifies with Opus at high. Sonnet runs the build's builder, which
// implements an approved plan against tests that already exist, and whose every round the suite,
// mypy and three or four Opus reviewers check; and the tester, which runs commands and copies their
// output, at low effort. Opus runs every other role: the tests stage's builder, whose tests
// everything after it is held to, the checkers and reviewers, and triage, each open-ended judgement
// that nothing later would catch.
const ROLE_DEFAULTS = {
  testsBuilder: { model: 'opus', effort: 'high' },
  builder: { model: 'sonnet', effort: 'high' },
  issue: { model: 'opus', effort: 'high' },
  code: { model: 'opus', effort: 'high' },
  product: { model: 'opus', effort: 'high' },
  design: { model: 'opus', effort: 'high' },
  tester: { model: 'sonnet', effort: 'low' },
  triage: { model: 'opus', effort: 'high' },
}
// fable is left out by the owner's ruling, and is refused like any model not listed. No effort
// above high is taken, by the owner's ruling on #483: an agent's cost grows with every step it
// takes, and a higher effort takes more of them for reviews that already catch what they catch.
const MODELS = ['opus', 'sonnet', 'haiku']
const EFFORTS = ['low', 'medium', 'high']

const USAGE = `work-issue requires args {stage, issue, plan, modules}. stage is check, tests or build; modules lists the modules the plan touches, from ${Object.keys(SPECS).join(', ')}. check also needs commit, the commit the plan was drafted at, and takes worktree and base when it checks an amended plan against a branch already built, and previous, the last check result for this issue, when it checks an amended plan at all. tests and build need worktree and python (absolute paths), branch and base, and take criteria, checks, decisions, citations, previous, rulings, kind ("fix" or "design-pass"), maxRounds, which may only lower what a run takes, roundBudget, the rounds a whole stage may take across its runs (tests 3, build 4 unless the owner raises it, which carries to later runs), provisional, the calls an earlier stage took on a recommendation, overruled, the ids of calls the owner has overruled, and handBuilt, a list naming the plan's commit points built by hand apart from the workflow. build takes testsHead, the commit at which the owner approved the tests at Gate 2: given it, the build may change no test after it but to remove the issue's markers. tests takes testsHead too once the build has begun, and the build's adjusted and pinned, and then accepts as passing each test whose marker the build has removed since, or that the build adjusted or added and that passes, and leaves to the build each failure that was there before the stage's own commits. Every stage takes models and efforts, each {role: value}, overriding the model or the effort of a role: the roles are ${Object.keys(ROLE_DEFAULTS).join(', ')}; a model is ${MODELS.join(', ')}, and an effort ${EFFORTS.join(', ')}.`

if (!ARGS || !['check', 'tests', 'build'].includes(ARGS.stage) || !ARGS.issue || !ARGS.plan || !Array.isArray(ARGS.modules) || !ARGS.modules.length) {
  throw new Error(USAGE)
}
const unknown = ARGS.modules.filter(m => !SPECS[m])
if (unknown.length) throw new Error(`Unknown module ${unknown.join(', ')}. ${USAGE}`)
// `models` and `efforts` override the defaults above, role by role, and are checked before any agent
// runs.
for (const [name, allowed] of [['models', MODELS], ['efforts', EFFORTS]]) {
  const given = ARGS[name] || {}
  if (typeof given !== 'object' || Array.isArray(given)) throw new Error(`${name} is {role: value}. ${USAGE}`)
  const wrong = Object.entries(given).filter(([role, v]) => !ROLE_DEFAULTS[role] || !allowed.includes(v))
  if (wrong.length) throw new Error(`${name} names ${wrong.map(([role, v]) => `${role}: ${JSON.stringify(v)}`).join(', ')}, which is not a role or not a value it takes. ${USAGE}`)
}
const settingsFor = role => ({
  model: (ARGS.models || {})[role] || ROLE_DEFAULTS[role].model,
  effort: (ARGS.efforts || {})[role] || ROLE_DEFAULTS[role].effort,
})

// Every agent is asked to answer briefly. An agent re-reads its whole conversation at every step,
// so every word it writes is paid for again at each step after; and its answer is read by the
// agents and the session after it. What the owner reads is exempt from the cut, never from the fact.
const BRIEF = `\n\n## How to answer\n\nBe brief. Make every string exact and as short as it can be: do not restate this prompt, narrate what you did, or hedge, and put in notes[] only what the caller must act on. What reaches the owner (a question, a test's scenario, a summary) stays complete and in plain terms: brevity never drops a fact from it.`
const send = (prompt, opts) => agent(`${prompt}${BRIEF}`, opts)

const { stage, plan, modules } = ARGS
const issue = String(ARGS.issue).replace(/^#/, '')
const kind = ARGS.kind || 'fix'
if (!['fix', 'design-pass'].includes(kind)) throw new Error(`kind must be "fix" or "design-pass". ${USAGE}`)
if (stage === 'check' && !ARGS.commit) throw new Error(`The check stage needs commit. ${USAGE}`)
if (ARGS.previous && ARGS.previous.stage !== stage) throw new Error(`previous is a ${ARGS.previous.stage} result, and this run is the ${stage} stage.`)
if (ARGS.adjusted !== undefined && !(Array.isArray(ARGS.adjusted) && ARGS.adjusted.every(a => a && typeof a.target === 'string'))) throw new Error(`adjusted is the build's list of {target, why}. ${USAGE}`)
if (ARGS.pinned !== undefined && !(Array.isArray(ARGS.pinned) && ARGS.pinned.every(a => a && typeof a.nodeid === 'string' && typeof a.finding === 'string'))) throw new Error(`pinned is the build's list of {nodeid, finding, scenario, expects}. ${USAGE}`)
if (ARGS.handBuilt !== undefined && !(Array.isArray(ARGS.handBuilt) && ARGS.handBuilt.every(x => typeof x === 'string' && x.trim()))) throw new Error(`handBuilt is a list naming commit points of the plan. ${USAGE}`)
if (stage !== 'check') {
  const missing = ['worktree', 'python', 'branch', 'base'].filter(k => !ARGS[k])
  if (missing.length) throw new Error(`The ${stage} stage needs ${missing.join(', ')}. ${USAGE}`)
  if (!ARGS.worktree.startsWith('/') || !ARGS.python.startsWith('/')) throw new Error(`worktree and python must be absolute paths. ${USAGE}`)
}

// ---- text helpers ---------------------------------------------------------------------------

const asText = v => (v === undefined || v === null || (Array.isArray(v) && !v.length)) ? '' : typeof v === 'string' ? v : JSON.stringify(v, null, 2)
// FNV-1a, 32 bits: for what is compared and never read, such as a list's entries or the owner's decisions; a few hundred of them are far from a collision.
const fnv = text => {
  let h = 0x811c9dc5
  for (let i = 0; i < text.length; i++) { h ^= text.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0 }
  return h.toString(16).padStart(8, '0')
}
const section = (title, v) => { const t = asText(v); return t ? `\n\n## ${title}\n\n${t}` : '' }
// A section of text the plan already holds word for word, as the skill's plan carries its criteria,
// its checks and often the owner's decisions, is left out: every agent reads the plan, and a copy
// of any part of it is paid for again at every step of every agent.
const planned = (title, v) => { const t = asText(v).trim(); return t && String(ARGS.plan || '').includes(t) ? '' : section(title, v) }

// An issue the plan takes in is closed by the same pull request, so every agent holds the work to it.
const ISSUE = `issue #${issue} (read it with: gh issue view ${issue} --json title,body,labels,comments; where the plan takes in another open issue, read that one in the same way, and hold the work to it as to the first)`
const SPEC_LIST = modules.map(m => `${m}: ${SPECS[m]}`).join('; ')
const DESIGN_LIST = modules.map(m => `${m}: ${DESIGN_FILES[m] || 'none yet, so architecture.md alone governs it'}`).join('; ')
// The plan's commit points the owner chose at Gate 1 to have built by hand, each applying a rule
// already decided, with a review of their own: the workflow neither builds them nor misses them.
const HAND_BUILT = ARGS.handBuilt || []
const handBuiltFor = who => HAND_BUILT.length
  ? section(`Commit points of the plan built by hand, apart from this workflow, and reviewed apart: ${who === 'builder' ? 'not yours to build and not owed by this stage; leave them out of remaining, and leave their commits alone' : 'none is missing work, and their commits are not yours to review'}`, HAND_BUILT)
  : ''
const DESIGN_PASS = kind === 'design-pass'
  ? '\n\nThis is a design pass\'s correction, not a fix: it must change nothing a league sees.'
  : ''

// ---- schemas --------------------------------------------------------------------------------

const EVIDENCE = { type: 'array', items: { type: 'string' }, description: 'file:line, or a command and its output' }

const QUESTION = {
  type: 'object',
  required: ['kind', 'question', 'context', 'options', 'recommendation', 'stops'],
  properties: {
    stops: { type: 'boolean', description: 'true only where the answer changes what a league can do, changes or contradicts a written rule, or cannot be undone (a schema, data a league relies on); false for wording, a log line\'s form, naming and any other call a later change can reverse, which the work then takes on your recommendation until the owner overrules it' },
    kind: { type: 'string', enum: ['business', 'engineering'], description: 'business: what the bot does, what a league sees, what a spec says; engineering: anything else' },
    question: { type: 'string', description: 'in plain terms, leading with what a league sees or what the code does' },
    context: { type: 'string', description: 'what the documents say, quoted with where, or that they say nothing' },
    options: {
      type: 'array',
      items: { type: 'object', required: ['label', 'meaning'], properties: { label: { type: 'string' }, meaning: { type: 'string', description: 'what choosing it means, for a league where it is a business question' } } },
    },
    recommendation: { type: 'string' },
    ref: { type: 'string', description: 'where this escalates a question of the builder\'s, that question\'s ref' },
  },
}
const QUESTIONS = { type: 'array', items: QUESTION }

// A question stops the stage only where its answer changes what a league can do, changes or
// contradicts a written rule, or cannot be undone. Any other, a reversible call with a
// recommendation, is taken on that recommendation and listed at the next gate, where the owner
// overrules what they will: stopping the stage for each one cost a run, a Gate 2 and hours apiece.
// A question that does not say, one no checker framed, an upheld dispute and one with no
// recommendation to take all stop, since asking the owner is the safe way to fail.
const stopsTheStage = q => q.stops !== false || !!q.unframed || !!q.finding || !String(q.recommendation || '').trim()

// The issue and the approved plan fix the scope. What a checker finds that the work does not need
// (a different fault, a neighbouring gap, a rule the issue does not name) is drafted for the
// tracker rather than asked: an answer to it would widen the work past what the owner approved, and
// each widening raises more questions of its own. The one exception is the fault being fixed, in a
// place the plan's own list of other places misses or gets wrong: marked sameFault, it corrects that
// list before Gate 1, where the owner chooses which places the work covers.
const FOLLOW_UPS = {
  type: 'array',
  items: {
    type: 'object',
    required: ['title', 'kind', 'sameFault', 'why', 'evidence'],
    properties: {
      title: { type: 'string' },
      kind: { type: 'string', enum: ['bug', 'feature-request', 'tech-debt'] },
      sameFault: { type: 'boolean', description: 'true only for the fault this plan fixes, with the same cause, in a place the plan\'s list of other places misses or gets wrong; for a place listed as having it that does not, say so in the title' },
      why: { type: 'string', description: 'what a league sees, or what it costs, in plain terms' },
      evidence: EVIDENCE,
    },
  },
  description: 'what the plan does not need, drafted for the tracker rather than asked; and each place the plan\'s list of other places misses or gets wrong, marked sameFault',
}

const ANSWER = {
  type: 'object',
  required: ['question', 'answer', 'source'],
  properties: {
    question: { type: 'string' },
    answer: { type: 'string', description: 'what the rule says, quoted, and what it means for this work' },
    source: { type: 'string', description: 'the spec rule\'s number, or the document and section' },
    ref: { type: 'string', description: 'where this settles a question of the builder\'s, that question\'s ref' },
  },
}

const ARCHITECTURE_SCHEMA = {
  type: 'object',
  required: ['rulesTouched', 'breachesRemoved', 'breachesAdded', 'notYetBuilt', 'planChanges', 'questions', 'raised', 'followUps', 'notes'],
  properties: {
    rulesTouched: {
      type: 'array',
      items: {
        type: 'object',
        required: ['section', 'change', 'keeps', 'evidence'],
        properties: {
          section: { type: 'string', description: 'the rule of architecture.md by its number, as [ARC-DAT-006], or its section where no rule governs the change' },
          change: { type: 'string', description: 'the planned change it governs' },
          keeps: { type: 'boolean' },
          remedy: { type: 'string', description: 'where it does not keep it, what the plan must change' },
          evidence: EVIDENCE,
        },
      },
    },
    breachesRemoved: {
      type: 'array',
      items: {
        type: 'object',
        required: ['entry', 'list', 'removedByPlan', 'advice'],
        properties: {
          entry: { type: 'string', description: 'the ratchet line, as written' },
          list: { type: 'string', description: 'where it is listed, file:line' },
          removedByPlan: { type: 'boolean' },
          advice: { type: 'string', description: 'delete the line in the commit that removes it; or the cost of removing it here; or leave it to the issue it names' },
        },
      },
    },
    breachesAdded: {
      type: 'array',
      items: { type: 'object', required: ['what', 'rule', 'evidence'], properties: { what: { type: 'string' }, rule: { type: 'string' }, evidence: EVIDENCE } },
    },
    notYetBuilt: {
      type: 'array',
      items: {
        type: 'object',
        required: ['rule', 'today', 'carriedBy'],
        properties: { rule: { type: 'string' }, today: { type: 'string', description: 'how far the plan meets it with today\'s code' }, carriedBy: { type: 'string', description: 'the open issue that carries the rest' } },
      },
    },
    planChanges: { type: 'array', items: { type: 'string' }, description: 'every change the plan must make to keep to the architecture' },
    questions: { ...QUESTIONS, description: 'engineering questions for the owner that no written rule settles' },
    raised: { ...QUESTIONS, description: 'business questions met on the way, passed on to the product owner untouched' },
    followUps: FOLLOW_UPS,
    notes: { type: 'array', items: { type: 'string' } },
  },
}

const DESIGN_SCHEMA = {
  type: 'object',
  required: ['modules', 'questions', 'raised', 'followUps', 'notes'],
  properties: {
    modules: {
      type: 'array',
      items: {
        type: 'object',
        required: ['module', 'designFile', 'exists', 'sectionsTouched', 'designChanges'],
        properties: {
          module: { type: 'string' },
          designFile: { type: 'string' },
          exists: { type: 'boolean', description: 'false: checked against architecture.md alone, and nothing is owed' },
          sectionsTouched: {
            type: 'array',
            items: {
              type: 'object',
              required: ['section', 'keeps', 'evidence'],
              properties: { section: { type: 'string' }, keeps: { type: 'boolean' }, remedy: { type: 'string' }, evidence: EVIDENCE },
            },
          },
          designChanges: {
            type: 'array',
            items: { type: 'object', required: ['section', 'change'], properties: { section: { type: 'string' }, change: { type: 'string' } } },
            description: 'the changes the design file needs because of the work: documents owed',
          },
        },
      },
    },
    questions: { ...QUESTIONS, description: 'engineering questions for the owner that no written rule settles' },
    raised: { ...QUESTIONS, description: 'business questions met on the way, passed on to the product owner untouched' },
    followUps: FOLLOW_UPS,
    notes: { type: 'array', items: { type: 'string' } },
  },
}

const PRODUCT_PLAN_SCHEMA = {
  type: 'object',
  required: ['specRules', 'criteria', 'questions', 'citations', 'documentsOwed', 'raised', 'followUps', 'notes'],
  properties: {
    specRules: {
      type: 'array',
      items: {
        type: 'object',
        required: ['rule', 'source', 'status'],
        properties: {
          rule: { type: 'string', description: 'the rule, quoted; for a missing one, what no rule covers' },
          source: { type: 'string', description: 'the rule\'s number, or the document and section; for a missing one, the specification it belongs in' },
          status: { type: 'string', enum: ['follows', 'would-change', 'missing', 'at-odds-with-code', 'unclear'], description: 'missing: no rule covers what the plan does. at-odds-with-code: the bot does otherwise and no open issue settles it; a rule an open issue is to bring the bot to is one the plan follows, the issue named in note. Every status but follows carries a question for the owner, save where note quotes what the owner decided in the issue' },
          note: { type: 'string' },
        },
      },
    },
    criteria: {
      type: 'array',
      items: {
        type: 'object',
        required: ['criterion', 'source'],
        properties: { criterion: { type: 'string', description: 'one thing a league will see once the work lands' }, source: { type: 'string' } },
      },
    },
    questions: { ...QUESTIONS, description: 'for the owner: every rule the plan would change or that is missing, unless the owner has decided it in the issue, and every spec that is ambiguous, or at odds with the code with no open issue to settle it, where the plan cannot be built without the answer; and each question passed on to you that no written rule settles, with its ref' },
    citations: { type: 'array', items: ANSWER, description: 'questions the plan raises, or passed on to you with a ref, that a written rule settles' },
    documentsOwed: {
      type: 'array',
      items: { type: 'object', required: ['document', 'section', 'why'], properties: { document: { type: 'string' }, section: { type: 'string' }, why: { type: 'string' } } },
    },
    raised: { ...QUESTIONS, description: 'engineering questions met on the way, passed on to the issue reviewer untouched' },
    followUps: FOLLOW_UPS,
    notes: { type: 'array', items: { type: 'string' } },
  },
}

const FINDING = {
  type: 'object',
  required: ['id', 'title', 'material', 'why', 'fix', 'evidence'],
  properties: {
    id: { type: 'string', description: 'unique, of the form your prompt gives' },
    title: { type: 'string' },
    material: { type: 'boolean', description: 'true where it keeps the loop going; false for wording, naming, layout and tidy-ups, unless the text states something false, misleads a league or misstates what a test does' },
    why: { type: 'string', description: 'the rule broken, with its source; or, for a defect, the concrete failure scenario' },
    fix: { type: 'string', description: 'what would settle it' },
    evidence: EVIDENCE,
  },
}

const TRIAGE_SCHEMA = {
  type: 'object',
  required: ['answers', 'escalations', 'duplicates', 'findings'],
  properties: {
    answers: { type: 'array', items: ANSWER },
    escalations: QUESTIONS,
    duplicates: {
      type: 'array',
      items: { type: 'object', required: ['ref', 'of'], properties: { ref: { type: 'string' }, of: { type: 'string', description: 'the question already handled that it repeats' } } },
      description: 'questions that repeat one already handled: neither answered nor escalated',
    },
    findings: { type: 'array', items: FINDING, description: 'where a cited rule means the branch must change' },
  },
}

// ---- agents ---------------------------------------------------------------------------------

// A question carries a ref: b<round>-<n> for the builder's, r<round>-<n> or c<n> for one a checker
// raised. A ref field may name several, so refs are read by pattern.
const refsIn = x => String((x && x.ref) || '').match(/\b(?:b\d+-\d+|r\d+-\d+|c\d+)\b/g) || []

// A question a checker meets outside its own ground is triaged by the checker who owns it: the
// product owner for business, the issue reviewer for engineering. Neither decides: each cites a
// written rule or escalates to the owner. A triager that fails leaves its questions escalated,
// since asking the owner is the safe way to fail.
// `handled` holds the questions already answered or put to the owner, so that a question two
// checkers both met reaches the owner once. `jobs` says, for each kind, whose questions these are.
const RAISED_JOBS = {
  business: 'Business questions raised by checkers whose ground they are not, for',
  engineering: 'Engineering questions raised by checkers whose ground they are not, for',
}
const triage = async (questions, tag, where, context, handled = [], jobs = RAISED_JOBS) => {
  const business = questions.filter(q => q.kind === 'business')
  const engineering = questions.filter(q => q.kind !== 'business')
  const ask = (qs, who, job) => send(
    `${job} ${ISSUE}. ${where}\n\nAnswer each question below as your instructions say: cite a written rule in answers[], or escalate it to the owner in escalations[], marked stops as your instructions say, keeping the question's ref on what settles it, and copying the question word for word into answers[].question. A question that asks the same as one already handled, listed below, goes in duplicates[] with its ref, and is neither answered nor escalated. Where a cited rule means the work must change, add a material finding saying what, in findings[], with an id of the form ${who}-${tag}-t<n>. Never run pytest.${context}${section('Questions', qs)}${section('Already answered or put to the owner', handled)}`,
    { ...settingsFor('triage'), label: `triage:${tag}:${who}`, phase: 'Triage', agentType: who === 'product' ? 'product-owner' : 'issue-reviewer', schema: TRIAGE_SCHEMA },
  )
  const [b, e] = await parallel([
    () => business.length ? ask(business, 'product', jobs.business) : Promise.resolve(null),
    () => engineering.length ? ask(engineering, 'issue', jobs.engineering) : Promise.resolve(null),
  ])
  const settled = (r, qs, who) => {
    if (r) return r
    if (qs.length) log(`The ${who}'s triage returned nothing; its ${qs.length} question(s) go to the owner.`)
    return { answers: [], escalations: qs.map(q => ({ ...q, unframed: true })), duplicates: [], findings: [] }
  }
  const rb = settled(b, business, 'product owner')
  const re = settled(e, engineering, 'issue reviewer')
  const result = {
    answers: [...rb.answers, ...re.answers],
    escalations: [...rb.escalations, ...re.escalations],
    duplicates: [...rb.duplicates, ...re.duplicates],
    findings: [...rb.findings.map(f => ({ ...f, lane: 'product' })), ...re.findings.map(f => ({ ...f, lane: 'issue' }))],
  }
  // A question the triage neither settled nor named as a duplicate goes to the owner as asked.
  const returned = new Set([...result.answers, ...result.escalations, ...result.duplicates].flatMap(refsIn))
  const lost = questions.filter(q => !returned.has(q.ref))
  if (lost.length) log(`The triage left out ${lost.length} question(s); they go to the owner.`)
  result.escalations.push(...lost.map(q => ({ ...q, unframed: true })))
  return result
}

// ---- the check stage ------------------------------------------------------------------------

if (stage === 'check') {
  const { commit } = ARGS
  // An amended plan, after the owner refused the result at acceptance, is checked against the
  // branch as it stands rather than against the commit it was first drafted at.
  const branchNote = ARGS.worktree && ARGS.base
    ? ` This plan amends work already built: the branch is checked out at ${ARGS.worktree}, and its work since ${ARGS.base} is git -C ${ARGS.worktree} log ${ARGS.base}..HEAD. Check the amendment against the code as the branch has it, reading files under that path.`
    : ''
  const head = `${ISSUE}. The plan was drafted at commit ${commit}.${branchNote} The modules it touches: ${modules.join(', ')}.${DESIGN_PASS} The issue and this plan fix the scope: ask only what the plan cannot be built without. A different fault, a neighbouring gap, or a rule or defect the plan neither touches nor causes is not a question: draft it in followUps[] for the tracker. A fix's plan lists, under "Other places", every other place that could have the same fault, meaning the same cause, and recommends which of them this work covers: a place it misses or gets wrong goes in followUps[] with sameFault true, and a place it names and leaves alone is the owner's to choose, not a finding. What the plan touches or causes, every rule of the architecture and the specs included, is in scope.`
  const context = `${section('The plan', plan)}${planned('The owner\'s decisions so far', ARGS.decisions)}`
  // A re-check of an amended plan gives each checker the plan as it last checked it and its own
  // earlier result, and asks it to judge what the amendment changes: a checker starting over re-reads
  // everything the amendment left alone. A checker whose earlier result was lost, or a check with no
  // earlier plan recorded, checks in full. A question the owner has answered since is not carried
  // over, even where the answer lands in the decisions alone and leaves the plan's text as it was.
  const earlier = ARGS.previous || null
  const amended = lane => {
    const was = earlier && earlier.plan ? earlier[lane] : null
    if (!was) return ''
    return `${section('This plan amends one checked before. The plan as it was then checked', earlier.plan)}${section('Your earlier result on it', was)}\n\nJudge what the amendment changes: carry over each entry of your earlier result that the amendment leaves as it was, and re-examine each entry it touches, checking in full whatever it adds. A question of your earlier result that the owner's decisions above answer is settled, and is not carried over, whether or not the amendment changes the plan's text.`
  }

  phase('Check')
  log(`Checking the plan for #${issue} against the architecture, the design files (${DESIGN_LIST}) and the specs (${SPEC_LIST}).`)
  // With no design file among the modules there is nothing for a design agent to check: the result
  // it would give is written here instead, and says so.
  const noDesignFile = !modules.some(m => DESIGN_FILES[m])
  if (noDesignFile) log('No module the plan touches has a design file yet, so no design agent runs.')
  // The architecture and design checks run first, side by side, and the product owner after them,
  // settling in the same pass the business questions they met: triaging those apart cost an agent in
  // every check that raised one (#483), for the same judgement. Only the engineering questions the
  // product owner meets still go to a triage of their own. A question passed on that the product
  // owner neither settles nor asks goes to the owner as it was asked.
  const [architecture, design] = await parallel([
    () => send(`Job 1 — check a plan against the architecture. ${head}${context}${amended('architecture')}`,
      { ...settingsFor('issue'), label: 'check:architecture', phase: 'Check', agentType: 'issue-reviewer', schema: ARCHITECTURE_SCHEMA }),
    () => noDesignFile
      ? Promise.resolve({
        modules: modules.map(m => ({ module: m, designFile: 'none', exists: false, sectionsTouched: [], designChanges: [] })),
        questions: [],
        raised: [],
        followUps: [],
        notes: ['No module the plan touches has a design file yet, so no design agent ran: each is held to docs/design/architecture.md alone, which the architecture check covers, and no design document is owed.'],
      })
      : send(`Job 2 — check a plan against the design files. ${head} The design file for each: ${DESIGN_LIST}.${context}${amended('design')}`,
        { ...settingsFor('issue'), label: 'check:design', phase: 'Check', agentType: 'issue-reviewer', schema: DESIGN_SCHEMA }),
  ])
  const ASKED_ALREADY = 'put to the owner already'
  // A ref is never used twice across a plan's checks: a re-check shows each checker its earlier
  // result, refs and all, and a product owner carrying over an earlier citation would otherwise
  // settle by its ref a new question that happens to take the same one. A question passed on counts
  // as settled only by an entry carrying its ref or its words.
  let refs = earlier ? Math.max(Number(earlier.refsUsed) || 0, ...(JSON.stringify(earlier).match(/\bc\d+\b/g) || []).map(r => Number(r.slice(1)))) : 0
  const norm = text => String(text || '').toLowerCase().replace(/\s+/g, ' ').trim()
  const passedOn = [architecture, design].filter(Boolean).flatMap(r => r.raised).map(q => ({ ...q, ref: `c${++refs}` }))
  const forProduct = passedOn.filter(q => q.kind === 'business')
  const passedHandled = [...(architecture ? architecture.questions : []), ...(design ? design.questions : [])].map(q => q.question)
  const product = await send(`Job 1 — a plan. ${head} The specs: ${SPEC_LIST}, and the core specification wherever the plan touches core's rules.${context}${amended('product')}${forProduct.length ? `${section('Business questions the architecture and design checks met, passed on to you', forProduct)}${section('Already put to the owner', passedHandled)}\n\nSettle each question passed on to you as one of your own, keeping its ref on what settles it: cite a written rule in citations[], copying the question word for word, or put it to the owner in questions[]. One that asks the same as a question already put to the owner is settled by it: cite that in citations[] with the question's ref, as source "${ASKED_ALREADY}".` : ''}`,
    { ...settingsFor('product'), label: 'check:product', phase: 'Check', agentType: 'product-owner', schema: PRODUCT_PLAN_SCHEMA })
  const failed = [['architecture', architecture], ['design', design], ['product', product]].filter(([, r]) => !r).map(([k]) => k)
  if (failed.length) log(`No result for: ${failed.join(', ')}. Resume the run before relying on the check.`)

  const settling = product ? [...product.citations, ...product.questions] : []
  const settledRefs = new Set(settling.flatMap(refsIn))
  const settledWords = new Set(settling.map(x => norm(x.question)))
  const unsettled = forProduct.filter(q => !settledRefs.has(q.ref) && !settledWords.has(norm(q.question))).map(q => ({ ...q, unframed: true }))
  if (unsettled.length) log(`The product owner left ${unsettled.length} question(s) passed on to it unsettled; they go to the owner.`)
  const raised = [...passedOn.filter(q => q.kind !== 'business'), ...(product ? product.raised : []).map(q => ({ ...q, ref: `c${++refs}` }))]
  const triaged = raised.length
    ? await triage(raised, 'check', `The plan was drafted at commit ${commit}.${branchNote}`, context,
      [...(product ? product.questions : []), ...(architecture ? architecture.questions : []), ...(design ? design.questions : [])].map(q => q.question))
    : { answers: [], escalations: [], duplicates: [], findings: [] }

  const asked = [
    ...(product ? product.questions : []),
    ...(architecture ? architecture.questions : []),
    ...(design ? design.questions : []),
    ...unsettled,
    ...triaged.escalations,
  ]
  // A reversible call is assumed on its recommendation and listed in the plan for the owner to
  // overrule at Gate 1, rather than asked on its own.
  const questions = asked.filter(stopsTheStage)
  const assumed = asked.filter(q => !stopsTheStage(q))
  // Every spec rule the plan does not simply follow is the owner's to settle; the calling session
  // makes sure each one reaches them as a question.
  const specRulesToSettle = product ? product.specRules.filter(r => r.status !== 'follows') : []
  log(`Questions for the owner: ${questions.length}. Assumed on a recommendation: ${assumed.length}. Spec rules to settle: ${specRulesToSettle.length}. Breaches the plan would add: ${architecture ? architecture.breachesAdded.length : '?'}.`)
  return {
    stage,
    issue,
    commit,
    // The plan checked, for a re-check of its amendment to be given, and the last ref used.
    plan,
    refsUsed: refs,
    architecture,
    design,
    product,
    questions,
    assumed,
    specRulesToSettle,
    citations: [...(product ? product.citations.filter(c => c.source !== ASKED_ALREADY) : []), ...triaged.answers],
    planChanges: [...(architecture ? architecture.planChanges : []), ...triaged.findings.map(f => f.fix)],
    // Drafts for the tracker, shown at Gate 1 beside the plan, never put to the owner as questions.
    followUps: [['architecture', architecture], ['design', design], ['product', product]]
      .flatMap(([lane, r]) => ((r && r.followUps) || []).map(f => ({ ...f, lane }))),
    failed,
  }
}

// ---- the round loop, shared by the tests and build stages -----------------------------------

const { worktree, python, branch, base } = ARGS
// The commit at which the owner approved the tests at Gate 2. From it the build changes no test but
// to remove the issue's markers and rewrite import lines: any other test
// change it needs goes to the owner as a proposal, and the tests stage makes it.
// The tests stage takes it too where the build has begun, to know which tests the build has made
// pass since: each of those passes as committed, and is not a test that pins nothing.
const testsHead = stage !== 'check' ? ARGS.testsHead || (ARGS.previous && ARGS.previous.testsHead) || null : null
const BIN = python.slice(0, python.lastIndexOf('/'))
// Every round of a stage counts against its budget, across all its runs: a stage run again after
// the owner's answers carries on from previous.lastRound instead of starting a fresh allowance, as
// it did when #442's tests stage reached its seventh round over five runs. A stage that spends its
// budget stops as `capped`, and the owner decides what next; only they raise it, through
// roundBudget. maxRounds may lower what one run takes, never raise it.
const ROUND_BUDGET = { tests: 3, build: 4 }
if (ARGS.roundBudget !== undefined && !(Number.isInteger(Number(ARGS.roundBudget)) && Number(ARGS.roundBudget) > 0)) throw new Error(`roundBudget is a whole number of rounds. ${USAGE}`)
const LANE_NAMES = { issue: 'issue reviewer', code: 'code reviewer', product: 'product owner', design: 'design verifier' }

// A stage that stopped for the owner is run again with its last result as `previous` and the
// owner's answers in `decisions`: its rounds, findings and citations carry on where it stopped.
const previous = ARGS.previous || null
const offset = previous ? previous.lastRound : 0
// A raised budget carries to the stage's later runs. A run the owner starts, after answering its
// questions, asking for changes at its gate or deciding anything since, always gets at least one round, so that their answer
// is acted on rather than met with `capped`; where that round cannot pass, the stage stops as
// `capped` again and the owner chooses once more.
const stageBudget = Math.max(Number(ARGS.roundBudget) || 0, (previous && previous.roundBudget) || 0, ROUND_BUDGET[stage])
// The owner has spoken since a run that stopped short, capped or stalled included, where the
// decisions differ from those it ran with: a tests stage run again for a test the owner approved
// after a capped build was met with capped and no agent at all (#482 slice 4).
const decisionsDigest = fnv(asText(ARGS.decisions))
const ownerRerun = !!previous && (['passed', 'question'].includes(previous.status) || (previous.decisionsDigest !== undefined && previous.decisionsDigest !== decisionsDigest))
const left = Math.max(stageBudget - offset, ownerRerun ? 1 : 0)
const maxRounds = Math.min(left, Number(ARGS.maxRounds) || left)
const ledger = new Map((previous ? previous.ledger : []).map(f => [f.id, { ...f }]))
// Rules cited in an earlier stage, such as the tests stage's for the build, arrive in `citations`.
// Both the run's own and those passed in: a build resumed after a tests stage run again is given
// that run's citations, which its own `previous` never saw.
const citations = [...(previous ? previous.citations : []), ...(ARGS.citations || [])]
  .filter((c, i, all) => all.findIndex(d => d.question === c.question && d.source === c.source && d.answer === c.answer) === i)
const commits = previous ? [...previous.commits] : []
// How far each checker has reviewed the branch: for each lane, how many of the stage's commits there
// were when it last returned a result. A later review is limited to the commits since, since an
// agent re-reading the whole branch every round pays for it every round. A lane that returned
// nothing is dropped from the map, and reviews in full next time, as one that has never run does.
const reviewedAt = { ...(previous && previous.reviewedAt ? previous.reviewedAt : {}) }
// An entry of the tests stage's lists as it is remembered between rounds and runs: by its key, its
// change, its label and one short hash of what it says, never its text. The lists as each reviewer
// and the owner last saw them are compared with the list as it stands, and nothing else is read of
// them; kept in full, two copies of every entry went into every result, which then grew too large
// to carry into the next run whole, and a run carried without them sent both reviewers the whole
// list again and lost the Gate 2 report's marks (#482 slice 3). Not alreadyPasses: a test the build
// has made pass since is the same test.
const DESCRIBED = ['scenario', 'expects', 'before', 'why', 'criterion', 'what', 'affects']
const described = (entry, f) => JSON.stringify(f === 'affects' ? [...(entry.affects || [])].sort() : entry[f] || '')
const digestOf = e => fnv(DESCRIBED.map(f => described(e, f)).join('|'))
// A parametrised test is one function, whatever cases it runs: it is compared without them.
const bareId = id => String(id || '').replace(/\[.*\]$/, '')
const supportKey = s => `${s.file}::${s.name}`
// The list as a reviewer last saw it: for each entry, a hash of its key against its change and the
// hash of what it says. Nothing else is read of it, and with the keys written out it was the largest
// part of a result carried into the next run, which then no longer fitted in a script (#482 slice 4).
const seenEntry = e => `${e.change}:${e.digest || digestOf(e)}`
const seenList = (tests, support) => ({
  t: Object.fromEntries((tests || []).map(t => [fnv(bareId(t.nodeid)), seenEntry(t)])),
  s: Object.fromEntries((support || []).map(x => [fnv(supportKey(x)), seenEntry(x)])),
})
const compactEntry = (e, support) => e.digest ? e : {
  ...(support ? { file: e.file, name: e.name } : { nodeid: e.nodeid }),
  change: e.change,
  ...(e.label ? { label: e.label } : {}),
  digest: digestOf(e),
}
const compactList = (tests, support) => ({ tests: (tests || []).map(t => compactEntry(t, false)), support: (support || []).map(x => compactEntry(x, true)) })
// The tests stage's lists as each of its reviewers, the issue reviewer and the product owner, was
// last given them. A reviewer is given every entry with its scenario the first time, and after that
// only the entries new or changed since in full, the rest in short: the long descriptions are most
// of a round's prompt, and re-reading them every round is paid for every round. A lane that
// returned nothing is dropped, and is given the whole list again.
const listSeen = Object.fromEntries(Object.entries(previous && previous.listSeen ? previous.listSeen : {}).map(([lane, seen]) => [lane, seen.t ? seen : seenList(seen.tests, seen.support)]))
const separateDefects = previous ? [...previous.separateDefects] : []
// The tests the build adjusted after Gate 2 because the plan's change broke them, for Gate 3.
// A tests stage run again after the build is given the build's list, as `adjusted`.
const adjusted = [...(previous && previous.adjusted ? previous.adjusted : []), ...(ARGS.adjusted || [])]
// The tests the build added after Gate 2 to pin a fix it made for a material finding, for Gate 3
// (#892). Without them each such fix stopped the build for the owner and ran the tests stage again:
// about a third of the material findings from a stage's second round on. A tests stage run again
// after the build is given the build's list, as `pinned`, and counts each as made to pass.
const pinned = [...(previous && previous.pinned ? previous.pinned : []), ...(ARGS.pinned || [])]
  .filter((a, i, all) => all.findIndex(b => b.nodeid === a.nodeid) === i)
let lastFailures = previous ? [...previous.lastFailures] : []
// The reversible calls taken on a checker's recommendation rather than asked (stopsTheStage): they
// bind the builder until the owner overrules them at the gate, and no checker asks them again.
// Each has an id the owner overrules it by (`overruled`), which drops it: the owner's answer goes
// into `decisions` in its place. The tests stage's calls reach the build through `provisional`, as
// its citations do. A call is shown at one gate only: `atGate` marks those already shown.
const sameCall = text => String(text).toLowerCase().replace(/\s+/g, ' ').trim()
const provisional = []
for (const p of [...(previous && previous.provisional ? previous.provisional : []), ...(ARGS.provisional || [])]) {
  if (!provisional.some(x => sameCall(x.question) === sameCall(p.question))) provisional.push({ ...p })
}
const overruled = ARGS.overruled || []
const unknownCalls = overruled.filter(id => !provisional.some(p => p.id === id))
if (unknownCalls.length) throw new Error(`overruled names calls that are not among the provisional ones: ${unknownCalls.join(', ')}`)
for (const id of overruled) provisional.splice(provisional.findIndex(p => p.id === id), 1)
let nextCall = 1 + Math.max(0, ...provisional.map(p => Number(String(p.id || '').replace(/^p/, '')) || 0))
// Takes the calls not already taken, and returns those it took: a checker asking one again is not a
// new call, and does not hold the round back.
const takeProvisionally = (qs, k) => {
  const fresh = qs.filter((q, i) => !provisional.some(p => sameCall(p.question) === sameCall(q.question)) && qs.findIndex(x => sameCall(x.question) === sameCall(q.question)) === i)
  provisional.push(...fresh.map(q => ({ id: `p${nextCall++}`, ref: q.ref || '', kind: q.kind, question: q.question, recommendation: q.recommendation, round: k })))
  return fresh
}
// A builder's question a checker settled from a written rule within the round is listed with the
// calls taken, so that the owner sees it at the gate and can overrule it as any other.
const takeSettled = (answers, asked, k) => {
  const fresh = answers.filter((a, i) => !provisional.some(p => sameCall(p.question) === sameCall(a.question)) && answers.findIndex(x => sameCall(x.question) === sameCall(a.question)) === i)
  provisional.push(...fresh.map(a => {
    const q = asked.find(x => refsIn(a).includes(x.ref)) || {}
    return { id: `p${nextCall++}`, ref: a.ref || '', kind: q.kind || '', question: a.question, recommendation: `${a.answer} (${a.source})`, round: k, settled: true }
  }))
  return fresh
}
const PROVISIONAL = 'Calls taken on a checker\'s recommendation, for the owner to confirm or overrule at the gate'
let written = previous && previous.tests ? [...previous.tests] : []
let supportWritten = previous && previous.support ? [...previous.support] : []
// The tests stage's lists as the owner last saw them at Gate 2, so that the report can mark what
// is new or changed since: taken from a run that passed, which is what reached the gate, and
// carried unchanged through any run that stopped short of it.
const shown = stage !== 'tests' || !previous ? null
  : previous.status === 'passed' ? compactList(previous.tests, previous.support)
    : previous.shown ? compactList(previous.shown.tests, previous.shown.support) : null
// Every design file the branch has changed. Once there is one, the design verifier runs in every
// round, so that a design finding is always judged by the verifier and never closed on the
// builder's word.
const designFiles = new Set(previous && previous.designFiles ? previous.designFiles : [])
// The owner's rulings, in `rulings` as {<finding id>: "fix" or "leave"}. On a dispute: one left as
// built is closed, and any other goes back to the builder, which follows the ruling. On a minor
// finding: one the owner wants made becomes material, so that its checker must confirm it like
// any other, and one left is closed. On an open material finding: one left as built is closed, as
// the owner may rule where its only remedy is a test change they refused (#483).
const rulings = ARGS.rulings || {}
const badRulings = Object.entries(rulings).filter(([, v]) => v !== 'fix' && v !== 'leave')
if (badRulings.length) throw new Error(`A ruling is "fix" or "leave", not: ${badRulings.map(([id, v]) => `${id}: ${JSON.stringify(v)}`).join(', ')}`)
const unknownRulings = Object.keys(rulings).filter(id => !ledger.has(id))
if (unknownRulings.length) throw new Error(`rulings name findings previous does not hold: ${unknownRulings.join(', ')}. rulings carries the last result's findings only.`)
const unruled = [...ledger.values()].filter(f => f.status === 'upheld' && !rulings[f.id]).map(f => f.id)
if (unruled.length) throw new Error(`previous holds disputes the owner has not ruled on: ${unruled.join(', ')}. Pass each in rulings as "fix" or "leave".`)
for (const f of ledger.values()) {
  const ruling = rulings[f.id]
  if (!ruling) continue
  if (f.status === 'upheld') {
    if (ruling === 'leave') { f.status = 'closed'; f.ownerLeft = true }
    else { f.status = 'open'; f.ownerRuled = true; f.asked = false }
  } else if (f.ownerWants ? ['open', 'fixed', 'disputed'].includes(f.status) : (!f.material && f.status === 'open')) {
    if (ruling === 'fix') { f.material = true; f.ownerWants = true }
    else { f.status = 'closed'; f.ownerLeft = true }
  } else if (ruling === 'leave' && f.material && ['open', 'fixed', 'disputed'].includes(f.status)) {
    // An open material finding the owner leaves as built is closed: one whose only remedy is a test
    // change the owner refused had nowhere else to go, and held a green stage to its round budget.
    f.status = 'closed'
    f.ownerLeft = true
  }
}

const STAGE_NAME = stage === 'tests' ? 'the tests stage, where every test change is made and no production code is added' : 'the build'
const WHERE = `Work only in the checkout at ${worktree}, on branch ${branch}. First check that git -C ${worktree} branch --show-current prints ${branch}; if it does not, change nothing and report onBranch false. Run every git command as git -C ${worktree}, and read and edit files under ${worktree} only. The branch's work starts at ${base}.`
const BRANCH_READ = `The branch is checked out at ${worktree}, on ${branch}, and its work starts at ${base}: read git -C ${worktree} log ${base}..HEAD, git -C ${worktree} diff ${base}...HEAD, and the files under ${worktree}.`
const NO_PYTEST = `Never run pytest: ${stage === 'build' ? 'the suite is running beside you, and a second session corrupts it' : 'the tester has run what is needed'}.`

// One way to run pytest for every agent, short runs included: detached, behind the lock, and
// waited on through its process. A foreground run can outlast the ten-minute cap on one shell
// call, waiting for the lock or running, and a call cut off mid-run leaves the lock held by a
// pytest nobody reads.
const RUN_PYTEST = `How to run pytest here, for a handful of tests and the whole suite alike: always from ${worktree}, behind the test lock, with the pinned interpreter, so that the run tests this checkout's code. Start it detached, and wait on it through its process:

    cd ${worktree} && rm -f LOG LOG.exit && nohup bash -c 'flock -E 75 -w 3600 /tmp/f1-pytest.lock env PYTHONPATH=src ${python} -m pytest <targets> -q > LOG 2>&1; echo $? > LOG.exit' > /dev/null 2>&1 & echo $!
    timeout 540 tail --pid=<that pid> -f /dev/null; cat LOG.exit 2>/dev/null || echo still running

where LOG is a file under /tmp named for the run. Repeat the second line, each Bash call with a timeout of 600000 ms, until the exit code appears: another run may hold the lock for a quarter of an hour, and a shell call is cut off after ten minutes. Then read LOG. An exit code of 75 is flock giving up after an hour without the lock, which is the host's problem and not the code's. Never wait with sleep, pgrep or pkill; never read an exit code through a pipe such as | tail; never start a second pytest session while one of yours runs; and never edit a file while a run you started is going.`

const BUILDER_RULES = `The rules of the work:
- Stay inside the approved plan. A separate defect you notice, or a change the work does not need, goes in separateDefects[], as a draft for the tracker; it is not made here.
- Commit at the plan's commit points, one change per commit. Stage every path by name, from git -C ${worktree} status --porcelain; never git add -A, git add . or git commit -a. Give each commit a one-line subject in lower case and the past tense, as the branch's history does, with no trailer of any kind.
- Move or rename a file with git mv, in a commit apart from any change to its content.
- Every change to production code carries its tests (CLAUDE.md, "Testing"). Before each commit, run the tests that cover what you changed, as below; before each commit that touches src/, run ${BIN}/mypy and ${BIN}/python tools/lint from ${worktree}. The linter lists today's breaches in the KNOWN_ tables of tools/lint/: delete each line the plan names in the commit that removes its breach, and never add one. An entry in any other list there, such as a new table's owner, a store in memory or an exception with its reason, is made only where the plan names it. Do not run the whole suite: the round's tester does.
- Where the owner's decisions call for a change to a specification or a guide, that change is owed by this work: in the build, make it in a commit of its own, in the document's own voice. A new spec rule takes the number after the highest in its section, a section being every rule under one prefix, and no number is given to another rule (CLAUDE.md, "Specification rules").
- Never push, never touch GitHub, never file anything, and never pip install into the shared virtualenv.
- Where the plan, the owner's decisions and the rules cited to you do not settle something, return it as a question rather than guess: kind "business" for anything about what the bot does, what a league sees or what a spec says, and "engineering" for the rest. Carry on with whatever it does not block, and set blocked only where nothing is left that you can do.
- Finish with everything committed, new files included: git -C ${worktree} status --porcelain --untracked-files=all prints nothing.
- Work in a piece of the round, not the whole of it: carry out at most three of the plan's commit points, or of the findings this round owes, and once you have made some forty tool calls, stop at your next commit. Then finish as above, return planComplete false, and say in remaining what is left: another builder carries on from your commits.

${RUN_PYTEST}`

// A builder works a round in pieces, each a fresh agent carrying on from the last one's commits.
// An agent re-reads its whole conversation at every step, so one builder carrying a whole stage
// costs roughly the square of its steps; pieces of a few commit points keep each conversation
// short. The cap bounds a round whose builder never finishes: reaching it, the round is reviewed
// as it stands, and cannot pass, since the plan is not complete.
const MAX_PIECES = 8

// The command that lists what the branch changes under tests/, which the builder's lists must
// match entry for entry (tools/changed_tests.py).
// Every string naming the issue as a reason under tests/: a marker's own, on a test or held in a
// constant, or the constant a marker names its reason through, which a search for reason="#N: alone
// missed, leaving a test marked as the build passed (#483). A docstring that opens """#N: is not one:
// a tests stage may name the issue at the head of a test's docstring, and the build may not change it.
const MARKER_GREP = `git -C ${worktree} grep -n -E '(^|[^"])"#${issue}:' -- tests/`
const CHANGED_TESTS = (from, markers = stage === 'build') => `cd ${worktree} && ${python} tools/changed_tests.py --repo ${worktree} --base ${from}${markers ? ` --issue ${issue}` : ''}`

// What counts as a repeated test, as CLAUDE.md's testing rules hold it (#526): the tests stage's
// builder looks for one before adding a test, and its issue reviewer flags one it adds.
const REPEAT_RULE = 'A test repeats another where an existing test already makes its assertion, at the same layer, for the same case: the same outcome checked, through the same entry point (a service, a handler, a command, a run through the change queue), from the same state and input. A test that runs the same lines but checks another outcome, or checks the same outcome for another case or at another layer, is not a repeat.'

const TESTS_JOB = `This is the tests stage. Make every change to tests/ that this work needs, and no production code at all:
- add the tests the plan says fail before the change;
- change each existing test the change alters, whether its expectation or a call the plan changes;
- delete each test the plan makes obsolete;
- change the fixtures, helpers and data under tests/ that these need.
Add no test that repeats another. ${REPEAT_RULE} Before adding a test, search tests/ for one that already pins the outcome it would pin. Where one does, extend it where it can take the new outcome, with a further case of a parametrised test or a further assertion, list the change as the command below reports it (a case added to a module-level list of cases changes support, not the test), and mark it as any changed test that fails before the change is marked. Add a test only where none pins its outcome, and never two that repeat each other. Where the plan names a test to add that would repeat an existing one, extend the existing one instead, and say in its entry which planned test it takes the place of.
The linter's lists of breaches, in tools/lint/, are no tests: the build deletes their lines, and you leave them. After this stage the build may change no test, so anything the plan's change needs of tests/ is made here. Where the build has already begun and stopped to ask for a test change, the branch carries its commits: add yours on top, and still no production code.

Mark each new test, and each changed test that fails before the change, with @pytest.mark.xfail(strict=True, reason="#${issue}: <what is not yet true>"), the mark, or its reason alone, written out or held in a module-level constant that the same file binds, once, to it: the suite then stays green on every commit, and the test fails loudly the moment it passes unexpectedly. A failing case added to a parametrised test is marked on the case alone, as pytest.param(<values>, marks=pytest.mark.xfail(strict=True, reason="#${issue}: ...")), so that its passing cases do not XPASS; and a test in a class is marked on its own method, never through the class. A test that uses code the plan has not written yet imports it inside the test, so that its file still collects. A test that passes as committed, because it pins behaviour already built or because the build has already made it pass, is left unmarked. Run the tests both ways, as below: with --runxfail each marked test must fail, for the reason the plan gives; without it each marked test must be reported xfailed and each unmarked one must pass, and nothing else in their files may fail, save, where the build has already begun, what failed there before your commits: that is the build's to put right, and you leave it. Commit them before any production code the plan adds: as the first commit of this work, unless the plan places them otherwise or the build has already begun.

The workflow keeps the list of every test this work adds, changes, deletes or moves since ${base}, earlier rounds and runs included, and of every fixture, helper, module-level value or file under tests/ that it adds, changes, deletes or moves (support). Where the list already stands, it is given to you below in short, under its labels. Return only what you change in it: in tests[] and support[], each entry you add, and each listed entry whose change or description no longer holds, in full; and in dropped[], the node id of each listed test, and the file::name of each listed support entry, that the branch no longer changes. An entry you do not return stands as it is. With your changes the list must match what ${CHANGED_TESTS(base)} prints, entry for entry, with its node ids, its names and its change for each, the architecture ratchet lists alone excepted: run it before you finish. An import or a patched path that a move rewrites is never a change; one that binds or patches something else is. The owner approves the tests from the list before any code is written, so write each entry in plain terms, as a league manager would follow it:
- change: added, modified, deleted or moved.
- scenario: the concrete situation the test sets up and the action it takes: which drivers, seasons, rounds or records, in what state, and which command or call.
- expects: what it asserts.
- before: for a modified test, what it set up and expected until now; where only its wording or docstring changes, say so.
- why: for a deleted test, why it goes, and what pins its rule now if anything does; for a moved one, why it moves.
- criterion: the acceptance criterion it pins, where there is one.
- alreadyPasses: true for a test left unmarked in every case because it passes already.
Re-describe a listed entry only where its test has changed in meaning or the owner has asked for it, since the owner compares the list with the one they last saw. A label the owner's decisions use names the entry that carries it there, and each such entry is given to you in full.
Each entry in support[] gives the file and the name as the command prints them, the change, what it now does, and in affects the node ids of the tests that use it.`

const BUILD_JOB = `This is the build. Carry out the approved plan, commit point by commit point, in its order. The tests that pin the change are already on the branch, marked xfail(strict=True) with a reason naming #${issue}, the mark or its reason written out or held in a module-level constant (${MARKER_GREP} finds each): remove each marker in the commit that makes its test pass, never before, and a constant holding a marker or its reason with the last use of it, and list in tests[] every marker you removed, with change markerRemoved. By the end, none may be left.${testsHead ? ` The owner approved the tests at ${testsHead}, and from there you change nothing under tests/ but four things: those markers, removed; the imports and patched paths that a move of the plan's rewrites, the names they bind or patch unchanged; a stub, fake, fixture or exact-call assertion that the plan's own change to production code breaks, such as a call whose signature the plan changes, adjusted to the new shape and no further, so that it asserts no less about behaviour than it did; and a new test function that pins a fix you made for an open material finding. List each such adjustment in adjusted[], by the node id or the file::name that ${CHANGED_TESTS(testsHead)} gives it, with why the plan's change breaks it; and each such new test in pinned[], by its node id, with the id of the finding whose fix it pins, its scenario and what it expects, in the commit that makes the fix or the one after it. A pinning test is a new test function and nothing more: it uses the fixtures and helpers already there, changing none, and it never changes, deletes or moves a test. The code reviewer judges each adjustment and each pinning test, and the owner sees each at acceptance. Any other change to tests/ the build needs, whether a new test the plan's own change calls for, a changed or deleted one, or a fixture, helper, value or file, is not yours to make: propose it in testChanges[], saying what it would test and why the build needs it, and carry on with whatever it does not block. The owner decides it, and the tests stage makes it. A finding whose fix is such a test change is answered the same way, and stays open until then. The round's tester runs ${CHANGED_TESTS(testsHead)}, and any change it reports but those is sent back to you to revert.` : ''}`

// ---- the round loop's schemas ---------------------------------------------------------------

const BUILDER_SCHEMA = {
  type: 'object',
  required: ['onBranch', 'commits', 'planComplete', 'remaining', 'tests', 'support', 'testChanges', 'fixed', 'disputed', 'questions', 'blocked', 'clean', 'separateDefects', 'notes'],
  properties: {
    onBranch: { type: 'boolean', description: 'the checkout was on the expected branch' },
    commits: {
      type: 'array',
      items: { type: 'object', required: ['sha', 'subject'], properties: { sha: { type: 'string' }, subject: { type: 'string' } } },
      description: 'the commits you made, oldest first',
    },
    planComplete: { type: 'boolean', description: 'everything this stage owes is done' },
    remaining: { type: 'array', items: { type: 'string' }, description: 'what this stage still owes' },
    tests: {
      type: 'array',
      items: {
        type: 'object',
        required: ['nodeid', 'change'],
        properties: {
          nodeid: { type: 'string' },
          change: { type: 'string', enum: ['added', 'modified', 'deleted', 'moved', 'markerRemoved'], description: 'markerRemoved in the build alone' },
          scenario: { type: 'string', description: 'the tests stage: the concrete situation the test sets up and the action it takes' },
          expects: { type: 'string', description: 'the tests stage: what it asserts' },
          before: { type: 'string', description: 'a modified test: what it set up and expected until now' },
          why: { type: 'string', description: 'a deleted test: why it goes; a moved one: why it moves' },
          criterion: { type: 'string' },
          alreadyPasses: { type: 'boolean', description: 'the tests stage: a test left unmarked because it passes already' },
        },
      },
      description: 'the tests stage: each test entry you add, or whose change or description you change, in full; the build: every xfail marker removed this round',
    },
    support: {
      type: 'array',
      items: {
        type: 'object',
        required: ['file', 'name', 'change'],
        properties: {
          file: { type: 'string' },
          name: { type: 'string', description: 'as tools/changed_tests.py names it' },
          change: { type: 'string', enum: ['added', 'modified', 'deleted', 'moved'] },
          what: { type: 'string', description: 'what it now does, in plain terms' },
          affects: { type: 'array', items: { type: 'string' }, description: 'the node ids of the tests that use it' },
        },
      },
      description: 'the tests stage: each support entry you add, or whose change or description you change, in full; the build: empty',
    },
    dropped: { type: 'array', items: { type: 'string' }, description: 'the tests stage: the node id of each listed test, and the file::name of each listed support entry, that the branch no longer changes; the build: empty' },
    testChanges: {
      type: 'array',
      items: {
        type: 'object',
        required: ['nodeid', 'change', 'scenario', 'expects', 'needed'],
        properties: {
          nodeid: { type: 'string', description: 'the test, or file::name for a fixture, helper, value or file' },
          change: { type: 'string', enum: ['added', 'modified', 'deleted', 'moved'] },
          scenario: { type: 'string', description: 'the concrete situation it would set up and the action it would take' },
          expects: { type: 'string', description: 'what it would assert' },
          before: { type: 'string', description: 'a modified test: what it sets up and expects now' },
          why: { type: 'string', description: 'a deleted test: why it would go' },
          needed: { type: 'string', description: 'why the build needs it' },
        },
      },
      description: 'the build: every test change it needs and has not made, for the owner; the tests stage: empty',
    },
    adjusted: {
      type: 'array',
      items: { type: 'object', required: ['target', 'why'], properties: { target: { type: 'string', description: 'the node id, or file::name, as tools/changed_tests.py gives it' }, why: { type: 'string', description: 'what in the plan\'s change breaks it, and what the adjustment changes' } } },
      description: 'the build: each stub, fake, fixture or exact-call assertion the plan\'s change broke, adjusted to the new shape after the owner approved the tests; the tests stage: empty',
    },
    pinned: {
      type: 'array',
      items: {
        type: 'object',
        required: ['nodeid', 'finding', 'scenario', 'expects'],
        properties: {
          nodeid: { type: 'string', description: 'the new test, as tools/changed_tests.py gives it' },
          finding: { type: 'string', description: 'the id of the material finding whose fix it pins' },
          scenario: { type: 'string', description: 'the concrete situation it sets up and the action it takes' },
          expects: { type: 'string', description: 'what it asserts' },
        },
      },
      description: 'the build: each new test function added after the owner approved the tests, pinning a fix for a material finding; the tests stage: empty',
    },
    fixed: {
      type: 'array',
      items: { type: 'object', required: ['id', 'commit'], properties: { id: { type: 'string' }, commit: { type: 'string' } } },
    },
    disputed: {
      type: 'array',
      items: { type: 'object', required: ['id', 'reason', 'evidence'], properties: { id: { type: 'string' }, reason: { type: 'string' }, evidence: EVIDENCE } },
    },
    questions: QUESTIONS,
    blocked: { type: 'boolean' },
    clean: { type: 'boolean', description: 'git status --porcelain --untracked-files=all printed nothing at the end' },
    separateDefects: {
      type: 'array',
      items: { type: 'object', required: ['title', 'evidence', 'whatALeagueSees'], properties: { title: { type: 'string' }, evidence: EVIDENCE, whatALeagueSees: { type: 'string' } } },
      description: 'a defect, or a change the work does not need, drafted for the tracker rather than made or asked',
    },
    notes: { type: 'array', items: { type: 'string' } },
  },
}

const PRIOR = {
  type: 'object',
  required: ['id', 'status', 'grounds'],
  properties: {
    id: { type: 'string' },
    status: { type: 'string', enum: ['fixed', 'not-fixed', 'dispute-accepted', 'dispute-upheld'] },
    grounds: { type: 'string' },
  },
}

// One shape for every checker of a round; a field outside a checker's ground stays empty.
const REVIEW_SCHEMA = {
  type: 'object',
  required: ['findings', 'prior', 'answers', 'escalations', 'raised', 'designDocsChanged', 'summary', 'separateDefects', 'notes'],
  properties: {
    findings: { type: 'array', items: FINDING },
    prior: { type: 'array', items: PRIOR, description: 'a verdict on every earlier finding of yours the prompt lists for judging' },
    answers: { type: 'array', items: ANSWER, description: 'questions of your own ground that a written rule settles' },
    escalations: { ...QUESTIONS, description: 'questions of your own ground for the owner' },
    raised: { ...QUESTIONS, description: 'questions outside your ground, passed on untouched' },
    designDocsChanged: { type: 'array', items: { type: 'string' }, description: 'the files under docs/design/ the branch changes since its base' },
    designDocsChangedSince: { type: 'array', items: { type: 'string' }, description: 'the issue reviewer in the build: the files under docs/design/ that the commits you reviewed this round change' },
    summary: { type: 'string', description: 'the summary your prompt asks for, if it asks for one; otherwise empty' },
    separateDefects: {
      type: 'array',
      items: { type: 'object', required: ['title', 'evidence', 'whatALeagueSees'], properties: { title: { type: 'string' }, evidence: EVIDENCE, whatALeagueSees: { type: 'string' } } },
      description: 'a defect, or a change the work does not need, drafted for the tracker rather than made or asked',
    },
    notes: { type: 'array', items: { type: 'string' } },
  },
}

// What tools/changed_tests.py prints, copied by the tester that runs it.
const CHANGES = {
  type: 'object',
  required: ['head', 'tests', 'support', 'markersRemoved'],
  properties: {
    head: { type: 'string', description: 'the head commit it printed; empty where it did not run or failed' },
    tests: {
      type: 'array',
      items: { type: 'object', required: ['nodeid', 'change'], properties: { nodeid: { type: 'string' }, change: { type: 'string' }, from: { type: 'string' } } },
    },
    support: {
      type: 'array',
      items: { type: 'object', required: ['file', 'name', 'change'], properties: { file: { type: 'string' }, name: { type: 'string' }, change: { type: 'string' }, from: { type: 'string' } } },
    },
    markersRemoved: { type: 'array', items: { type: 'string' } },
  },
  description: 'the tests, support and markersRemoved tools/changed_tests.py printed, copied exactly; empty lists where it failed',
}

const TESTS_CHECK_SCHEMA = {
  type: 'object',
  required: ['collectionOk', 'collectionDetail', 'tests', 'passing', 'failures', 'uncommitted', 'lockTimedOut', 'environmentProblem', 'changes', 'changesError'],
  properties: {
    changes: CHANGES,
    changesError: { type: 'string', description: 'empty unless tools/changed_tests.py exited non-zero: what it printed on stderr' },
    lockTimedOut: { type: 'boolean', description: 'any pytest run exited 75: flock gave up waiting for the lock' },
    collectionOk: { type: 'boolean' },
    collectionDetail: { type: 'string' },
    tests: {
      type: 'array',
      items: {
        type: 'object',
        required: ['nodeid', 'outcomes', 'failsWithRunxfail', 'realFailure'],
        properties: {
          nodeid: { type: 'string', description: 'the test, without a case' },
          outcomes: { type: 'array', items: { type: 'string', enum: ['xfailed', 'passed', 'failed', 'xpassed', 'error', 'not run'] }, description: 'every different outcome its cases have as committed, each once: xfailed and passed where some are marked and the rest pass' },
          failsWithRunxfail: { type: 'boolean', description: 'every case reported xfailed as committed fails under --runxfail; false where one passes, or where none is xfailed' },
          realFailure: { type: 'string', description: 'the one line of the assertion or exception pytest reports for its xfailed case under --runxfail, at most 200 characters; empty where none is xfailed' },
        },
      },
    },
    passing: { type: 'array', items: { type: 'string' }, description: 'the node id of each test every case of which passed as committed, without a case; every other test goes in tests[]' },
    failures: {
      type: 'array',
      items: {
        type: 'object',
        required: ['nodeid', 'reason', 'failedBefore'],
        properties: {
          nodeid: { type: 'string', description: 'the case, by its full node id; for a file that does not collect, its path alone' },
          reason: { type: 'string', description: 'the one line that says why, at most 200 characters' },
          failedBefore: { type: 'boolean', description: 'true only where the step on what failed before the stage\'s commits is given, and the same case failed in it' },
        },
      },
      description: 'every case that failed, errored or XPASSed as committed, a listed test\'s included, and every file that does not collect; one entry each',
    },
    uncommitted: { type: 'array', items: { type: 'string' }, description: 'every line git status --porcelain --untracked-files=all prints: work left uncommitted, new files included' },
    environmentProblem: { type: 'string', description: 'empty unless the host, not the code, is at fault' },
  },
}

// Where the reviewers have seen the list before, the tester also lists what has changed under tests/
// since, which decides the entries each is given in full again.
// Once the build has begun, the tester also lists the tests whose markers the build has removed since
// the owner approved the tests: each passes as committed because the build has made it pass. A tests
// stage run again after the build flagged each of them as pinning nothing, and was capped for it
// (#482 slices 2 and 3).
const withUnmarked = schema => ({
  ...schema,
  required: [...schema.required, 'unmarkedByBuild', 'unmarkedError', 'stageChanges', 'stageChangesError'],
  properties: { ...schema.properties, stageChanges: { ...CHANGES, description: 'what tools/changed_tests.py printed in the step on what failed before the stage\'s commits, copied exactly; empty lists where that step was not due or it failed' }, stageChangesError: { type: 'string', description: 'empty unless that run of it exited non-zero: what it printed on stderr' }, unmarkedError: { type: 'string', description: 'empty unless that step\'s run of tools/changed_tests.py exited non-zero: what it printed on stderr' }, unmarkedByBuild: { type: 'array', items: { type: 'string' }, description: 'the markersRemoved the step naming it printed, copied exactly; empty where it failed' } },
})
const TESTS_CHECK_SINCE_SCHEMA = {
  ...TESTS_CHECK_SCHEMA,
  required: [...TESTS_CHECK_SCHEMA.required, 'changedSince', 'changedSinceError'],
  properties: {
    ...TESTS_CHECK_SCHEMA.properties,
    changedSince: { ...CHANGES, description: 'what tools/changed_tests.py printed from the commit named in step 7, copied exactly; empty lists where it failed' },
    changedSinceError: { type: 'string', description: 'empty unless step 7\'s run of tools/changed_tests.py exited non-zero: what it printed on stderr' },
  },
}

const SUITE_SCHEMA = {
  type: 'object',
  required: ['exitCode', 'summary', 'failures', 'mypyClean', 'mypyErrors', 'lintClean', 'lintErrors', 'xfailMarkersLeft', 'uncommitted', 'tmpFree', 'environmentProblem', 'log', 'changes', 'changesError'],
  properties: {
    changes: CHANGES,
    changesError: { type: 'string', description: 'empty unless tools/changed_tests.py exited non-zero: what it printed on stderr' },
    exitCode: { type: 'integer', description: 'the suite\'s exit code, read from its .exit file' },
    summary: { type: 'string', description: 'pytest\'s closing line' },
    failures: {
      type: 'array',
      items: { type: 'object', required: ['test', 'reason'], properties: { test: { type: 'string' }, reason: { type: 'string' } } },
    },
    mypyClean: { type: 'boolean' },
    mypyErrors: { type: 'array', items: { type: 'string' } },
    lintClean: { type: 'boolean', description: 'whether tools/lint exited 0' },
    lintErrors: { type: 'array', items: { type: 'string' }, description: 'each breach the linter prints, with the check it stands under' },
    xfailMarkersLeft: { type: 'integer', description: 'the lines git grep finds for the string naming the issue as a reason' },
    uncommitted: { type: 'array', items: { type: 'string' }, description: 'every line git status --porcelain --untracked-files=all prints: work left uncommitted, new files included' },
    tmpFree: { type: 'string' },
    environmentProblem: { type: 'string', description: 'empty unless the host, not the code, is at fault' },
    log: { type: 'string', description: 'the suite\'s log file' },
  },
}

// ---- the round loop's prompts ---------------------------------------------------------------

// Open: the builder still owes it. Pending: it still stops the stage passing, which a fix the
// builder claims does until its checker confirms it.
const materialOpen = f => f.material && (f.status === 'open' || f.status === 'disputed')
const materialPending = f => materialOpen(f) || (f.material && f.status === 'fixed')

const priorSection = lane => {
  const mine = [...ledger.values()].filter(f => f.lane === lane)
  const toJudge = mine.filter(f => f.material && ['open', 'fixed', 'disputed'].includes(f.status)).map(f => ({
    id: f.id,
    title: f.title,
    why: f.why,
    builder: f.status === 'fixed' ? `says it is fixed in ${f.fixedIn}` : f.status === 'disputed' ? `disputes it: ${f.dispute}` : 'has not addressed it',
  }))
  const known = mine.filter(f => !toJudge.some(j => j.id === f.id)).map(f => `${f.id}: ${f.title}`)
  return section('Your earlier findings: in prior[], say of each whether it is fixed, and judge each dispute', toJudge)
    + section('Recorded already, and not to be raised again', known)
}

// What a checker that has reviewed before reads this time. Earlier work the new commits make wrong
// stays in scope: each checker's duty covers the branch at its tip, not only its newest commits.
// So does earlier work the owner's decisions make wrong. A run carried on from an earlier one may
// be given decisions and answers its checkers never saw, and work built before them on the
// builder's own guess can conflict with them however untouched it is since: in the first round of
// such a run, each checker holds the whole branch to the decisions once.
const sinceReviewed = (k, lane) => {
  const at = reviewedAt[lane]
  if (at === undefined || at > commits.length) return ''
  const decided = previous && k === offset + 1
    ? ' This run carries on from an earlier one, and the owner\'s decisions and answers below may have grown since you last reviewed: earlier work they make wrong is in scope too, wherever on the branch it sits.'
    : ''
  if (at === commits.length) return ` Nothing has been committed since you last reviewed the branch: judge only your earlier findings and the questions given below.${decided}`
  if (!at) return ''
  const sha = commits[at - 1].sha
  return ` You reviewed the branch up to ${sha} already, in an earlier round. Read git -C ${worktree} log ${sha}..HEAD and git -C ${worktree} diff ${sha}..HEAD, and judge your earlier findings. Read the rest of the branch only to confirm something, and do not review it again; but a document, test or piece of code written earlier and made wrong by the new commits is still in scope. Where git does not know ${sha}, review the whole branch.${decided}`
}

// `whole` asks for a review of the whole branch, however far the lane has reviewed it: the product
// owner asked again for a summary it left out is a fresh agent that has read nothing of the branch,
// and must read all of it to sum it up and to find what its findings still stop.
// Layout and wording are never material on their own (#892): a rewrapped paragraph's short line, a
// line over width or a missing word held whole rounds of the loop open, at the cost of a round each.
const LAYOUT_MINOR = 'The layout or wording of a document, a docstring or a test entry (wrapping, line width, a missing word, phrasing) is minor, unless the text states something false, misleads a league, or misstates what a test does.'

const shared = (k, lane, whole = false) => `${ISSUE}, round ${k} of ${STAGE_NAME}. ${BRANCH_READ}${whole ? '' : sinceReviewed(k, lane)} ${NO_PYTEST} Give each new finding an id of the form ${lane}-${k}-<n>. The issue and the approved plan fix the scope: the same fault in a place the plan leaves alone, a neighbouring gap, or a rule or defect the branch neither touches nor causes is neither a finding nor a question; draft it in separateDefects[] for the tracker, unless the plan names it already. A place the plan covers is in scope, and the fault left there is a finding. What the branch touches or causes, a caller it breaks included, is in scope. ${LAYOUT_MINOR}${DESIGN_PASS}`

// The list as the tests stage's builder is given it: in short, since it returns only what it
// changes, and re-sending every entry in full to every piece cost more than all its other reading
// (#482 slice 3); but in full where the owner's decisions name an entry by its label, which the
// builder may be asked to reword.
const LABEL = /\b(?:MV|[AMDSX])\d+\b/g
const listForBuilder = () => {
  if (!written.length && !supportWritten.length) return ''
  const named = new Set(asText(ARGS.decisions).match(LABEL) || [])
  const short = {
    tests: written.map(t => ({ label: t.label, nodeid: t.nodeid, change: t.change, ...(filled(t.criterion) ? { criterion: t.criterion } : {}), ...(t.alreadyPasses ? { alreadyPasses: true } : {}) })),
    support: supportWritten.map(x => ({ label: x.label, file: x.file, name: x.name, change: x.change })),
  }
  const full = [...written, ...supportWritten].filter(x => named.has(x.label))
  return `${section('The list as it stands, in short, under its labels', short)}${section('The entries the owner\'s decisions name, in full', full)}`
}
// A builder's changes to the list, taken into it: an entry it returns replaces the one listed under
// the same key, or is added; one it drops goes. The merged list is still held to what
// tools/changed_tests.py prints, entry for entry, so an entry the builder left out is found.
const mergeList = (tests, support, got) => {
  const dropped = new Set((got.dropped || []).map(bareId))
  const merge = (listed, returned, keyOf) => {
    const back = new Map(returned.map(x => [keyOf(x), x]))
    const kept = listed.filter(x => !dropped.has(keyOf(x))).map(x => back.has(keyOf(x)) ? { ...back.get(keyOf(x)), ...(x.madePassByBuild ? { madePassByBuild: true } : {}) } : x)
    return [...kept, ...returned.filter(x => !listed.some(l => keyOf(l) === keyOf(x)))]
  }
  return { tests: merge(tests, got.tests || [], t => bareId(t.nodeid)), support: merge(support, got.support || [], supportKey) }
}

// `earlier` holds the results of the round's pieces before this one: a later piece carries on from
// them, and leaves alone the findings they have already fixed or disputed.
const builderPrompt = (k, earlier = []) => {
  const first = k === offset + 1
  const answeredBefore = new Set(earlier.flatMap(p => [...p.fixed, ...p.disputed].map(x => x.id)))
  const open = [...ledger.values()].filter(f => materialOpen(f) && !answeredBefore.has(f.id)).map(f => ({
    id: f.id,
    from: LANE_NAMES[f.lane],
    title: f.title,
    why: f.why,
    fix: f.fix,
    evidence: f.evidence,
    note: [
      f.ownerRuled ? 'the owner has ruled on your dispute: follow the decisions below' : '',
      f.ownerWants ? 'found minor, but the owner wants it made' : '',
      f.status === 'disputed' ? 'your dispute was not judged: fix it or dispute it again' : '',
      f.notFixedBecause ? `the ${LANE_NAMES[f.lane]} judged it not fixed: ${f.notFixedBecause}` : '',
    ].filter(Boolean).join('; '),
  }))
  // A branch may carry this issue's work before the stage's first round: from an earlier run
  // of the stage, or, after the owner refused the result at acceptance, from a whole earlier pass.
  const last = earlier[earlier.length - 1]
  const start = last
    ? `You carry on from an earlier builder of this round, which handed off before finishing: read git -C ${worktree} log ${base}..HEAD first, and build on what is there. Its commits, and those of any builder before it this round: ${earlier.flatMap(p => p.commits).map(c => `${c.sha} ${c.subject}`).join('; ')}. What it said remains: ${(last.remaining || []).join('; ') || 'nothing named'}.${last.questions && last.questions.length ? ' The checkers settled the questions it asked: each answer is among the calls taken below, and binds you.' : ''}${earlier.some(p => (p.testChanges || []).length) ? ` The test changes proposed already this round, which go to the owner at its end: ${earlier.flatMap(p => p.testChanges || []).map(t => t.nodeid).join(', ')}. Do not propose them again.` : ''}${answeredBefore.size ? ` The findings it has already fixed or disputed, which are left to the checkers: ${[...answeredBefore].join(', ')}.` : ''} Carry on from there. Report the commits you make, and the findings you fix or dispute, yourself alone: the earlier builders' are reported already${stage === 'tests' ? '; but your tests[] and support[] still cover the whole branch since its base, as below' : ''}.`
    : first && !previous
    ? `Start the stage from the plan. Read git -C ${worktree} log ${base}..HEAD first: where the branch already carries work for this issue, the plan is an amendment to it, and you build on what is there.`
    : `Earlier rounds have already worked on this branch: read git -C ${worktree} log ${base}..HEAD first. Fix each open material finding below in a commit of its own, or dispute it with evidence where you judge it wrong; fix the failures below; and finish whatever this stage still owes. Report every finding id you fixed or disputed.`
  const answered = !(first && previous) ? ''
    : previous.status === 'question' ? ` The last run stopped on questions for the owner. Their answers are in the decisions below, and bind you.${previous.testChanges && previous.testChanges.length ? ` The test changes you proposed went to the owner: each made is on the branch now, committed by the tests stage${testsHead ? ` by ${testsHead}` : ''}, and each refused is in the decisions below, to build without.` : ''}`
      : previous.status === 'passed' ? ' The owner reviewed the last run\'s result at its gate and asked for changes: those in the decisions below, and any finding below that the owner wants made. Make them: they bind you, and this stage owes them until they are done.'
        : ownerRerun ? ` The last run stopped ${previous.status}, and the owner has decided something since: this run is for what their decisions below call for, which binds you. Make it first.`
          : ''
  return `You are the builder for ${ISSUE}: ${STAGE_NAME}, round ${k}${earlier.length ? `, piece ${earlier.length + 1}` : ''}.

${WHERE}

${stage === 'tests' ? TESTS_JOB : BUILD_JOB}${DESIGN_PASS}

${start}${answered}${stage === 'tests' ? listForBuilder() : ''}

${BUILDER_RULES}${section('The approved plan', plan)}${handBuiltFor('builder')}${planned('The checks the plan passed', ARGS.checks)}${planned('What a league should see once it lands', ARGS.criteria)}${planned('The owner\'s decisions and answers, which bind you', ARGS.decisions)}${section('Rules cited to you by the product owner and the issue reviewer', citations)}${section(`${PROVISIONAL}: they bind you until the owner overrules them`, provisional)}${section('Open material findings', open)}${section('Failing tests, type errors and other problems from the last round', lastFailures)}`
}

const TESTS_WRITTEN = 'The tests the builder changed, each under its label, with the scenario and expectation it gives the owner. Name a test by its node id in a finding: a label can change before the gate. One marked alreadyPasses passes already: it is unmarked and must pass. One marked madePassByBuild is made to pass by the build, which has begun. One marked partlyMarked has cases that pass and others still marked. A deleted one is gone, and says why. Every other test, and every case still marked of a partlyMarked one, is marked xfail(strict=True) and must fail for the reason the plan gives'
const SUPPORT_WRITTEN = 'The fixtures, helpers, values and files under tests/ the builder changed, each under its label'
// The tests stage's lists as a reviewer is given them: in full where it has not seen them, and
// otherwise each entry new or changed since it last did in full, and the rest in short. An entry is
// compared as the Gate 2 report compares it, on what it says, and is changed too where the commits
// since change its code: a builder keeps an entry word for word where the test's meaning is
// unchanged, so its code can change under an unchanged entry, and the issue reviewer holds the code
// to the scenario, which the short form leaves out. `listTouched` holds the node ids and support
// keys whose code has changed since, as the round's tester found them; where that is not known,
// every entry is given in full. The tool reports a changed fixture, helper, value or file as support,
// and a test as changed only where its own code is: so where any support has changed since, every
// test entry is given in full, as any of them may use it and its scenario be held to what its setup
// now does.
let listTouched = null
const changedSince = (entry, seen, keyOf) => seen[fnv(keyOf(entry))] !== seenEntry(entry)
const listFor = (lane, tests, support, whole = false) => {
  if (!tests) return ''
  const seen = listSeen[lane]
  if (!seen || whole || !listTouched) return `${section(TESTS_WRITTEN, tests)}${section(SUPPORT_WRITTEN, support)}`
  const testKey = t => bareId(t.nodeid)
  const touched = listTouched
  const newTests = tests.filter(t => touched.support.size || changedSince(t, seen.t, testKey) || touched.tests.has(testKey(t)))
  const newSupport = support.filter(x => changedSince(x, seen.s, supportKey) || touched.support.has(supportKey(x)))
  const short = [
    ...tests.filter(t => !newTests.includes(t)).map(t => ({ label: t.label, nodeid: t.nodeid, change: t.change, ...(filled(t.criterion) ? { criterion: t.criterion } : {}) })),
    ...support.filter(x => !newSupport.includes(x)).map(x => ({ label: x.label, file: x.file, name: x.name, change: x.change })),
  ]
  return `${section(`${TESTS_WRITTEN}. You have reviewed the list before: these are the tests new or changed since, in their entries or in their code`, newTests)}${section(`${SUPPORT_WRITTEN}, new or changed since you last reviewed the list, in their entries or in their code`, newSupport)}${section('Unchanged since you last reviewed the list, both in their entries and in their code, and given in short: a test by its label, node id, change and criterion alone, and support by its label, file, name and change', short)}`
}

const COPY_QUESTION = 'giving each answer or escalation the ref of every question it settles, copying the question word for word into answers[].question, and framing an escalation for the owner as your instructions say'

const issuePrompt = (k, questions, testReport, tests, support) => `Job 3 — review a round of the branch. ${shared(k, 'issue')} The modules: ${modules.join(', ')}; their design files: ${DESIGN_LIST}. Settle each engineering question below by citing a written rule in answers[], or escalate it in escalations[], ${COPY_QUESTION}; where a rule you cite means the work must change, also add a material finding saying what. Pass every business question you meet to raised[], untouched.${stage === 'tests' ? ` Hold every test the branch adds or extends to the rule on repeats, searching tests/ for each: ${REPEAT_RULE} An added test, or a case or assertion added to an extended one, that repeats an existing test or another added one is a material finding, whose fix is to drop it or merge it into the test it repeats. A test the plan names that the builder extended an existing one in place of, by this rule, is not a departure from the plan.` : ''} List in designDocsChanged every file under docs/design/ the branch changes since its base${stage === 'build' ? ', and in designDocsChangedSince those the commits you review this round change' : ''}. Leave summary empty.${section('The approved plan', plan)}${handBuiltFor('reviewer')}${planned('The checks the plan passed', ARGS.checks)}${planned('The owner\'s decisions and answers', ARGS.decisions)}${section(`${PROVISIONAL}: do not ask them again`, provisional)}${priorSection('issue')}${section('Engineering questions from the builder', questions)}${listFor('issue', tests, support)}${section('The tester\'s report', testReport)}`

// The summary covers the whole work, however little of it a later round reviews. It is asked for in
// every round the product owner finds nothing in, whatever the other checkers find: a round that
// passed without it sent a second product owner to read the whole branch again for it (#483).
const UP_FRONT = 'Write it in every round in which you open no material finding and escalate nothing, whatever you expect the other checkers to find: the stage cannot pass without it, and asking for it again sends a second product owner to read the whole branch.'
const summaryAsk = () => {
  const whole = `The summary covers the whole work since ${base}, not only what is new since you last reviewed. ${UP_FRONT}`
  if (stage === 'tests') return `If you find nothing material and escalate nothing, write summary: for the owner to review before any code is written, in plain terms, each acceptance criterion and each spec rule the work touches, numbered, with the labels of the tests that pin it (A1, M1 and so on). The report lists every test with its scenario beside your summary, so do not repeat them. ${whole} Otherwise leave summary empty.`
  if (kind === 'design-pass') return `If you find nothing material and escalate nothing, write summary: a short confirmation that nothing a league sees has changed, and what you checked to be sure. ${whole} Otherwise leave summary empty.`
  return `If you find nothing material and escalate nothing, write summary: the acceptance summary your instructions describe. ${whole} Otherwise leave summary empty.`
}

const productPrompt = (k, questions, testReport, tests, support, whole = false) => `Job 2 — a round of the branch. ${shared(k, 'product', whole)} The specs: ${SPEC_LIST}, and the core specification wherever the work touches core's rules. Answer each business question below by citing a written rule in answers[], or escalate it in escalations[], ${COPY_QUESTION}; where a rule you cite means the work must change, also add a material finding saying what. Pass every engineering question you meet to raised[], untouched. Leave designDocsChanged empty. ${summaryAsk()}${section('The approved plan', plan)}${handBuiltFor('reviewer')}${planned('What a league should see once it lands', ARGS.criteria)}${planned('The owner\'s decisions and answers', ARGS.decisions)}${section('Rules cited so far in this work', citations)}${section(`${PROVISIONAL}: do not ask them again`, provisional)}${priorSection('product')}${section('Business questions from the builder', questions)}${listFor('product', tests, support, whole)}${section('The tester\'s report', testReport)}`

// How many of the stage's commits there were when it was first run on the build that follows
// testsHead: the next is the first it made on top of that build, whose own commits are not in the
// list. It is carried in the result, with the testsHead it was counted for, since a run carried on
// from a capped one cannot always tell: after a rebase testsHead is in no list, and counting from the
// run's own first commit would leave to the build what the stage's earlier run broke. Where it cannot
// be told, it is null, and no failure is left to the build.
const sameCommit = (a, b) => !!a && !!b && (a.startsWith(b) || b.startsWith(a))
const stageBegan = (() => {
  if (stage !== 'tests' || !testsHead) return null
  const was = previous && previous.stageBegan
  if (was && sameCommit(was.testsHead, testsHead)) return was
  const at = commits.findIndex(c => sameCommit(c.sha, testsHead))
  const count = at >= 0 ? at + 1 : !previous || sameCommit(testsHead, base) ? 0 : previous.status === 'passed' ? previous.commits.length : null
  if (count === null) log('Where this stage began on the build cannot be told, so every failure counts against it.')
  return count === null ? null : { testsHead, commits: count }
})()
// The branch as it stood before those commits; where the stage has made none since, the branch as it
// stands, whose every failure is the build's.
const stageStart = () => {
  const first = commits[stageBegan.commits]
  return first ? `${first.sha}^` : 'HEAD'
}

const testsTesterPrompt = (k, tests, since = '') => `You check the tests changed in round ${k} of the tests stage for issue #${issue}, in ${worktree}. You change nothing: no edits, no commits, no installs, and nothing on GitHub${stageBegan ? '. The one thing you may make is the throwaway checkout the last step names, which you remove again' : ''}.

1. What is committed: list every line git -C ${worktree} status --porcelain --untracked-files=all prints, in uncommitted. The tests must be committed to count.
2. Collection: pytest tests/ --collect-only -q must exit 0. Where it does not, put each file that does not collect in failures[], by its path alone.
3. As committed: pytest <the files holding the tests below> -q -rpfExX, and note the outcome of every case of each test below. A parametrised test has many cases, and they may differ: some can pass while others are still marked and reported xfailed. A case marked strict that passes is reported as FAILED with [XPASS(strict)]: its outcome is xpassed. Put every case that fails, errors or XPASSes, of a test below or of any other in those files, in failures[], one entry each, never summed up.
4. The real failures: pytest <each nodeid below with a case step 3 reports xfailed> -q --runxfail --tb=short. Every case step 3 reports xfailed must fail here. For each such test, set failsWithRunxfail false where one of those cases passes, and give in realFailure the one line that says why it fails: the assertion or exception pytest reports, at most 200 characters, never the traceback. Skip this step where step 3 reports none xfailed: pytest given no target runs the whole suite.
Report every test below, however many there are: list each test every case of which passed in step 3 in passing[], by its node id alone, and every other test in tests[], one entry each, with every different outcome its cases had. Report what you see: whether a test ought to pass or to fail is judged from your report, and not by you. Never leave a test out or sum some up for size: a test missing from both counts as not run.
5. If anything fails across the board, run df -h /tmp: where it is full or nearly, report environmentProblem. Set lockTimedOut where any run exited 75.
${tests.length ? '' : 'Every change this round is a deletion or to support alone, so there is no test to run: skip steps 3 and 4.\n'}6. What the branch changes under tests/: run ${CHANGED_TESTS(base)}, with a Bash timeout of 600000 ms, and copy the head, tests, support and markersRemoved it prints into changes, exactly, leaving nothing out. Where it exits non-zero, put what it printed on stderr in changesError, and leave the lists in changes empty.
${since ? `7. What has changed under tests/ since ${since}: run ${CHANGED_TESTS(since)}, with a Bash timeout of 600000 ms, and copy what it prints into changedSince, exactly, leaving nothing out. Where it exits non-zero, put what it printed on stderr in changedSinceError, and leave the lists in changedSince empty.
` : ''}
${testsHead ? `${since ? 8 : 7}. What the build has made pass: run ${CHANGED_TESTS(testsHead, true)}, with a Bash timeout of 600000 ms, and copy the markersRemoved it prints into unmarkedByBuild, exactly. Where it exits non-zero, put what it printed on stderr in unmarkedError, and leave unmarkedByBuild empty.
${stageBegan ? `${since ? 9 : 8}. What failed before this stage's own commits, only where failures[] holds anything: the build is unfinished, and what it has yet to put right is not this stage's to answer for. First list what this stage has changed: run ${CHANGED_TESTS(stageStart())}, with a Bash timeout of 600000 ms, and copy the head, tests, support and markersRemoved it prints into stageChanges, exactly. Where it exits non-zero, put what it printed on stderr in stageChangesError, and leave the lists in stageChanges empty. Then make a throwaway checkout of the branch as it stood before those changes:

    git -C ${worktree} worktree remove --force ${worktree}-before 2>/dev/null; git -C ${worktree} worktree add --detach ${worktree}-before ${stageStart()}

In it, run pytest <the files of every entry in failures[] that exist there> -q -rpfExX, as below but with cd ${worktree}-before in place of cd ${worktree}. A test stageChanges gives as moved stood there under its from: run that file, and look for its cases under that id. Set failedBefore true on each entry whose case, or whose file, failed there too, and false on every other: a case that passed there, was xfailed there or was not there at all. Then remove it, however the run ended: git -C ${worktree} worktree remove --force ${worktree}-before.
` : 'Set failedBefore false on every failure, and leave stageChanges and stageChangesError empty.\n'}` : ''}
Name any log file /tmp/work-issue-${issue}-tests-r${k}-<step>.log.

${RUN_PYTEST}${section('The tests the builder changed, to run in steps 3 and 4 (a deleted test is not among them)', tests)}`

const codePrompt = k => `Review round ${k} of the build. ${shared(k, 'code')} To confirm a behaviour, run python against this checkout's code, never the installed copy: cd ${worktree} && PYTHONPATH=src ${python} -c '...'. Put a question you cannot settle from the code in raised[], with its kind. Leave answers[], escalations[], designDocsChanged and summary empty.${section('The approved plan', plan)}${handBuiltFor('reviewer')}${planned('The owner\'s decisions and answers', ARGS.decisions)}${section(`${PROVISIONAL}: do not ask them again`, provisional)}${section('Tests the build adjusted after the owner approved them, because the plan\'s change broke them: judge each, and report a material finding where one goes beyond the new shape or asserts less about behaviour than it did', adjusted)}${section('Tests the build added after the owner approved them, each pinning its fix for a material finding: judge each, and report a material finding where one does not pin that fix, changes a fixture or helper, or repeats an existing test', pinned)}${priorSection('code')}`

const designPrompt = (k, files) => `Job 2 — verify a drafted design file, limited to what this branch changes. ${ISSUE}. ${BRANCH_READ} ${NO_PYTEST} The branch changes ${files.join(', ')}. For each, read git -C ${worktree} diff ${base}...HEAD -- <file>, and the file in full for context, and hold the changed and added text to your seven checks.${sinceReviewed(k, 'design')} Judge the change against what .claude/skills/architecture-review/SKILL.md (Phase 9) and .claude/skills/design-review/SKILL.md (Phases 8 and 10) hold a design file to, against .claude/skills/architecture-review/python-practices.md, and against the owner's decisions below. Those phases also tell the main session how to run a review; that part is not yours, and you run no agent. Report each failure as a finding with an id of the form design-${k}-<n>: material where a check fails on substance, not material where only the wording is at fault. ${LAYOUT_MINOR} Put any question in raised[]. Leave answers[], escalations[], designDocsChanged and summary empty.${planned('The owner\'s decisions and answers', ARGS.decisions)}${section(`${PROVISIONAL}: do not ask them again`, provisional)}${priorSection('design')}`

const buildTesterPrompt = k => {
  const logFile = `/tmp/work-issue-${issue}-build-r${k}.log`
  return `You run the checks for round ${k} of the build for issue #${issue}, in ${worktree}. You change nothing: no edits, no commits, no installs, and nothing on GitHub.

1. Run df -h /tmp, and note in tmpFree what is free.
2. Start the whole suite detached, as below, with tests/ as the targets and ${logFile} as LOG.
3. While it runs, run the type check: cd ${worktree} && ${BIN}/mypy, with a Bash timeout of 600000 ms. Note every error. Then run the linter the same way, cd ${worktree} && ${BIN}/python tools/lint, and note every breach it prints.
4. Count the expected-failure markers left: ${MARKER_GREP}, and report how many lines it finds. List every line git -C ${worktree} status --porcelain --untracked-files=all prints, in uncommitted.
5. Wait for the suite, as below, until its exit code appears.
6. Read the outcome: the exit code from ${logFile}.exit; pytest's closing line, from tail -n 5 ${logFile}; and every line grep -E '^(FAILED|ERROR)' ${logFile} finds, each with the reason pytest gives for it further up the log.
7. A failure spread across unrelated modules is a full /tmp until proved otherwise: run df -h /tmp again, and where it is full or nearly, say so in environmentProblem. Say so there too for an exit code of 75.
${testsHead ? `8. What the build has changed under tests/ since the owner approved the tests: run ${CHANGED_TESTS(testsHead)}, with a Bash timeout of 600000 ms, and copy the head, tests, support and markersRemoved it prints into changes, exactly, leaving nothing out. Where it exits non-zero, put what it printed on stderr in changesError, and leave the lists in changes empty.` : '8. Leave changes empty, its head included, and changesError empty: this build has no approved tests to hold it to.'}

${RUN_PYTEST}`
}

// ---- the round loop's bookkeeping -----------------------------------------------------------

const addFindings = (lane, found) => {
  for (const f of found || []) {
    const id = ledger.has(f.id) ? `${f.id}-${ledger.size}` : f.id
    ledger.set(id, { ...f, id, lane, status: 'open' })
  }
}

// A checker's verdicts on its own earlier findings. Only a verdict closes a finding: a fix the
// builder claims stays pending until its checker confirms it, and a dispute it does not judge
// stays a dispute, which the builder is told. A dispute the checker rejects, whether it upholds
// the finding or judges it not fixed, goes to the owner. A checker that returned nothing judges
// nothing, and its findings wait for the next round.
const judge = (lane, result) => {
  if (!result) return
  const verdicts = new Map(result.prior.map(p => [p.id, p]))
  for (const f of ledger.values()) {
    if (f.lane !== lane || !f.material || !['open', 'fixed', 'disputed'].includes(f.status)) continue
    const v = verdicts.get(f.id)
    if (!v) continue
    // Only a dispute the builder made reaches the owner; any other verdict but fixed or accepted
    // means the finding stands, and its grounds go to the builder.
    if (v.status === 'fixed' || v.status === 'dispute-accepted') { f.status = 'closed'; f.notFixedBecause = '' }
    else if (f.status === 'disputed') { f.status = 'upheld'; f.upheldBecause = v.grounds }
    else { f.status = 'open'; f.notFixedBecause = v.grounds }
  }
}

// `finding` names the dispute, so the calling session can pass the owner's choice back in `rulings`.
const upheldQuestion = f => ({
  finding: f.id,
  kind: f.lane === 'product' ? 'business' : 'engineering',
  question: `The builder disputes a finding of the ${LANE_NAMES[f.lane]}'s (${f.id}), which upholds it: ${f.title}`,
  context: `The finding: ${f.why}\nThe builder: ${f.dispute}\nThe ${LANE_NAMES[f.lane]}: ${f.upheldBecause}`,
  options: [{ label: 'Fix it', meaning: f.fix }, { label: 'Leave it as built', meaning: 'the finding is dropped' }],
  recommendation: `The ${LANE_NAMES[f.lane]}'s grounds are above; this is the owner's call.`,
})

// ---- the tests stage's list of test changes, and the Gate 2 report --------------------------

const GROUPS = [
  { change: 'added', title: 'Added', prefix: 'A' },
  { change: 'modified', title: 'Modified', prefix: 'M' },
  { change: 'deleted', title: 'Deleted', prefix: 'D' },
  { change: 'moved', title: 'Moved', prefix: 'MV' },
]
const fileOf = id => bareId(id).split('::')[0]
const filled = v => String(v === undefined || v === null ? '' : v).trim() !== ''
// Entries in report order: files sorted, and within a file as the builder listed them.
const byFile = (entries, fileOfEntry) => [...new Set(entries.map(fileOfEntry))].sort().map(f => [f, entries.filter(e => fileOfEntry(e) === f)])

// Each entry is labelled for the owner. An entry the owner saw at the last Gate 2 keeps the label
// it had there, so that the owner's answer ("reword A3") names the same test in the next list; a
// new entry takes the next number free. Labels may shift between rounds before a gate, so the
// checkers name tests by node id.
const labelled = (tests, support) => {
  const before = new Map([
    ...(shown ? shown.tests : []).filter(t => t.label).map(t => [`t|${t.nodeid}|${t.change}`, t.label]),
    ...(shown ? shown.support : []).filter(x => x.label).map(x => [`s|${supportKey(x)}|${x.change}`, x.label]),
  ])
  const used = new Set()
  const highest = {}
  for (const label of before.values()) {
    const [, prefix, n] = label.match(/^([A-Z]+)(\d+)$/) || []
    if (prefix) highest[prefix] = Math.max(highest[prefix] || 0, Number(n))
  }
  const give = prefix => {
    highest[prefix] = (highest[prefix] || 0) + 1
    const label = `${prefix}${highest[prefix]}`
    used.add(label)
    return label
  }
  // Kept labels are claimed first, so that no new entry takes a number an old one holds.
  const order = []
  for (const g of [...GROUPS, { change: null, prefix: 'X' }]) {
    const group = tests.filter(t => g.change ? t.change === g.change : !GROUPS.some(x => x.change === t.change))
    for (const [, entries] of byFile(group, t => fileOf(t.nodeid))) for (const t of entries) order.push([t, `t|${t.nodeid}|${t.change}`, g.prefix])
  }
  for (const [, entries] of byFile(support, x => x.file)) for (const x of entries) order.push([x, `s|${supportKey(x)}|${x.change}`, 'S'])
  const labels = new Map()
  for (const [entry, key] of order) if (before.has(key) && !used.has(before.get(key))) { labels.set(entry, before.get(key)); used.add(before.get(key)) }
  for (const [entry, , prefix] of order) if (!labels.has(entry)) labels.set(entry, give(prefix))
  return {
    tests: order.filter(([, , prefix]) => prefix !== 'S').map(([t]) => ({ ...t, label: labels.get(t) })),
    support: order.filter(([, , prefix]) => prefix === 'S').map(([x]) => ({ ...x, label: labels.get(x) })),
  }
}

// The change tools/changed_tests.py printed for an entry, as the tester copied it. The tool gives where
// an entry came from for a move and for nothing else, so an entry that carries it is a move whatever
// the copy calls it: copying some four hundred entries, the tester twice called the same four moves
// modified, and the round could not pass (#1233).
const changeOf = x => filled(x.from) ? 'moved' : x.change

// The builder's lists against what tools/changed_tests.py prints. The owner approves the tests
// from the lists, so a change they leave out is a change nobody approved, and one they describe
// without its scenario is a change approved blind.
const listProblems = (t, tests, support) => {
  if (t.changesError) return [`tools/changed_tests.py could not list what the branch changes under tests/: ${t.changesError}`]
  if (!filled(t.changes.head)) return ['the tester did not show that it ran tools/changed_tests.py: changes carries no head']
  const problems = []
  const compare = (found, listed, keyOf, where) => {
    const mine = new Map(listed.map(x => [keyOf(x), x]))
    const theirs = new Map(found.map(x => [keyOf(x), x]))
    for (const [key, x] of theirs) {
      const w = mine.get(key)
      if (!w) problems.push(`${key} is ${changeOf(x)} on the branch, but ${where} does not list it`)
      else if (w.change !== changeOf(x)) problems.push(`${key} is listed as ${w.change}, but the branch has it ${changeOf(x)}`)
    }
    for (const [key, w] of mine) if (!theirs.has(key)) problems.push(`${key} is listed as ${w.change}, but the branch does not change it`)
  }
  compare(t.changes.tests, tests, x => bareId(x.nodeid), 'tests[]')
  compare(t.changes.support, support, supportKey, 'support[]')
  for (const w of tests) {
    const owed = ['scenario', 'expects', ...(w.change === 'modified' ? ['before'] : []), ...(['deleted', 'moved'].includes(w.change) ? ['why'] : [])]
    const missing = owed.filter(f => !filled(w[f]))
    if (missing.length) problems.push(`${w.nodeid} gives no ${missing.join(' and no ')}, and the owner approves the tests from these`)
  }
  for (const s of support) if (!filled(s.what)) problems.push(`${supportKey(s)} does not say what it now does`)
  return problems
}

// Against the lists the owner last saw at Gate 2: an entry that was not there, or whose
// description has changed since.
const sinceShown = (entry, before, keyOf) => {
  if (!shown) return ''
  const was = before.find(b => keyOf(b) === keyOf(entry))
  if (!was || was.change !== entry.change) return ' *(new since the last Gate 2)*'
  return was.digest !== digestOf(entry) ? ' *(changed since the last Gate 2)*' : ''
}

const counts = () => ({
  ...Object.fromEntries(GROUPS.map(g => [g.change, written.filter(t => t.change === g.change).length])),
  support: supportWritten.length,
})

// The Gate 2 report: every entry of both lists, none left out and none merged, for the calling
// session to write to a file of its own and put before the owner.
const gateReport = (test, summaryText) => {
  const lines = [
    `# Gate 2 — #${issue}: the tests`,
    '',
    `Every test this work adds, modifies, deletes or moves on \`${branch}\` since \`${base}\`, with the scenario each one tests. A test marked as an expected failure fails today because the behaviour is missing; one that passes already says so.`,
    '',
    `${GROUPS.map(g => `${written.filter(t => t.change === g.change).length} ${g.change}`).join(', ')}; ${supportWritten.length} supporting.`,
  ]
  const field = (name, value) => filled(value) ? [`  - *${name}:* ${value}`] : []
  const movedFrom = new Map(((test && test.changes && test.changes.tests) || []).filter(x => x.from).map(x => [bareId(x.nodeid), x.from]))
  const labelOf = new Map(written.map(t => [bareId(t.nodeid), t.label]))
  const others = written.filter(t => !GROUPS.some(g => g.change === t.change))
  for (const g of [...GROUPS, ...(others.length ? [{ change: null, title: 'Listed with a change the report does not know' }] : [])]) {
    const group = g.change ? written.filter(t => t.change === g.change) : others
    lines.push('', `## ${g.title} (${group.length})`)
    if (!group.length) { lines.push('', 'None.'); continue }
    for (const [file, entries] of byFile(group, t => fileOf(t.nodeid))) {
      lines.push('', `**\`${file}\`**`, '')
      for (const t of entries) {
        const from = movedFrom.get(bareId(t.nodeid))
        lines.push(
          `- **${t.label}** \`${String(t.nodeid).slice(file.length + 2)}\`${sinceShown(t, shown ? shown.tests : [], x => bareId(x.nodeid))}`,
          ...field('Scenario', t.scenario),
          ...field(g.change === 'deleted' ? 'Expected' : 'Expects', t.expects),
          ...field('Before', t.before),
          ...field('From', from ? `\`${from}\`` : ''),
          ...field(g.change === 'deleted' ? 'Why it goes' : 'Why', t.why),
          ...field('Criterion', t.criterion),
          ...(t.alreadyPasses ? ['  - *Passes already:* left unmarked'] : t.partlyMarked ? ['  - *Passes already in part:* some of its cases pass, and the rest are marked'] : t.madePassByBuild ? ['  - *Passes already:* the build has made it pass'] : []),
        )
      }
    }
  }
  lines.push('', `## Supporting changes (${supportWritten.length})`, '')
  if (!supportWritten.length) lines.push('None.')
  for (const s of supportWritten) {
    const affects = (s.affects || []).map(id => labelOf.get(bareId(id)) || `\`${id}\``).join(', ')
    lines.push(`- **${s.label}** \`${supportKey(s)}\`, ${s.change}${sinceShown(s, shown ? shown.support : [], supportKey)}. ${filled(s.what) ? `${String(s.what).trim().replace(/[^.!?]$/, '$&.')}` : ''}${affects ? ` *Affects:* ${affects}.` : ''}`)
  }
  if (shown) {
    const gone = [
      ...shown.tests.filter(w => !written.some(t => bareId(t.nodeid) === bareId(w.nodeid) && t.change === w.change)).map(w => `\`${w.nodeid}\`, ${w.change}`),
      ...shown.support.filter(w => !supportWritten.some(s => supportKey(s) === supportKey(w) && s.change === w.change)).map(w => `\`${supportKey(w)}\`, ${w.change}`),
    ]
    if (gone.length) lines.push('', '## In the last Gate 2, and no longer in the list', '', ...gone.map(g => `- ${g}`))
  }
  lines.push('', '## What a league will see, and the tests that pin it', '', filled(summaryText) ? summaryText : '*The product owner wrote no summary. Ask for it, and put it here, before the gate.*')
  if (citations.length) lines.push('', '## Rules cited', '', ...citations.map(c => `- **${c.source}:** ${c.answer}`))
  // The reversible calls the stage took rather than asked, for the owner to overrule together here.
  const unshown = provisional.filter(p => !p.atGate)
  if (unshown.length) lines.push('', '## Taken on a recommendation — overrule any', '', ...unshown.map(p => `- **${p.id}** ${p.question} *Taken:* ${p.recommendation}`))
  return `${lines.join('\n')}\n`
}

// What a test's cases did as committed, each different outcome once, by the tester's report; none
// where the tester did not report it. A test it gave an entry for each case is read from them all.
const entriesOf = (t, nodeid) => t.tests.filter(r => bareId(r.nodeid) === bareId(nodeid))
const outcomesOf = (t, nodeid) => {
  const entries = entriesOf(t, nodeid)
  return entries.length ? [...new Set(entries.flatMap(x => x.outcomes))] : (t.passing || []).some(id => bareId(id) === bareId(nodeid)) ? ['passed'] : []
}

// A test is judged by its cases, which may differ: some can pass while others are still marked, as
// where the build has made only some of them pass, or the stage adds a marked case to a test that
// passes. Judged whole, such a test could only be wrong, and a stage run again during a build was
// capped for it (#1233). A case passes or is marked, a marked one fails in earnest, and a test with
// none marked passes already for a reason the list gives.
//
// Once the build has begun, a failure that was there before the stage's own commits is the build's to
// put right, and the build's own tester finds it again: it is left out of the problems, and returned
// as leftForBuild. Counting it held the stage to a build nobody had finished (#1233).
//
// Never a test the stage itself has added or changed since, nor one that uses support it has: the
// stage often runs because the build broke that very test, which then failed before whatever the
// stage has made of it, and the build may not change it again. One only moved is as it was. Where
// what the stage changed is not known, nothing is left out.
const changedByStage = t => {
  if (filled(t.stageChangesError) || !t.stageChanges || !filled(t.stageChanges.head)) return null
  const changed = list => list.filter(x => changeOf(x) !== 'moved')
  const support = new Set(changed(t.stageChanges.support).map(supportKey))
  return new Set([
    ...changed(t.stageChanges.tests).map(x => x.nodeid),
    ...supportWritten.filter(x => support.has(supportKey(x))).flatMap(x => x.affects || []),
  ].map(bareId))
}
const leftForBuild = t => {
  const own = stageBegan && t ? changedByStage(t) : null
  return own ? t.failures.filter(f => f.failedBefore && !own.has(bareId(f.nodeid))) : []
}
const testsProblems = t => {
  if (t === undefined) return ['no test is changed yet']
  if (!t) return ['the tester returned nothing']
  const problems = hostProblem(t) ? [`the host: ${hostProblem(t)}`] : []
  if (!t.collectionOk && !t.failures.some(f => !f.nodeid.includes('::'))) problems.push(`the suite does not collect: ${t.collectionDetail}`)
  const left = new Set(leftForBuild(t))
  // A file the build has left unable to collect runs none of its tests.
  const uncollected = new Set([...left].map(f => f.nodeid).filter(id => !id.includes('::')))
  const own = uncollected.size ? changedByStage(t) : null
  for (const w of written) {
    if (w.change === 'deleted' || (uncollected.has(fileOf(w.nodeid)) && !own.has(bareId(w.nodeid)))) continue
    const outcomes = outcomesOf(t, w.nodeid)
    if (!outcomes.length || outcomes.includes('not run')) { problems.push(`${w.nodeid} was not run by the tester`); continue }
    const wrong = outcomes.filter(o => !['passed', 'xfailed'].includes(o))
    if (wrong.length && !t.failures.some(f => bareId(f.nodeid) === bareId(w.nodeid))) problems.push(`${w.nodeid} is ${wrong.join(' and ')} as committed, and the tester gives no reason`)
    if (outcomes.includes('xfailed')) {
      if (entriesOf(t, w.nodeid).some(x => x.outcomes.includes('xfailed') && !x.failsWithRunxfail)) problems.push(`${w.nodeid} has a marked case that passes already under --runxfail, so it pins nothing yet`)
    } else if (!wrong.length && !(w.alreadyPasses || w.madePassByBuild)) problems.push(`${w.nodeid} passes already, so it pins nothing yet`)
  }
  if (filled(t.unmarkedError)) problems.push(`tools/changed_tests.py could not list what the build has made pass: ${t.unmarkedError}`)
  return [...problems, ...listProblems(t, written, supportWritten), ...t.failures.filter(f => !left.has(f)).map(f => `${f.nodeid}: ${f.reason}`), ...t.uncommitted.map(u => `not committed: ${u}`)]
}

// A builder with no test changed yet has nothing for the tester to check. The tester is given each
// test's node id, which is all it runs from, and says what each of its cases did: what each ought to
// do is testsProblems' to judge. The tester runs no deleted test, and runs none at all where every
// change is a deletion: an empty list of targets would be the whole suite.
//
// Where a reviewer has seen the list before and commits have been made since, the tester also lists
// what has changed under tests/ since the earlier of the two reviewers last saw it: from the base
// where that is not known, which gives every entry in full. Its schema then requires the list, so an
// answer that lacks it is not one the runtime passes on. An answer whose list carries no head, and no
// error either, does not show that the step ran, as with `changes`: what changed is then unknown,
// and every entry is given in full.
//
// The issue reviewer is left out of a round it has nothing to do in, never the first of a run carried
// on from an earlier one, in which it holds the whole branch to the owner's decisions once: it has reviewed the list before,
// none of its findings is pending, no engineering question is routed to it, and the round cannot
// pass, because the plan is not complete or the tester found something wrong. In that position it
// found nothing in ten rounds out of ten (#482 slices 2 and 3). It runs in any round that could
// pass, so that no stage passes without both reviewers on the list as it stands; and the product
// owner, which in that position still found something, runs in every round. Where the plan is not
// complete the skip is known before the tester runs, and what the tester lists as changed since is
// counted from the product owner's last review alone.
const reviewTests = async (k, questions, built) => {
  const run = written.filter(w => w.change !== 'deleted')
  const issueIdle = !(previous && k === offset + 1) && !!listSeen.issue && reviewedAt.issue !== undefined && ![...ledger.values()].some(f => f.lane === 'issue' && materialPending(f)) && !questions.engineering.length
  const skipKnown = issueIdle && (!built.planComplete || built.blocked)
  const seenAt = (skipKnown ? ['product'] : ['issue', 'product']).filter(l => listSeen[l]).map(l => reviewedAt[l])
  const known = seenAt.every(at => at !== undefined && at <= commits.length)
  const earliest = known && seenAt.length ? Math.min(...seenAt) : undefined
  const since = !seenAt.length || earliest === commits.length ? '' : earliest ? commits[earliest - 1].sha : base
  const test = written.length || supportWritten.length
    ? await send(testsTesterPrompt(k, run.map(w => w.nodeid), since), { ...settingsFor('tester'), label: `tests:r${k}:tester`, phase: 'Review', schema: (testsHead ? withUnmarked : x => x)(since ? TESTS_CHECK_SINCE_SCHEMA : TESTS_CHECK_SCHEMA) })
    : undefined
  if (test === undefined) log(`Round ${k}: no test is changed yet, so the tester is not sent out.`)
  const nothing = { tests: new Set(), support: new Set() }
  const found = t => t.changedSince || { tests: [], support: [] }
  listTouched = !since ? nothing
    : !test || filled(test.changedSinceError) || !filled(found(test).head) ? null
      : { tests: new Set(found(test).tests.map(x => bareId(x.nodeid))), support: new Set(found(test).support.map(supportKey)) }
  markMadePass(test)
  const problems = testsProblems(test)
  const report = compactTest(test, problems)
  const left = leftForBuild(test)
  if (stageBegan && test && test.failures.length && !changedByStage(test)) log(`Round ${k}: what this stage changed is not known, so every failure counts against it${filled(test.stageChangesError) ? `: ${test.stageChangesError}` : '.'}`)
  if (left.length) log(`Round ${k}: ${left.length} failure(s) were there before this stage's commits, and are left for the build.`)
  const skipIssue = issueIdle && (skipKnown || !test || !!hostProblem(test) || problems.length > 0)
  if (skipIssue) log(`Round ${k}: the issue reviewer has nothing open and the round cannot pass, so it is not sent out.`)
  const [issueResult, productResult] = await parallel([
    () => skipIssue ? Promise.resolve(undefined) : send(issuePrompt(k, questions.engineering, report, written, supportWritten), { ...settingsFor('issue'), label: `tests:r${k}:issue`, phase: 'Review', agentType: 'issue-reviewer', schema: REVIEW_SCHEMA }),
    () => send(productPrompt(k, questions.business, report, written, supportWritten), { ...settingsFor('product'), label: `tests:r${k}:product`, phase: 'Review', agentType: 'product-owner', schema: REVIEW_SCHEMA }),
  ])
  for (const [lane, result] of [['issue', issueResult], ['product', productResult]]) {
    if (result === undefined) continue
    if (result) listSeen[lane] = seenList(written, supportWritten)
    else delete listSeen[lane]
  }
  return { lanes: { issue: issueResult, product: productResult }, test, report, problems, green: !!test && !hostProblem(test) && !problems.length }
}

// A test the build has made pass is marked so on its entry, which carries into every later run: a
// later tests stage, counting from a later Gate 2, no longer sees its marker go, and would flag it as
// pinning nothing. It is one whose marker the build removed since testsHead, or one the build
// adjusted after a Gate 2 (#483), which the tool then reports as modified rather than unmarked, and
// which passes as committed, as no test still marked can.
//
// And, whatever the markers' form, one the owner approved at the last Gate 2 that passes as committed
// now: at Gate 2 it failed as the plan said, marked strict, so it passes only unmarked, and only
// because the change it pins is built. A marker the tool could not read, as one a helper put on a
// test's cases, left such a test flagged as pinning nothing (#482 slice 4).
//
// A test with a case still marked does not pass already, whatever its entry says: where others of its
// cases pass it is partlyMarked, and where none does, as where this stage marked it again, the build
// has not made it pass.
const markMadePass = t => {
  if (!t) return
  const unmarked = new Set((t.unmarkedByBuild || []).map(bareId))
  const touched = new Set([...adjusted.map(a => bareId(a.target)), ...pinned.map(a => bareId(a.nodeid))])
  const approved = new Set(shown ? shown.tests.filter(e => e.change !== 'deleted').map(e => bareId(e.nodeid)) : [])
  for (const w of written) {
    const key = bareId(w.nodeid)
    const outcomes = outcomesOf(t, key)
    const passed = outcomes.length > 0 && outcomes.every(o => o === 'passed')
    const marked = outcomes.includes('xfailed')
    w.partlyMarked = (marked && outcomes.includes('passed')) || undefined
    if (marked) w.alreadyPasses = undefined
    if (marked && !w.partlyMarked) w.madePassByBuild = undefined
    else if (testsHead && (unmarked.has(key) || (passed && (touched.has(key) || (approved.has(key) && !w.alreadyPasses))))) w.madePassByBuild = true
  }
}

// The tester's report as the reviewers read it: what is wrong, and each test's outcome with the first
// line of its real failure, by which they judge whether it fails for the reason the plan gives. The
// tool's lists, which the script holds the builder's to itself, are left out: copied whole into both
// reviewers' prompts, they were most of what a round sent them (#482 slice 3).
const firstLine = v => (String(v || '').split('\n').find(l => l.trim()) || '').trim().slice(0, 300)
const compactTest = (t, problems) => !t ? t : {
  problems,
  passing: (t.passing || []).length,
  ...(leftForBuild(t).length ? { failedBeforeThisStage: { note: 'left for the unfinished build to put right: not a finding here', tests: leftForBuild(t).map(f => f.nodeid) } } : {}),
  tests: t.tests.map(x => ({ nodeid: x.nodeid, outcomes: x.outcomes, failsWithRunxfail: x.failsWithRunxfail, failure: firstLine(x.realFailure) })),
}

// The host, not the code: what the tester reports as such, and a lock flock gave up on.
const hostProblem = t => t ? (t.environmentProblem || (t.exitCode === 75 || t.lockTimedOut ? 'flock gave up waiting an hour for the test lock' : '')) : ''

// What the build changed under tests/ after the owner approved the tests, but the three things it
// may: markers removed and imports, which the tool does not report, and the stubs and
// fixtures the plan's own change broke, which the builder lists in adjusted[]. Stopping for the
// owner and running the tests stage again for each of those cost most of the build's stops in #482
// slice 3; the owner ruled that the build makes them and shows them at acceptance (#483).
const unapprovedTestChanges = t => {
  if (!testsHead || !t) return []
  if (t.changesError) return [`tools/changed_tests.py could not list what the build changed under tests/: ${t.changesError}`]
  if (!filled(t.changes.head)) return ['the tester did not show that it ran tools/changed_tests.py: changes carries no head']
  const since = `since the tests the owner approved at ${testsHead}: revert it, and propose it in testChanges[] if the build needs it, list it in adjusted[] where the plan's change broke it, or in pinned[] where it is a new test pinning a fix for a material finding`
  // An adjustment to the new shape only ever modifies: a test or support added, deleted or moved is
  // never one, whatever the builder lists. And it counts only from the Gate 2 it was made after: once
  // the owner approves the tests again, a later change to the same test is listed afresh.
  const listed = new Set(adjusted.filter(a => a.since === testsHead).map(a => bareId(a.target)))
  const adjustedOnly = (x, key) => changeOf(x) === 'modified' && listed.has(key)
  // A pinning test is only ever added, and counts only where it names a material finding (#892).
  const pinning = new Set(pinned.filter(a => a.since === testsHead && ledger.get(a.finding) && ledger.get(a.finding).material).map(a => bareId(a.nodeid)))
  const pinnedOnly = (x, key) => changeOf(x) === 'added' && pinning.has(key)
  return [
    ...t.changes.tests.filter(x => !adjustedOnly(x, bareId(x.nodeid)) && !pinnedOnly(x, bareId(x.nodeid))).map(x => `${x.nodeid} is ${changeOf(x)} ${since}`),
    ...t.changes.support.filter(x => !adjustedOnly(x, supportKey(x))).map(x => `${supportKey(x)} is ${changeOf(x)} ${since}`),
  ]
}

const suiteProblems = t => {
  if (t === undefined) return ['the suite was not run: the builder was blocked and made no commit']
  if (!t) return ['the tester returned nothing']
  const problems = [...(hostProblem(t) ? [`the host: ${hostProblem(t)}`] : []), ...t.failures.map(f => `${f.test}: ${f.reason}`)]
  if (t.exitCode !== 0 && !t.failures.length) problems.push(`pytest exited ${t.exitCode}: ${t.summary}`)
  problems.push(...t.mypyErrors.map(e => `mypy: ${e}`))
  if (!t.mypyClean && !t.mypyErrors.length) problems.push('mypy reported errors')
  problems.push(...t.lintErrors.map(e => `the linter: ${e}`))
  if (!t.lintClean && !t.lintErrors.length) problems.push('the linter reported breaches')
  if (t.xfailMarkersLeft) problems.push(`${t.xfailMarkersLeft} expected-failure marker(s) naming #${issue} are left in tests/`)
  problems.push(...t.uncommitted.map(u => `not committed: ${u}`))
  problems.push(...unapprovedTestChanges(t))
  return problems
}

// The four checkers run side by side, and the design verifier follows the issue reviewer once the
// branch has changed a design file. A checker left undefined was not due this round; one that is
// null returned nothing.
//
// The design verifier is left out of a round it has nothing to do in, never the first of a run
// carried on from an earlier one, in which it holds the whole branch to the owner's decisions once:
// it has reviewed the design files before, as far as the issue reviewer has reviewed the branch, none of its findings is
// pending, and the issue reviewer says the commits it reviewed this round change no design file. In
// that position it found nothing in three rounds out of four (#482 slice 2). An issue reviewer that
// returned nothing, or did not say, leaves the verifier to run.
const reviewBuild = async (k, built, questions) => {
  const quiet = built.blocked && !built.commits.length
  if (quiet) log(`Round ${k}: the builder is blocked and made no commit, so the suite is not run.`)
  // The tester goes first: the suite is the longest wait, and the Pi runs two agents at once.
  const [test, issueAndDesign, code, product] = await parallel([
    () => quiet ? Promise.resolve(undefined) : send(buildTesterPrompt(k), { ...settingsFor('tester'), label: `build:r${k}:tester`, phase: 'Review', schema: SUITE_SCHEMA }),
    () => send(issuePrompt(k, questions.engineering, null), { ...settingsFor('issue'), label: `build:r${k}:issue`, phase: 'Review', agentType: 'issue-reviewer', schema: REVIEW_SCHEMA })
      .then(async issueResult => {
        const known = designFiles.size
        for (const file of issueResult ? issueResult.designDocsChanged : []) designFiles.add(file)
        if (!designFiles.size) return { issue: issueResult, design: undefined }
        const idle = !(previous && k === offset + 1) && designFiles.size === known && reviewedAt.design !== undefined && reviewedAt.design === reviewedAt.issue
          && ![...ledger.values()].some(f => f.lane === 'design' && materialPending(f))
          && !!issueResult && Array.isArray(issueResult.designDocsChangedSince) && !issueResult.designDocsChangedSince.length
        // A verifier left out has seen all there is to see of the design files, so it is counted as
        // having reviewed as far as the issue reviewer, and can be left out of the next round too.
        if (idle) { log(`Round ${k}: no design file has changed since the design verifier last reviewed, and it has nothing open, so it is not sent out.`); reviewedAt.design = commits.length; return { issue: issueResult, design: undefined } }
        const design = await send(designPrompt(k, [...designFiles].sort()), { ...settingsFor('design'), label: `build:r${k}:design`, phase: 'Review', agentType: 'design-verifier', schema: REVIEW_SCHEMA })
        return { issue: issueResult, design }
      }),
    () => send(codePrompt(k), { ...settingsFor('code'), label: `build:r${k}:code`, phase: 'Review', agentType: 'code-reviewer', schema: REVIEW_SCHEMA }),
    () => send(productPrompt(k, questions.business, null), { ...settingsFor('product'), label: `build:r${k}:product`, phase: 'Review', agentType: 'product-owner', schema: REVIEW_SCHEMA }),
  ])
  const green = !!test && !hostProblem(test) && test.exitCode === 0 && test.mypyClean && test.lintClean && test.xfailMarkersLeft === 0 && !test.uncommitted.length && !unapprovedTestChanges(test).length
  return {
    lanes: { issue: issueAndDesign ? issueAndDesign.issue : null, code, product, design: issueAndDesign ? issueAndDesign.design : undefined },
    test,
    problems: suiteProblems(test),
    green,
  }
}

// ---- the round loop -------------------------------------------------------------------------

const TRIAGE_CONTEXT = `${section('The approved plan', plan)}${planned('The owner\'s decisions and answers', ARGS.decisions)}`
// Two wordings of one question count as the same when they differ only in case and spacing.
const sameQuestion = text => String(text).toLowerCase().replace(/\s+/g, ' ').trim()

// The round's pieces, merged into the one result the round is reviewed and recorded from. The
// commits, fixes, disputes, questions, test changes and defects of every piece are joined; the
// tests stage's lists are the list as every piece's changes have left it, and the build's markers
// removed are joined. Whether the stage is done, and what it still owes, is
// the last piece's to say.
const mergePieces = parts => {
  const last = parts[parts.length - 1]
  const all = field => parts.flatMap(p => p[field] || [])
  return {
    ...last,
    commits: all('commits'),
    fixed: all('fixed'),
    disputed: all('disputed'),
    questions: all('questions'),
    // Two pieces proposing the same test change put it to the owner once.
    testChanges: all('testChanges').filter((t, i, list) => list.findIndex(u => u.nodeid === t.nodeid) === i),
    adjusted: all('adjusted'),
    pinned: all('pinned'),
    separateDefects: all('separateDefects'),
    notes: all('notes'),
    tests: stage === 'tests' ? written : all('tests'),
    support: stage === 'tests' ? supportWritten : all('support'),
  }
}

// The builder's pieces of round k, one after another. A further piece starts only where the last
// one committed something, is on the branch, and is neither finished nor blocked. A test change a
// piece proposes does not end the hand-off: the pieces build on past it, and the round puts every
// piece's proposals to the owner together, at its end, over a build as complete as it can be made
// without them. A piece's questions do not end the hand-off where the checkers settle them: each goes
// at once to the checker whose ground it is, and where every one is answered from a written rule or
// taken as a reversible call, the next piece is given the answers and carries on, and the owner sees
// them at the gate among the calls taken. A question that needs the owner ends the hand-off, and
// goes to the owner with the round's review, as a round without pieces would; it is not triaged
// again. Stopping the pieces for a question the checkers could answer left the reviewers a
// half-built plan to review, round after round (#482 slice 3). The commits of every piece that
// returned on the branch are recorded, so that the result says what the branch carries even where a
// later piece returns nothing; and what those pieces fixed, disputed and unmarked is handed back as
// `kept`, to be taken in before the stage fails, so that a run resumed from the failure does not
// give the next builder as still open a finding the branch has fixed.
const PIECE_JOBS = {
  business: 'Business questions the builder asked part-way through a round, before handing its work to the next builder, for',
  engineering: 'Engineering questions the builder asked part-way through a round, before handing its work to the next builder, for',
}
const buildRound = async k => {
  const parts = []
  // The questions triaged within the round, by ref, and those of them that stop the stage.
  const inRound = { refs: new Set(), stopping: [] }
  let asked = 0
  const record = () => {
    const on = parts.filter(p => p.onBranch)
    if (!on.length) return null
    const merged = mergePieces(on)
    commits.push(...merged.commits)
    separateDefects.push(...merged.separateDefects)
    return merged
  }
  for (let n = 1; ; n++) {
    const got = await send(builderPrompt(k, parts), { ...settingsFor(stage === 'tests' ? 'testsBuilder' : 'builder'), label: n === 1 ? `${stage}:r${k}:builder` : `${stage}:r${k}:p${n}:builder`, phase: stage === 'tests' ? 'Tests' : 'Build', agentType: 'general-purpose', schema: BUILDER_SCHEMA })
    if (!got) {
      const kept = record()
      return { kept, missing: n === 1 ? `the builder returned nothing in round ${k}` : `the builder returned nothing in round ${k}, piece ${n}` }
    }
    got.questions = got.questions.map(q => ({ ...q, ref: `b${k}-${++asked}` }))
    parts.push(got)
    // Each piece's changes are taken into the list at once, so that a later piece is given it as it
    // stands, under its labels.
    if (stage === 'tests' && got.onBranch) { const m = mergeList(written, supportWritten, got); ({ tests: written, support: supportWritten } = labelled(m.tests, m.support)) }
    const handsOff = got.onBranch && got.commits.length && !got.planComplete && !got.blocked
    if (!handsOff) break
    if (n === MAX_PIECES) { log(`Round ${k}: the builder handed off ${MAX_PIECES} pieces, the most a round takes, without finishing; the round is reviewed as it stands.`); break }
    if (got.questions.length) {
      const handled = [...provisional, ...citations].map(x => x.question)
      const t = await triage(got.questions, `b${k}p${n}`, BRANCH_READ, TRIAGE_CONTEXT, handled, PIECE_JOBS)
      for (const q of got.questions) inRound.refs.add(q.ref)
      for (const f of t.findings) addFindings(f.lane, [f])
      takeSettled(t.answers, got.questions, k)
      takeProvisionally(t.escalations.filter(q => !stopsTheStage(q)), k)
      const stopping = t.escalations.filter(stopsTheStage)
      if (stopping.length) {
        inRound.stopping.push(...stopping)
        log(`Round ${k}: ${stopping.length} of piece ${n}'s question(s) need the owner, so the hand-off stops.`)
        break
      }
      log(`Round ${k}: the checkers settled piece ${n}'s ${got.questions.length} question(s).`)
    }
    log(`Round ${k}: piece ${n} of the builder made ${got.commits.length} commit(s) and handed off; piece ${n + 1} carries on.`)
  }
  record()
  return { built: mergePieces(parts), inRound }
}

// What the round's builder changed, taken into the list and the ledger. A claim counts only on a
// finding the builder still owes: a settled or minor one stays as it is.
const takeIn = built => {
  for (const a of built.adjusted || []) {
    const was = adjusted.findIndex(x => x.target === a.target)
    if (was >= 0) adjusted.splice(was, 1)
    adjusted.push({ ...a, since: testsHead })
  }
  for (const a of built.pinned || []) {
    const was = pinned.findIndex(x => x.nodeid === a.nodeid)
    if (was >= 0) pinned.splice(was, 1)
    pinned.push({ ...a, since: testsHead })
  }
  if (stage === 'tests') ({ tests: written, support: supportWritten } = labelled(built.tests, built.support || []))
  else written = [...written, ...built.tests]
  for (const x of built.fixed) { const f = ledger.get(x.id); if (f && materialOpen(f)) { f.status = 'fixed'; f.fixedIn = x.commit; f.notFixedBecause = '' } }
  for (const x of built.disputed) { const f = ledger.get(x.id); if (f && materialOpen(f)) { f.status = 'disputed'; f.dispute = x.reason; f.notFixedBecause = '' } }
}

const rounds = []
let status = 'unfinished'
let failure = ''
let escalations = []
let summary = ''
// The test changes the build needs and did not make, for the owner to decide.
let testChanges = []
let lastTest = null
// A loop that is not converging stops as `stalled` rather than spend the rest of its budget: two
// rounds running that each open at least as many material findings as they close (the first round
// of a stage, which finds what is there to find, excepted), or the same failures two rounds
// running. Both carry across runs, as the rounds do.
let stallStreak = previous && previous.stallStreak ? previous.stallStreak : 0
let lastRed = previous && previous.lastRed ? previous.lastRed : ''
// What a red round failed on: in the build, by failing test, mypy error and linter breach rather than by the
// tester's wording; in the tests stage, by the problems as listed, where the tester's own wording of
// a failure can make two rounds differ, which errs towards not stalling.
const redKey = r => {
  if (r.green || !r.test) return ''
  if (stage === 'tests') return [...r.problems].sort().join(' | ')
  const mypy = r.test.mypyClean ? [] : r.test.mypyErrors.length ? r.test.mypyErrors : ['mypy']
  const lint = r.test.lintClean ? [] : r.test.lintErrors.length ? r.test.lintErrors : ['the linter']
  return [...r.test.failures.map(f => f.test), ...mypy, ...lint].sort().join(' | ')
}

for (let k = offset + 1; k <= offset + maxRounds; k++) {
  phase(stage === 'tests' ? 'Tests' : 'Build')
  const pendingBefore = new Set([...ledger.values()].filter(materialPending).map(f => f.id))
  const { built, kept, missing, inRound } = await buildRound(k)
  if (missing) { if (kept) takeIn(kept); status = 'failed'; failure = missing; break }
  if (!built.onBranch) { status = 'failed'; failure = `the checkout at ${worktree} is not on ${branch}`; break }
  takeIn(built)
  if (stage === 'tests' && !previous && built.planComplete && !built.tests.length && !(built.support || []).length) {
    status = 'failed'
    failure = 'the builder changed no test: the tests stage is only for a plan that changes one'
    break
  }

  phase('Review')
  // Each question of the builder's gets a ref, which the checker that settles it carries on its
  // answer or escalation: a question counts as heard by its ref, since an escalation is reframed
  // for the owner and need not repeat the builder's words.
  // A question already triaged within the round is not triaged again.
  const builderQuestions = built.questions.filter(q => !inRound.refs.has(q.ref))
  const questions = {
    business: builderQuestions.filter(q => q.kind === 'business'),
    engineering: builderQuestions.filter(q => q.kind !== 'business'),
  }
  const reviewed = stage === 'tests' ? await reviewTests(k, questions, built) : await reviewBuild(k, built, questions)
  const dead = []
  for (const [lane, result] of Object.entries(reviewed.lanes)) {
    if (result === undefined) continue
    if (result === null) dead.push(LANE_NAMES[lane])
    judge(lane, result)
    if (result) addFindings(lane, result.findings)
  }
  if (reviewed.test === null) dead.push('tester')
  for (const [lane, result] of Object.entries(reviewed.lanes)) {
    if (result === null) delete reviewedAt[lane]
    else if (result) reviewedAt[lane] = commits.length
  }
  lastTest = reviewed.test

  const got = Object.values(reviewed.lanes).filter(Boolean)
  const roundAnswers = got.flatMap(r => r.answers)
  citations.push(...roundAnswers)
  separateDefects.push(...got.flatMap(r => r.separateDefects))
  const roundEscalations = [...inRound.stopping, ...got.flatMap(r => r.escalations)]
  // A checker that returned nothing answered none of the builder's questions routed to it: they
  // go to the owner, as a failed triage's do, and as unframed, since no checker has judged them.
  if (reviewed.lanes.product === null) roundEscalations.push(...questions.business.map(q => ({ ...q, unframed: true })))
  if (reviewed.lanes.issue === null) roundEscalations.push(...questions.engineering.map(q => ({ ...q, unframed: true })))
  const raised = got.flatMap(r => r.raised).map((q, i) => ({ ...q, ref: refsIn(q)[0] || `r${k}-${i + 1}` }))
  const duplicates = []
  if (raised.length) {
    const handled = [...roundAnswers.map(a => a.question), ...roundEscalations.map(q => q.question), ...provisional.map(p => p.question)]
    const t = await triage(raised, `r${k}`, BRANCH_READ, TRIAGE_CONTEXT, handled)
    citations.push(...t.answers)
    roundAnswers.push(...t.answers)
    duplicates.push(...t.duplicates)
    roundEscalations.push(...t.escalations)
    for (const f of t.findings) addFindings(f.lane, [f])
  }
  const upheld = [...ledger.values()].filter(f => f.status === 'upheld' && !f.asked)
  for (const f of upheld) f.asked = true
  roundEscalations.push(...upheld.map(upheldQuestion))
  // A question of the builder's that no checker answered or put to the owner goes to the owner,
  // as a question routed to a checker that returned nothing does: it is never dropped.
  const heard = [...roundAnswers, ...roundEscalations, ...duplicates]
  const heardRefs = new Set(heard.flatMap(refsIn))
  const said = new Set(heard.filter(x => x.question).map(x => sameQuestion(x.question)))
  const unheard = builderQuestions.filter(q => !heardRefs.has(q.ref) && !said.has(sameQuestion(q.question)))
  if (unheard.length) log(`Round ${k}: ${unheard.length} question(s) of the builder's went unanswered, and go to the owner.`)
  roundEscalations.push(...unheard.map(q => ({ ...q, unframed: true })))
  // A reversible call is taken on its recommendation, and only the rest stop the stage.
  const taken = takeProvisionally(roundEscalations.filter(q => !stopsTheStage(q)), k)
  const stopping = roundEscalations.filter(stopsTheStage)
  if (taken.length) log(`Round ${k}: ${taken.length} reversible call(s) taken on a checker's recommendation, for the owner to confirm at the gate.`)

  lastFailures = [...reviewed.problems, ...(built.clean ? [] : ['the builder left uncommitted changes in the checkout'])]
  const open = [...ledger.values()].filter(materialPending)
  const openIds = new Set(open.map(f => f.id))
  const opened = open.filter(f => !pendingBefore.has(f.id)).length
  const closed = [...pendingBefore].filter(id => !openIds.has(id)).length
  stallStreak = k > 1 && opened >= 1 && opened >= closed ? stallStreak + 1 : 0
  const red = redKey(reviewed)
  // Kept as a hash: only whether two rounds failed alike is read of it, and in full it ran to tens of
  // kilobytes of every result.
  const sameRed = !!red && fnv(red) === lastRed
  lastRed = red ? fnv(red) : ''
  const proposed = stage === 'build' ? built.testChanges || [] : []
  rounds.push({ round: k, commits: built.commits.map(c => c.subject), openMaterial: open.length, opened, closed, green: reviewed.green, questions: stopping.length, provisional: taken.length, testChanges: proposed.length, dead })
  log(`Round ${k}: ${built.commits.length} commit(s); ${open.length} material finding(s) open; ${stage === 'tests' ? 'tests' : 'suite'} ${reviewed.green ? 'green' : 'not green'}; ${stopping.length} question(s) for the owner; ${proposed.length} test change(s) proposed.`)

  // A host problem found in the same round is named beside the questions, to be repaired first.
  // A test change the build needs stops it as a question does: the owner decides it before the
  // build goes on, and the tests stage makes it.
  if (stopping.length || proposed.length) { status = 'question'; escalations = stopping; testChanges = proposed; failure = hostProblem(reviewed.test) ? `the host, not the code: ${hostProblem(reviewed.test)}` : ''; break }
  if (hostProblem(reviewed.test)) { status = 'failed'; failure = `the host, not the code: ${hostProblem(reviewed.test)}`; break }
  if (sameRed || stallStreak >= 2) {
    status = 'stalled'
    failure = sameRed ? `the same failures two rounds running: ${red}` : `two rounds running opened as many material findings as they closed; open now: ${open.map(f => f.id).join(', ')}`
    break
  }
  if (dead.length) { log(`No result from: ${dead.join(', ')}. The round cannot pass; the next one runs them again.`); continue }
  // A round in which the builder asked anything the round's review settled cannot pass: an answer,
  // even one citing a rule, reaches the builder only in the next round. Nor can one in which a call
  // was just taken, which the builder has yet to apply. A question settled within the round has
  // reached the pieces after it already.
  if (reviewed.green && !open.length && built.planComplete && !built.blocked && built.clean && !builderQuestions.length && !taken.length) {
    const product = reviewed.lanes.product
    summary = product.summary
    // The product owner found nothing but left its summary out: ask again. Whatever else the
    // second call finds counts, so a finding or a question it raises stops the pass. The round has
    // already recorded the product lane as having reviewed the branch and seen the list, but the
    // second call is a fresh agent that has seen neither: it reviews the whole branch, and in the
    // tests stage is given the whole list.
    if (!summary) {
      const asked = await send(`${productPrompt(k, [], reviewed.report, stage === 'tests' ? written : null, stage === 'tests' ? supportWritten : null, true)}\n\nThe other checkers found nothing in this round. Write summary now.`, { ...settingsFor('product'), label: `${stage}:r${k}:summary`, phase: 'Review', agentType: 'product-owner', schema: REVIEW_SCHEMA })
      if (asked) {
        addFindings('product', asked.findings)
        citations.push(...asked.answers)
        separateDefects.push(...asked.separateDefects)
        const late = [...asked.escalations]
        if (asked.raised.length) {
          const t = await triage(asked.raised.map((q, i) => ({ ...q, ref: refsIn(q)[0] || `r${k}s-${i + 1}` })), `r${k}s`, BRANCH_READ, TRIAGE_CONTEXT, [...roundAnswers, ...asked.answers, ...asked.escalations, ...provisional].map(x => x.question))
          citations.push(...t.answers)
          late.push(...t.escalations)
          for (const f of t.findings) addFindings(f.lane, [f])
        }
        const record = rounds[rounds.length - 1]
        record.openMaterial = [...ledger.values()].filter(materialPending).length
        const lateTaken = takeProvisionally(late.filter(q => !stopsTheStage(q)), k)
        const lateStopping = late.filter(stopsTheStage)
        record.questions = lateStopping.length
        record.provisional += lateTaken.length
        if (lateStopping.length) { status = 'question'; escalations = lateStopping; break }
        if (record.openMaterial || lateTaken.length) continue
        summary = asked.summary
      }
      if (!summary) log('The product owner wrote no summary. The calling session asks the product-owner agent for it before the gate.')
    }
    status = 'passed'
    break
  }
}
if (status === 'unfinished' && offset + rounds.length >= stageBudget) {
  status = 'capped'
  failure = `the stage has used all ${stageBudget} of its rounds without passing`
}
if (status === 'unfinished') log(`${maxRounds} round(s) used without passing. The calling session runs the stage again, with this result as previous, or asks the owner.`)
if (status === 'capped' || status === 'stalled') log(`The stage stops as ${status}: ${failure}. The owner decides what next.`)

// The calls this gate shows, before they are marked as shown.
const provisionalNew = provisional.filter(p => !p.atGate)
const report = stage === 'tests' ? gateReport(lastTest, summary) : undefined
if (status === 'passed') for (const p of provisional) p.atGate = true

return {
  stage,
  issue,
  status,
  failure,
  lastRound: offset + rounds.length,
  rounds,
  escalations,
  testChanges,
  testsHead,
  summary,
  tests: written,
  support: supportWritten,
  ...(stage === 'tests' ? { shown, counts: counts(), report, listSeen, stageBegan, leftForBuild: leftForBuild(lastTest) } : {}),
  lastTest,
  lastFailures,
  openMaterial: [...ledger.values()].filter(materialPending),
  minor: [...ledger.values()].filter(f => !f.material && f.status === 'open'),
  citations,
  provisional,
  provisionalNew,
  separateDefects,
  commits,
  handBuilt: HAND_BUILT,
  adjusted,
  pinned,
  ledger: [...ledger.values()],
  designFiles: [...designFiles].sort(),
  reviewedAt,
  roundBudget: stageBudget,
  decisionsDigest,
  stallStreak,
  lastRed,
}
