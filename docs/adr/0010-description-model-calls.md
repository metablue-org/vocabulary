# 10. Descriptions are written by a script here, through OpenRouter's batch service

Date: 2026-12-12
Status: Proposed

## Context

ADR 0002 plans a short description for each LCSH and LCGFT heading, written by a small AI model from LC's own notes, alternate wordings and related headings, and always labeled as generated. It planned to call the model through another MetaBlue project's connection. ADR 0003 moved this database into its own repository, which can't depend on that project. Its decision 5 left the question open: "When description work starts, a new ADR chooses between a small gateway here and a gateway package that MetaBlue projects share." This record settles it, for issue VOC #9.

**The job is unlike live model use.** It runs rarely, in bulk and offline, and nothing waits on its answers. Its input is LC's public headings and notes, never anything about an item or a library.

**How big it is** (counted on the 2026-12-03 snapshot, current headings only):

| Headings | Count | LC text sent per heading (characters) |
|---|---|---|
| LCSH and LCGFT single headings | 270,941 | average 69, half have 47 or fewer |
| LCSH subdivisions (such as "History") | 3,804 | average 184 |
| LCSH pre-combined headings (such as "Music--History and criticism") | 195,794 | average 93 |

The text counted is the heading, its notes, up to 15 alternate wordings and up to 10 links of each kind (broader, narrower, related).

**23,979 single LCSH headings have nothing to go on**: no notes, no alternate wordings and no links. ADR 0002 already says such headings are marked "thin" rather than described from the model's general knowledge. Code can do that without calling a model at all.

Whether pre-combined headings get descriptions is left to the sample test (VOC #10).

**What the project already promises:**
- The package uses Python's standard library only (ADR 0003).
- Anyone can rebuild everything from the public repository.
- Model input from LC is treated as data, not instructions (ADR 0002).
- Every model call records its model, tokens and cost.

**Outside facts** (checked 2026-12-12):
- **OpenRouter's batch service** was [announced on 2026-09-22](https://openrouter.ai/blog/announcements/batch-api). Its [documentation](https://openrouter.ai/docs/guides/features/batch-api) says:
  - it is "typically 50% of the sync per-token price", with each model's page showing its batch price;
  - its examples use Claude Haiku 5.5, and it accepts requests in Anthropic's own message format;
  - most providers finish within 24 hours, and one batch can be up to 200 MB;
  - "Batch keeps data for 30 days, so it cannot run when your privacy settings require ZDR [zero data retention]";
  - stored requests and results are deleted after 30 days, or sooner if the batch is deleted;
  - it refuses a batch whose estimated cost is more than the account's balance;
  - it doesn't say whether prompt caching works inside a batch.
- **[Anthropic's own batch service](https://platform.claude.com/docs/en/build-with-claude/batch-processing.md)** is also half price, and documents caching inside batches. It needs a separate Anthropic account with prepaid credits.
- **Claude Haiku 5.5** costs $0.10 per million tokens read and $0.50 per million written ([Anthropic pricing](https://platform.claude.com/docs/en/about-claude/pricing.md)), the same rates recorded on earlier calls made through OpenRouter. A token is about four characters of English.

## Options considered

**Where the code lives**

| Option | For | Against |
|---|---|---|
| **A script in this repository, kept out of the installed package** | Anyone can rerun it from the public repo; the package still never calls a model; small | Its cost log is its own, not shared with other projects |
| A shared MetaBlue model package, used by every project | One place for model settings and cost tracking | A new repository, and reworking code elsewhere, for one offline job shaped differently from live calls |
| Write the descriptions in another MetaBlue project and copy the file here | No new code here | Nobody could reproduce them from this repository |

**Which service**

| Option | Estimated full run | For | Against |
|---|---|---|---|
| **OpenRouter's batch service** | about $8–15 | Matt's existing account and credits; Python's own web tools are enough, so no new software | New (September 2026); caching inside batches isn't documented |
| Anthropic's batch service | about $8–15 | Caching inside batches is documented | A new account, prepaid credits and the `anthropic` package |
| OpenRouter's regular service (no batch) | about $17–30 | Nothing new at all; answers come back at once | Twice the price |

**How the estimates were worked out.** The range runs from single headings and subdivisions only, less the thin ones (250,766), to all of them, including pre-combined (446,560). It assumes:
- about 100 tokens of LC text and labels per heading;
- about 100 tokens written per description;
- one set of instructions (about 1,500 tokens) shared by 20 headings in each request;
- half price for batch.

Writing the descriptions is about three quarters of the cost, so caching barely matters when headings are grouped. Sent one heading per request with no caching, the batch estimate rises to about $26–47, because the instructions are paid for every time. The sample test replaces these assumptions with real token counts.

## Decision

1. **A script in this repository writes the descriptions.** It lives in its own folder, outside the installed package, like the experiments. The package only reads the descriptions file it produces, so the package itself never calls a model and still needs nothing beyond Python.
2. **It uses OpenRouter's batch service and Python's own web tools.** Nothing new is installed.
   - The model is set in a settings file, never in the code.
   - The key is read from the environment and never saved in the repository.
   - The model's extended reasoning is turned off, and the length of each answer is capped.
3. **Each request carries a group of headings, each with its own id.**
   - Code checks that every id comes back exactly once. Anything missing, extra or unreadable is dropped and sent again on its own.
   - The sample test compares groups with one heading per request, for quality and cost, and settles the group size.
4. **Code, not the model, marks headings with nothing to go on as thin.** They're never sent.
5. **Every batch is logged and capped.**
   - The script records the model, prompt version, tokens, cost and time for each batch.
   - Before sending anything, it prints an estimate and stops if that's over the cap in its settings.
   - The cap for the full run is set from the sample's real costs, with Matt's OK.
6. **A narrow exception to zero data retention.** The input is only LC's public headings and notes, so OpenRouter keeping it for 30 days is acceptable. Nothing about an item, a book or a library ever goes through this script. If Matt's OpenRouter privacy setting blocks batch jobs, the sample run shows it, and any change to that setting is his call.
7. **The output is a descriptions file** keyed by each heading's identifier. Each description carries the model, the prompt version, the date and any "thin" mark. The build adds it to a snapshot.
8. **The sample (VOC #10) uses this script and prompt**, not a Claude Code session as ADR 0002 planned. A few hundred headings cost a few cents, and the sample then measures the real thing.
9. **Tests use recorded replies.** They never call OpenRouter.

## Consequences

- Description work needs no new software, no new account and no new key on this computer. Matt's OpenRouter balance must cover each batch's estimate before OpenRouter accepts it: cents for the sample, and about $8–15 for the full run.
- This project keeps a small cost log of its own. If a third MetaBlue project needs model calls, a shared package is worth another look.
- OpenRouter's batch service is new, so the sample also checks:
  - that it accepts Haiku 5.5 at the batch price;
  - that answers come back complete;
  - whether caching helps.

  If it falls short, Anthropic's batch service is the fallback, and switching needs a short update to this record.
- Publishing the descriptions file with a release, so other libraries don't each pay to write them, becomes easy. That's a separate decision for after the full run.
- This record replaces the parts of ADR 0002 that send the calls through another project's connection and Anthropic's batch service. It also replaces the plan to write the sample in a Claude Code session. Everything else in ADR 0002's description design stands.
