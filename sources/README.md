# PANIC sources

Background files for the PANIC final project (BYU CS 401R, Fall 2026): planning docs, the dataset, research notes and diagrams.

**Start here:** `01-final-project/project-overview.md`.

## 01-final-project: PANIC

| File | What |
|---|---|
| `Group Project Charter.docx` | The team's charter (original, moved here) |
| `Group Project Charter.pdf` | Rendered copy |
| `group-project-charter.md` + `charter-media/` | Charter text and its two images |
| `charter-review.md` | Gaps vs. the assignment, fixes, and a ready-to-paste architecture description |
| `project-overview.md` | Name, pitch, two-sentence description, action tiers, rollout, topic submission |
| `team-and-roles.md` | Teammate 1 to 4 → names, responsibilities, handoffs, working agreement |
| `professor-feedback.md` | Dr. T's feedback (verbatim) and our answers |
| `decisions-log.md` | What we decided and why |
| `docs/proposal.md` | Export of the Proposal doc |
| `docs/build-plan.md` | Export of the Build Plan doc |
| `docs/team-plan.md` | Export of the Team Plan doc |
| `docs/iam-access-plan.md` | Who gets which AWS access, and how |
| `docs/team-aws-onboarding.md` | How teammates sign in to the AWS account |

Live versions of the docs: [Proposal](https://claude.ai/artifact/GgGmF9MPvpHVt8BfD95xmz) · [Build Plan](https://claude.ai/artifact/1bCGiiwsvCKxcr49jcviTC) · [Team Plan](https://claude.ai/artifact/KDFMDKHxjEhqixLtfGbZ5k). Earlier pages: [timeline](https://claude.ai/artifact/2s1PrcpJrLftT4mDpAexpR) · [recipe](https://claude.ai/artifact/MBo3ef6dnFqg94CyXSQ1mK).

## 02-dataset: Calchas

- Original repo: https://github.com/wrl297/Calchas (commit 9d3955c)
- `calchas-data/`: the dataset, copied exactly from that commit: `raw_data/dataset(opensource).csv` (20,391 events) and `processed_data/` (row, column, bank, server tables)
- `calchas-data-notes.md`: columns, counts, labels, catches, benchmarks
- `baseline.py`: quick random-forest baseline (`python baseline.py "calchas-data/processed_data"`)

## 03-research

- `prior-work-and-datasets.md`: who has done this, which other datasets exist and why we didn't use them
- `economics-and-scale.md`: early crash-cost math and HBM stack counts per fleet (current numbers are in `docs/cost.md` and `docs/value-scorecard.md`)

## 04-diagrams

- `hbm-early-warning-architecture.png`: PANIC architecture (charter image)
- `hbm-early-warning-gantt.png`: Gantt chart, Nov 20 to Dec 17 (fixed "Fleet simulator" typo)
- `hbm-early-warning-recipe.png`, `hbm-recipe-simple.png`, `hbm-recipe-rubric.png`, `hbm-build-recipe.png`: earlier recipe pictures
- `html-sources/`: the HTML each picture was rendered from, plus the earlier plan and recipe pages

## 05-explainers

- `panic-story.md`: the whole system as a story, plain words, with who builds what
- `aws-tools-cheat-sheet.md`: every AWS tool, what it does, who owns it, and which are new beyond the labs
