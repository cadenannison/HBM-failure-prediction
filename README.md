# PANIC: HBM failure prediction

**PANIC** (Predictive Anomaly Notification for Interposer Components) is an early-warning system for high-bandwidth memory (HBM) failures in AI accelerator fleets. Its purpose is to identify components at risk before an uncorrectable error interrupts a training job, giving operators time to respond.

Built for BYU CS 401R, Fall 2026 by RJ Gammoh, Tom Esplin, Caden Annison, and Joe Gerard.

## Explore the project

- [Abstract](abstract.md)
- [Design document](docs/design-document.md)
- [Live demo](https://panic-kappa.vercel.app/) — sign in with `give-us-100-percent-dr-t`.
- [Project slide deck](docs/deliverables/PANIC_Presentation.pdf) ([Google Slides](https://docs.google.com/presentation/d/1xM-EsMViAZMKFt2WHN2yqwXHJ81HBHoR-Ut1YGrP-xo/edit?slide=id.h69ac0e9aff88bc21_0_3#slide=id.h69ac0e9aff88bc21_0_3))
- [Demo script](docs/deliverables/demo-script.md)
- [Demo video](https://drive.google.com/file/d/1GaamJooWJydZ-TbzLihbs_1L_KATh2nP/view?usp=sharing)
- [Architecture](docs/architecture.md) · [Evaluation](docs/evaluation.md) · [Cost and projected value](docs/cost.md) · [Evidence](docs/evidence/)

In the demo, select a server and a component type, choose **Inject failure**, then use **Step +1h** or a playback speed to advance the scenario. Watch the model score and threshold; a bank alert can present an approval decision. The replay uses synthetic snapshots, and availability of live scoring and action workflows depends on the deployed AWS configuration. See [app/README.md](app/README.md) for details.

## How it works

1. A simulated fleet replays HBM error histories from the [Calchas dataset](https://github.com/wrl297/Calchas). A data pipeline validates telemetry and stores features.
2. Row, column, and bank models score components for failure risk. Models are evaluated and registered through a gated training pipeline; the server model did not pass its gate.
3. Alerts enter an AWS Step Functions workflow. Row and column actions are recorded automatically; bank actions wait for an operator decision. These records represent intended actions: the system does not control physical hardware.
4. Monitoring tracks data quality, drift, and prediction quality, with alarms and an operator dashboard.

![PANIC architecture](docs/architecture.png)

## Repository map

| Directory | Contents |
| --- | --- |
| `app/` | Flask demo, browser assets, and Streamlit operator dashboard. |
| `glue/` | Telemetry validation and ingestion job. |
| `lambdas/` | AWS functions for simulation, scoring, prediction, monitoring, and decisions. |
| `ml/` | Data preparation, model training, evaluation, tracking, and pipeline definitions. |
| `monitoring/` | Evidently drift reporting. |
| `reliability/` | Model approval, promotion, and service-level reporting tools. |
| `sim/` | Fleet telemetry simulator. |
| `statemachine/` | Hourly processing and alert-action workflow definitions. |
| `infra/` | Terraform infrastructure, IAM policies, AWS configuration, and operating scripts. |
| `tests/` | Local tests and model quality gates. |
| `scripts/` | Project checks, verification, and team coordination tooling. |
| `docs/` | Architecture, evaluation, operations, security, cost, decisions, and evidence. |
| `screenshots/` | Placeholder for project and demo screenshots. |
| `sources/` | Project documents, data, research, diagrams, and explainers. |
| `coord/` | Team work claims, hand-backs, and templates. |

The `sources/` directory contains:

| Directory | Contents |
| --- | --- |
| `sources/01-final-project/` | Project charter, plans, team roles, feedback, and decisions. |
| `sources/02-dataset/` | Calchas dataset, data notes, and exploratory baseline. |
| `sources/03-research/` | Prior work, dataset research, and economic context. |
| `sources/04-diagrams/` | Project diagrams and their HTML sources. |
| `sources/05-explainers/` | Plain-language project story and AWS service reference. |

## Run locally

With Python 3.12, install the development requirements and run the repository checks:

```sh
python -m pip install -r requirements-dev.txt
python scripts/check.py
```

To start the demo app locally:

```sh
python -m pip install -r app/requirements.txt
python -m flask --app app/app.py run --port 5050
```

Open `http://127.0.0.1:5050`. Live predictions require the configured AWS API; see [app/README.md](app/README.md). AWS deployment instructions are in [infra/terraform/README.md](infra/terraform/README.md), and testing details are in [docs/testing-guide.md](docs/testing-guide.md).

## Data

The project uses the Calchas HBM error dataset from Wu et al., “Removing Obstacles before Breaking Through the Memory Wall: A Close Look at HBM Errors in the Field,” USENIX ATC 2024. The source repository does not state a license; the data is used here for coursework.
