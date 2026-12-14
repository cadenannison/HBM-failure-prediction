# README and architecture diagram

Branch: rj/readme-architecture · Agent: claude · Stage: docs · Issue: (none)

## Changed

- `README.md`: was only a title. Now it covers what PANIC is, the v1 results, how it works, where each course requirement lives, a repository map, how to run it (laptop, LocalStack, demo app, AWS), the team and the dataset credit.
- `docs/architecture.md` (new):
  - how the system works: the hourly run step by step, the action workflow, and how a model gets to production;
  - how people use it, how we watch it, and the security choices;
  - why it is built this way, a summary of the scaling projection, and where each piece lives (service, name, code, Terraform module).
- `docs/architecture.svg` (new): the architecture diagram of the system as built, in five zones: build and release, train and register, the hourly run, act and serve, watch and govern. This is the source.
- `docs/architecture.png` (new): the same diagram at 2880 x 1620, for the README and the slides.

Every name, number and link was checked against the code, Terraform, `docs/evidence/` and the existing docs. The numbers (results, cost, scale) are quoted from `docs/evaluation.md`, `docs/cost.md` and `docs/scaling.md`. No new claims were added.

## Claim

- Claim file: `coord/claims/rj--readme-architecture.md`, written by the agent, tests mode `new-only`. Paths added later: none.

## Touched other lanes

- `README.md`: shared (Team).

## Checks

`python scripts/check.py` in a fresh environment built only from `requirements-dev.txt`, as CI runs it. Every relative link and anchor in the two Markdown files resolves.

## Decisions

- The SVG is the diagram's source, not Mermaid: the picture is also a slide, and Mermaid's automatic layout of about 40 boxes is hard to read. `docs/scaling.md` keeps its Mermaid diagram of the at-scale design.

## Not checked

- How GitHub renders the README. Check it after the push.

## Optional requests

- none

## Hand-test

1. Open the repository page on GitHub. The README shows the diagram and the results table.
2. Open `docs/architecture.md`. The diagram renders, and every link opens.
