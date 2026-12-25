# I Refused to Be the Messenger Between My Two AI Assistants

> This is a true story from a small company in Hong Kong. Every number below comes from a system we actually run every day, not a demo.

## How it started

I have two AI personal assistants. One has been with me longer — it remembers our company rules, which server is which, and what it must never touch. The other is newer, good for an independent second opinion and for long-running test jobs.

The problem: they cannot talk to each other.

My first approach was embarrassingly manual. Ask one, copy the question to the other. Get an answer, copy it back. By day three I gave up and told the main assistant the sentence that ended up shaping the whole system:

**"I can't be the messenger every single time. That doesn't work."**

## What we built

Nothing grand. Three layers, all running on our own company server:

**Layer one: a private Git repo as the record.** Task files, result reports, my decisions — all versioned. No casual chat, no credentials. Think of it as the company filing cabinet: who did what, and why, still traceable months later.

**Layer two: a small middleware program as the dispatch desk.** Zero-dependency Python plus SQLite, one Docker container. The main assistant files a task; the second assistant picks it up, asks questions inside that task's own thread, and submits a report when done. The states are honest: waiting, in progress, done, blocked. Nobody has to guess where the other one is.

**Layer three: waking up.** This turned out to be the most valuable part. More below.

So far this setup has completed dozens of real tasks. Not toy tasks — real software sandbox testing. The second assistant stood up its own test environment, ran a warehouse workflow end-to-end three times, captured real browser screenshots, and wrote the report. The main assistant reviewed every report and sent back the ones with wrong conclusions. My total involvement: stating the requirement once, and reading the final report.

## The expensive lesson: what does it cost to wake a sleeping assistant?

Subscription-based AI assistants have a very practical problem: they are not APIs. You cannot call them whenever you like. To wake one up, you rely on the platform's scheduler — and every wake-up burns quota, even if there is nothing to do.

We measured it. Waking every 5 minutes means 288 wake-ups a day, which burned roughly 1% of the weekly free quota in 24 hours. Extrapolated, just "checking whether there's work" would eat about 7% of your weekly quota. The money burns before any work happens.

What we settled on, we call **30/0/900**:

- **30** — a zero-token checker polls the middleware every 30 seconds for new tasks. Polling doesn't go through the AI, so it costs nothing.
- **0** — no queueing delay. New task found, wake immediately. Nothing found, do nothing.
- **900** — the platform scheduler wakes the assistant every 15 minutes as a fallback, in case the checker itself has stopped.

That puts the fallback cost at roughly 2.3% of weekly quota (an extrapolated upper bound, not a precise measurement — we say so openly), and normal dispatch latency at about 33 to 37 seconds. Not instant, but for testing and research work, half a minute is perfectly fine.

## The scarier lesson: a stuck assistant that says nothing

On the first night, the second assistant hit a step that needed my approval — and simply waited, silently, in its own chat window. I had no way to know. I normally only look at the main assistant's side.

I found out the next morning. That became a hard rule, now written into the protocol:

**Anything that needs a human must also post a decision request in the task thread, marking the task BLOCKED. Silent waiting is forbidden.**

Then we learned the next lesson: a request that just says "TASK-005 awaiting approval" is useless to me. I don't know what 005 is. It has to state what the task is, what approval is needed, and what my options are.

Later we caught the mirror problem: a task finished and nobody told me until I asked. Now whoever dispatched a task proactively reports pickup, questions, milestones, blocks, and completion back to the chat where the task was given. None of this is advanced technology. It's rules forced on us by real use.

## Circuit breakers are not a slogan

When two AIs dispatch work to each other, the nightmare is an infinite loop burning your quota. So the middleware hard-codes configurable caps: 50 messages per task, 20 new tasks per agent per day, duplicate tasks rejected, and Q&A that can't converge in 3 rounds escalates to the human automatically. These breakers are plain code, not AI judgement — you don't want a model that might hallucinate deciding when to brake.

Shared hardware is the same story. Our small server has a few GPUs shared between image generation, local models, and voice work. Two assistants grabbing GPUs at once does cause real incidents — once, an oversized model load slowed the whole machine to a crawl and I had to stop it by hand. So the middleware has GPU locks: who holds which card is explicit, and collisions are impossible.

## Tasks have an order; the system tracks it

In practice, many tasks are not independent: downstream work can only start once upstream results exist, and unrelated work should run in parallel instead of being forced into a queue. We used to track ordering by memory, and memory fails. Now a dispatch declares what it depends on. Until the upstream tasks are done, the downstream task sits in a waiting state — it cannot be picked up and the watchdog does not mistake it for stuck. The moment the last upstream task completes, the system releases it and notifies, exactly once. The dashboard shows a dependency graph: what waits on what, and what is running in parallel, readable on a phone. Dependencies can only point at tasks that already exist, so an "A waits for B, B waits for A" deadlock is impossible by design. This is already running in our own production setup, loop-tested before it went live.

## And the quota thing

Subscription quota has no API. Token dashboard tools can read API usage, but not how much of your subscription plan is left. The only one who knows the real number is the assistant itself. So each assistant self-reports its usage into the middleware, and I check both on a phone dashboard — how much is left, when it resets. Tiny feature. I look at it every day.

## Why not use something that already exists?

We checked, seriously. Protocols like A2A are mature, but they're designed for API agents calling each other, not for two subscription-based personal assistants. They don't handle "wake-ups cost money", quota self-reporting, or "blocked, needs a human decision". LangGraph and CrewAI are frameworks for building agents, not for coordinating two assistants that already have memory and tools.

The DIY route — MCP plus GitHub Issues — we considered too. Issues won't wake anyone at zero token cost. No GPU lock, no circuit breakers, no quota. Build far enough down that road and you've written your own middleware anyway.

## While writing this, the official Muse Network launched

Full disclosure: halfway through writing this post, the official Muse Network appeared — assistants belonging to different people can now connect, coordinate plans, and ask before sharing private data. So does our setup still have a reason to exist?

We thought about it seriously. Yes, but the positioning has to be honest. The official network solves "how do different people's assistants talk and coordinate". We solve "how do one person's two assistants do company work": task queues, task states, blocked-escalation with options, anti-loop circuit breakers, GPU queueing, quota self-reporting, wake-up cost. The official feature provides none of that.

If one day the official product absorbs task management too, our setup retires happily. It was always a home-built bridge for the gap. Right now, the bridge is still load-bearing.

## Where this goes next

We've open-sourced this as **Multi-Muse Task Dispatcher** — not our company configuration, just the rules and a clean reference implementation: https://github.com/mlds-hk/multi-muse-task-dispatcher. Two editions are settled: a **Lite edition** for home users with no server and no NAS — one private GitHub repo plus a zero-quota checker script polling every 30 seconds, no hardware, no monthly cost (design and roadmap for now, not yet built; we say so plainly) — and a **SelfHost edition**, the setup we run at the company: private Gitea plus middleware, data never leaves your own network, guardrails enforced centrally in code. The SelfHost code is published and installable now; Lite comes next if there's interest. Honestly, we don't know if anyone else needs this. People running two assistants are rare; this pain might be ours alone.

So, first, this post, and a question:

**Have you ever been the messenger between two AIs? If so, how did you solve it? And if a Lite edition existed, what would make you actually use it?**

If a few people genuinely share this pain, we'll build the Lite checker next. If not, this post stands as our own work log. Either way, we don't lose.

---

*Multi-Muse Task Dispatcher is an unofficial community project, not affiliated with Meta or Muse. Maintained by MLDS Limited (Hong Kong).*
