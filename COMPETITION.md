# Context Autopsy: competition field check

Checked 11 December 2026, 09:46 WIB. Deadline is 15 December 2026, 23:59 PT, which is 16 December 2026, 14:59 WIB. The contest page and rules both state the 15 December PT deadline [1][2].

## Short answer

Context Autopsy fits the grand prize argument better than a plain document question-answering app. One Savant request held 363 VULTUR files and 2,744,164 tokens. Across probe, full, and second-pass runs, 9 contradictions passed a deterministic citation check and hand curation, and the verifier rejected 4 more. That gives the judges three things they asked for in one run. The context is large, the task needs the whole corpus at once, and the output can be checked line by line.

The weak points are also clear. The run used 68.6% of the 4M window, not close to all of it. One corpus and one main run leave room for a judge to call the result a good demo rather than a measured tool. The exoplanet story is memorable, but a judge scoring usefulness will ask who runs this on Monday morning. The upgrades in progress answer those three objections directly. The ablation answers the retrieval objection. The planted benchmark at 1M and 3M tokens answers the scale objection. A second corpus and applied fixes answer the usefulness objection.

## What the contest actually rewards

SubQ offers $40,000 in total prizes, split half in cash and half in API credits [1][2].

| Prize | Amount | What wins it |
|---|---:|---|
| Grand Prize | $20,000 | Best overall project |
| Best Coding Application | $5,000 | Repository-scale coding |
| Best Document Intelligence | $5,000 | Insight across massive amounts of information |
| Best Agent Workflow | $5,000 | New harnesses, multi-agent systems, or long-horizon workflows |
| Most Viral | $5,000 | Best launch post, with X reach as one factor |

Source for the table: the contest page and the official rules [1][2]. Each entry can win only one prize, and each entry is considered for every category it fits [2]. Context Autopsy should be entered as a grand prize and document intelligence project. It also touches agent workflow through the one-command folder auditor, but that is a supporting claim. Leading with three categories would blur the pitch.

Judges score the four judged prizes on use of long context, technical execution, usefulness, and originality [1][2]. The rules define use of long context with a hard test. The project must depend on Savant seeing a large context in one request, in a way a short-context model with retrieval could not match [2]. The contest page says the same thing in plainer words. A project that works just as well on a small context model will not win [1]. Ties break on the long-context score first [2], so long context decides close calls.

Entry requires a public repo whose README explains the Savant use, an X post with the repo link and a demo, a tag for @subquadratic, the hashtags #BuiltWithSavant and #contest, and the entry form [1][2]. Up to three projects per person or team are allowed [1][2]. Savant is free through 13 December on the SubQ API, OpenCode, and Vercel [1]. Heavy runs belong before that date.

Most Viral is scored on how clearly the post and demo show the project, the creativity and quality of the post, and reach measured on X at 18 December 2026, 23:59 PT [2]. Reach alone does not decide it [2]. A clear demo chart helps the viral score and the judged scores at the same time.

## Visible entries

No competitor entry was visible in indexed public sources on 11 December 2026.

Search method. Web searches ran for "#BuiltWithSavant contest SubQ entries", the exact hashtag with "contest" and December 2026, the exact hashtag with x.com and subquadratic, and the exact hashtag with GitHub. Results returned the contest page, the rules, Savant launch coverage, and unrelated projects that use the word Savant. No entrant post, repo, or demo appeared.

That result has limits. X search inside a logged-in account was not part of this check, and X posts often index late or not at all. The contest started 9 December 2026 at 08:00 PT [2], so this check ran about two days into a seven-day contest. Entrants who post near the deadline will not show up yet. Treat the field as unseen, not empty. Re-run the hashtag search on X itself on 13, 14, and 15 December.

One signal is visible. The contest page carries a worked example entry. It points Savant at a 2.3M-token monorepo in one request and maps every auth path, with the line "No chunking, no RAG" [1]. That example tells entrants what a good entry looks like to SubQ. Large token count stated up front. One request. A task that spans the whole artifact. Context Autopsy already matches that shape, and its token count is higher than the example.

SubQ says over 110,000 people tried Savant in the week after launch and together used over 5 trillion tokens per day [1]. Those are SubQ's own numbers. They say the pool of possible entrants is large. They say nothing about how many will enter.

## Likely field by category

Everything in this section is inference. No entry below was seen. The guesses come from the prize descriptions, the example entry, and the use cases SubQ names in its own launch post. SubQ names repository-scale coding, long-running agents that keep their full history, and document intelligence over filings, legal documents, and research papers [3].

### Coding

Inference. Expect whole-repo tools. A monorepo map of auth paths, data flow, or dead code. A migration or refactor planned across hundreds of files in one pass. A security audit that traces a value from entry point to sink across the repo. The example entry on the contest page is exactly this shape [1], so several entrants will copy it with a real repo. SubQ also trained Savant on repository-scale tasks where the model must find relevant code and trace dependencies without being pointed at them [3]. A strong coding entry will show a diff or a verified finding, not only a summary. Context Autopsy loses this category on framing alone. It audits documents and evidence. It does not edit code. Do not chase this prize.

### Document intelligence

Inference. Expect question answering over a large pile of filings, contracts, court records, or papers, with citations. Expect timelines built from years of records. Expect a smaller number of contradiction or inconsistency finders, since SubQ's launch post names reconciling conflicting information as a document intelligence use [3]. This is Context Autopsy's home category and its closest competition. A rival with a famous corpus, such as a public company's full filing history, could beat VULTUR on instant recognition. Context Autopsy beats a question-answering rival on the long-context test. A question can be answered from retrieved chunks. A contradiction hunt cannot, because nobody knows which two passages conflict before the whole corpus is read. That sentence belongs in the README and the X post, in plain form.

### Agent workflow

Inference. Expect agents that never compact their history. One agent holding months of tool calls, decisions, and observations, then resuming or auditing its own run. Expect multi-agent setups where every agent reads the same shared history instead of passing summaries. SubQ pitches exactly this use, with agents keeping full history so they can revisit earlier decisions without summarizing or evicting context [3]. A strong entry here will show a long run completing, with token counts per step. Context Autopsy's folder auditor is a workflow, but it is one audit pass, not a long-horizon agent. Claim this category only as a secondary fit.

### Most Viral

Inference. Expect stunts with a number in the first line. A whole book series, a whole codebase, a year of messages, fed in at once, with a surprising answer. Expect game or world generation, since the contest page invites entrants to build "a harness, a workflow, a tool, an app or a world" [1]. Expect screen recordings that show the token count climbing past 1M. Context Autopsy has a real story for this prize. An exoplanet hunt's own evidence disagreed with itself in 9 places, and a checker caught 4 bad citations. That story needs a chart or a 30-second demo that shows it without reading. Numbers first, explanation second.

### Grand Prize

Inference. The grand prize winner probably combines two things. A token count near the top of the window, and a product a judge can imagine using or funding. A polished app with users could beat a stronger technical demo on usefulness. A research-grade measurement could beat a polished app on long context and originality. Context Autopsy sits in the second group. Its path to the grand prize runs through measurement quality, not interface polish. The ablation and the planted benchmark are therefore grand prize work, not extra credit.

## The judges

The contest page names three judges. Alex Whedon, co-founder and CEO. Saul Ramirez, Head of Research. Richard Rabbat, Chief Product Officer [1]. The rules say a panel of SubQ staff across product research and engineering judges the entries [2]. Read the three names as the public face of that panel.

### Alex Whedon

Whedon argues that enterprises build AI products on differentiated data, and the value comes from turning that data into insights, answers, actions, or code [4]. He says enterprises he has worked with limit themselves to about 100,000 to 200,000 tokens even on models that accept 1M [4]. He calls the shift away from rationing "context maxing" [4]. He also said SubQ started Savant at 4M tokens so customers could saturate the window, learn what it does, and give feedback before larger windows arrive [4].

What that means for the entry. Show saturation and show differentiated data. The VULTUR corpus is differentiated data. Nobody else has that exact evidence pack. The token count should climb as close to 4M as the corpus and the benchmark allow. A 3M-token planted run speaks his language. State the count in the first line of the post.

### Saul Ramirez

Ramirez is an equal-contribution lead author of the SubQ-1.1-Small technical report, which describes Subquadratic Sparse Attention as a content-dependent sparse attention mechanism with linear compute and memory cost [5]. That report measures retrieval accuracy at long context and reports 98% retrieval at 12M tokens for the research model [5]. The 12M figure is a research result. Production Savant stops at 4M [6].

What that means for the entry. A research judge will look for controls. How many planted contradictions were found, how many were missed, and how the retrieval baseline did on the same corpus. The deterministic verifier should appeal to this judge. It turns model output into claims that either check out against file and line or get rejected. Report the rejection count. Hiding the 4 rejected findings would waste a strength.

### Richard Rabbat

Rabbat leads product strategy, roadmap, and customer experience at SubQ [7]. Before SubQ he founded Lighty AI, where he heard leaders push AI adoption and then tell teams to cut usage when bills arrived [7]. His stated view is that AI abundance requires efficiency in compute and memory [7]. SubQ hired him to help move from a research-centric company to a customer-centric one [7].

What that means for the entry. A product judge will ask who uses this, how often, and what it costs per run. Answer with numbers. At list price, 2,744,164 input tokens cost about $0.27 before output tokens, using SubQ's rate of $0.10 per million input tokens [3]. One command on any folder answers the who question better than the exoplanet story does. Show the tool running on a second corpus that a product manager would recognize, such as a codebase's docs or a set of contracts.

## Savant capabilities and limits

Facts below come from SubQ's launch post and API docs. Benchmark scores are SubQ's own reported numbers [3].

- Context window is 4M tokens, shared between input and output [6][8]. A prompt that fills the window leaves no room for the answer. If input plus max_tokens exceeds the window, the API returns a 400 error [8].
- Pricing is $0.10 per million input tokens, $0.01 per million cached input tokens, and $0.50 per million output tokens, at the same rate at any prompt length [3]. Savant is free through 13 December for the contest period [1].
- Reasoning is always on. Effort settings are low, high, and max. High is the default. Turning reasoning off returns a 400 error [8]. Docs recommend max for hard questions over long inputs where accuracy matters more than latency and cost [8].
- Reasoning tokens bill as output tokens and count inside max_tokens [8]. Docs recommend setting max_tokens above 16,000 or omitting it [8]. A tight cap can return a 200 response with null content and finish_reason set to length, billed with nothing visible [8].
- Temperature is fixed at 1. Any other value returns a 400 error on Chat Completions [8]. Repeat runs will vary. Report run-to-run variance instead of pretending the tool is deterministic. The verifier is deterministic. The model is not.
- Reported speed is a first token in 10.28 seconds at 1M input tokens and 45.00 seconds at 4M [3]. A demo video should cut or speed up the wait and say so.
- Reported scores are 92.6% on RULER at 4M tokens, 84.5% on AA-LCR for multi-document reasoning, 66.4% on DeepSWE for agentic coding, and 52.2% on Fin-RATE for financial workflows [3]. The Fin-RATE score trails the Sonnet 5.5 figure of 64.8 in SubQ's own table [3]. Savant is strong at finding and connecting evidence across a huge input. It is not the strongest model at every task. Context Autopsy's design fits that profile. Savant finds candidate contradictions. Code checks the citations. A human judges the substance.
- Savant accepts text and image input and returns text. It supports file inputs such as PDF and Word documents, function calling, and structured outputs [6].
- Savant 1.4 is in preview [6]. Model behavior may change. Pin the model ID subq-savant-1.4 in the repo and in reported runs, rather than the moving latest alias.

Cost check for the main run. Input of 2,744,164 tokens at $0.10 per million costs $0.274. Output and reasoning tokens add $0.50 per million. Even 100,000 output tokens add only $0.05. A full audit costs well under $0.50 at list price. Put that number next to the token count. It answers Rabbat's cost question before he asks it.

## Scoring Context Autopsy

Scores are my estimates on a 10-point scale, based on the current state described for this check and the upgrades in progress. They are not judge scores. SubQ does not publish a numeric rubric [1][2].

| Criterion | Now | With upgrades landed | Main risk |
|---|---:|---:|---|
| Use of long context | 8 | 9 | A rival saturating 3.5M to 4M tokens with a real task |
| Technical execution | 7 | 8 | One main run, no variance numbers, demo polish |
| Usefulness | 6 | 8 | Exoplanet framing reads as a one-off research stunt |
| Originality | 8 | 9 | Framing it as generic document question answering |

### Use of long context. 8 now, 9 with upgrades

Where we beat the likely field. The task needs the whole corpus. Contradictions hide between files that share no keywords and no query would retrieve together. The run is real work on a real corpus, 363 files and 2,744,164 tokens in one request. The verifier rejected 4 findings, which proves the pipeline checks Savant instead of trusting it.

Where we lose. 2,744,164 tokens is 68.6% of the window. A coding entrant who feeds a 3.8M-token monorepo and ships a working refactor beats us on saturation. A judge can also ask whether retrieval plus a short-context model would find the same 9 contradictions. Right now that question has no measured answer.

Evidence that closes the gap. The ablation, run three ways on the same corpus. Full context in one request. Retrieval chunks into a short-context model. Summaries into a short-context model. Report contradictions found by each arm, with the same verifier. The planted benchmark at 1M and 3M tokens, with recall and false positives at each size. If retrieval finds 2 of 9 and full context finds 9, the long-context score stops being an argument and becomes a measurement.

### Technical execution. 7 now, 8 with upgrades

Where we beat the likely field. The tool is general. One command audits any folder. A sample corpus with planted contradictions lets a judge test it without VULTUR data. The test suite holds 33 tests. The citation verifier is deterministic code, so every finding carries file and line references a judge can open.

Where we lose. One main run at temperature 1 gives no variance estimate. A polished product entry with a hosted demo, accounts, and a clean interface will look more finished. Demo charts are still in progress, and the first 30 seconds of the demo decide how much of the repo a judge reads.

Evidence that closes the gap. Repeat the main run or the planted benchmark at least 3 times and report the spread. Publish a failure table. Missed planted contradictions, rejected citations, and any null-content or length-limit responses, with counts. Ship the demo charts showing tokens, findings, rejections, and cost per run. A judge who can reproduce the sample corpus result in 5 minutes scores execution higher than a judge who only reads claims.

### Usefulness. 6 now, 8 with upgrades

Where we beat the likely field. The problem is real. Long projects accumulate documents that disagree with each other. Research notes, legal files, compliance records, and codebase docs all drift. An audit that costs under $0.50 and runs with one command fits a weekly habit. Applied fixes turn findings into merged corrections, which is the difference between a report and a tool.

Where we lose. The headline corpus is an exoplanet candidate hunt. Most judges will not run that audit themselves. There are no outside users yet, and no second corpus in the current state. A document intelligence rival aimed at contracts or filings starts with a clearer buyer.

Evidence that closes the gap. Run the auditor on one ordinary corpus and show the findings. A public repo's documentation, a set of terms and policies, or a research group's notes all work. State who runs it, how often, and what a finding saves. One applied fix with a before and after diff is worth more than a list of possible users. Keep VULTUR as the proof of scale. Use the second corpus as the proof of use.

### Originality. 8 now, 9 with upgrades

Where we beat the likely field. Most entrants will ask Savant questions about a big pile of text. Context Autopsy asks Savant to find where the pile disagrees with itself, then checks every citation with code and publishes the rejections. The verifier is the original part. It treats the model as an untrusted witness and the corpus as the record.

Where we lose. If the README describes the tool as document intelligence or question answering, the originality disappears into a crowded category. Contradiction finding also appears in SubQ's own list of document intelligence uses [3], so the idea alone is not new. The measured version of it is.

Evidence that closes the gap. Name the mechanism in one plain sentence and repeat it everywhere. Savant reads the whole corpus in one request and proposes contradictions. Deterministic code verifies each citation against file and line. Findings that fail are rejected and counted. Show 2 or 3 rejected examples. Rejections are the part a copycat entry will not have.

## What to finish first

Order matters because Savant is free through 13 December [1] and the deadline is 15 December 23:59 PT [1][2].

1. Ablation against retrieval and summary baselines. This defends the criterion that breaks ties [2].
2. Planted benchmark at 1M and 3M tokens, at least 3 runs each. This defends saturation and execution at the same time.
3. Second corpus run plus one applied fix. This defends usefulness.
4. Demo charts and a short demo video. Numbers in the first frame. Token count, files, findings, rejections, cost.
5. README and X post with the same first line. 363 files, 2,744,164 tokens, one request, 9 verified contradictions, 4 rejected citations, under $0.50 at list price.
6. Re-check #BuiltWithSavant on X on 13, 14, and 15 December. Adjust the post if a rival claims the same ground first.

## Sources

[1] The Contextmaxxing Competition, SubQ. https://subq.ai/contextmax

[2] Official Rules: The Contextmaxxing Competition, SubQ. https://subq.ai/contextmax/rules

[3] Introducing SubQ Savant, an Ultra-Long Context Reasoning Model, SubQ, 2 December 2026. https://subq.ai/introducing-subq-savant

[4] Subquadratic releases Savant AI model to bring low-cost, ultra-long-context reasoning to agents, SiliconANGLE, 2 December 2026. https://siliconangle.com/2026/12/02/subquadratic-releases-savant-ai-model-to-bring-low-cost-ultra-long-context-reasoning-to-agents/

[5] SubQ-1.1-Small Technical Report, Ramirez, Whedon, Vayani, and Vo, SubQ. https://subq.ai/docs/subq-1-1-small-model-card.pdf

[6] FAQ, SubQ API docs. https://docs.subq.ai/using-the-api/faq/

[7] Introducing Richard Rabbat, Chief Product Officer, SubQ. https://subq.ai/introducing-richard-rabbat

[8] Chat Completions API, SubQ API docs. https://docs.subq.ai/endpoints/chat-completions-api/
