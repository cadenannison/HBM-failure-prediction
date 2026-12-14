# How good are the models, honestly?

**Bottom line.** Scored the way a live fleet would see them (whole failure episodes held out, every healthy part
kept), PANIC's v4 models catch about **60% of row and column failures** with **1 in 5 alerts real**, and about
**35% of bank failures** with **1 in 4 real**. Server failures cannot be predicted from these features by any method
we tried, so that model is blocked from deployment. The Calchas paper's higher numbers (F1 0.78 / 0.79 / 0.70 / 0.42)
are real, but they come from a test set thinned to 20 healthy parts per failure. Our own first models (v3) looked
better than the paper, but that came from a leak we found and fixed. Everything here is reproduced by
`ml/evaluation_study.py`.

## Two ways a score can look better than it will be

1. **A thinned test set.** The paper's code keeps only 20 healthy rows for every failing row (`down_sample=20` in
   `Calchas/Experiments/Prediction_performance.py`) and then splits that table, so its tests have 1 failure per 20
   healthy parts. A real fleet has 1 per 87 to 673, depending on the level and the stretch of data. With rarer
   failures, the same model raises more false alarms per real one, so precision falls.
2. **Leaking failure episodes.** The rows in the Calchas tables are ordered by component and hour. Neighbouring rows
   are the same part an hour apart: temperature, power and error counts correlate 0.97 to 0.99 with the previous row,
   and failures come in runs (72 failure episodes at the row level, 158 column, 181 bank, 451 server). A random split
   puts some hours of a failure in training and other hours of the same failure in the test.

## 1. The paper reproduces, on its own terms

| Level | Paper reports | Paper's method, its own test (1:20) | Same method, real ratio |
|---|---|---|---|
| Row | 0.78 | 0.74 | 0.23 (precision 0.14, 1 failure per 244 healthy) |
| Column | 0.79 | 0.70 | 0.26 (precision 0.15, 1 failure per 135 healthy) |
| Bank | 0.70 | 0.58 | 0.27 (precision 0.16, 1 failure per 87 healthy) |
| Server | 0.42 | 0.35 | 0.09 (precision 0.05, 1 failure per 122 healthy) |

F1, averaged over 5 seeds. One run of the paper's exact script gave 0.74 / 0.80 / 0.66 / 0.43, within seed noise of
what it reports. The method is sound; the test conditions flatter it. Scored on every test row, precision drops to
5 to 16%.

## 2. Our v3 models leaked

Share of test failures that had a failing neighbour row (the same episode) in the training data:

| Level | Random split (v3) | File order (the paper's split) | Episode-safe (v4) |
|---|---|---|---|
| Row | 84% | 0% | 0% |
| Column | 55% | 0% | 0% |
| Bank | 64% | 0% | 0% |
| Server | 16% | 0% | 0% |

v3 kept exact duplicate rows on one side of the split, which is why we believed it was safe. It did not keep
episodes together. That is where v3's row F1 of 0.81 came from.

## 3. Equal terms: every model, every split, real ratio

F1 (precision / recall), averaged over 5 seeds, scored on every test row:

| Level | Split | Paper's method | v3 | v4 |
|---|---|---|---|---|
| Row | file order (paper's) | 0.23 (0.14 / 0.87) | 0.20 (0.11 / 0.90) | **0.69 (0.69 / 0.75)** |
| Row | episode-safe (v4's) | 0.26 (0.16 / 0.77) | 0.25 (0.19 / 0.48) | **0.29 (0.20 / 0.59)** |
| Row | random (v3's, leaks) | 0.48 (0.34 / 0.86) | 0.81 (0.88 / 0.76) | 0.48 (0.36 / 0.78) |
| Column | file order (paper's) | 0.26 (0.15 / 0.98) | 0.22 (0.15 / 0.38) | **0.29 (0.17 / 0.86)** |
| Column | episode-safe (v4's) | 0.22 (0.12 / 0.90) | 0.29 (0.27 / 0.38) | 0.28 (0.24 / 0.61) |
| Column | random (v3's, leaks) | 0.33 (0.20 / 0.92) | 0.43 (0.52 / 0.46) | 0.38 (0.27 / 0.71) |
| Bank | file order (paper's) | 0.27 (0.16 / 0.85) | 0.27 (0.21 / 0.36) | **0.42 (0.49 / 0.37)** |
| Bank | episode-safe (v4's) | 0.27 (0.16 / 0.90) | 0.30 (0.26 / 0.41) | 0.26 (0.26 / 0.35) |
| Bank | random (v3's, leaks) | 0.36 (0.23 / 0.91) | 0.53 (0.61 / 0.52) | 0.41 (0.41 / 0.52) |
| Server | file order (paper's) | 0.09 (0.05 / 0.57) | 0.10 (0.06 / 0.46) | 0.09 (0.05 / 0.51) |
| Server | episode-safe (v4's) | 0.08 (0.04 / 0.52) | 0.09 (0.05 / 0.33) | 0.08 (0.04 / 0.42) |
| Server | random (v3's, leaks) | 0.07 (0.04 / 0.53) | 0.05 (0.07 / 0.21) | 0.06 (0.03 / 0.35) |

How to read it:
- On the leak-free splits, v4 is clearly best on the paper's own split (row 0.69, bank 0.42) and about even with
  the others on the stricter episode-safe split, where it wins on precision rather than F1. Precision is what the
  action policy runs on.
- The paper's method keeps very high recall everywhere, but at 5 to 16% precision: most of its alarms would be false.
- The random-split row shows the leak: v3 looks best there and only there.
- No method predicts server failures (F1 under 0.10 everywhere). The registry gate blocks that model.

## 4. What v4 is, and what it promises

Recipe (`ml/train.py`):
- **Episode-safe split.** 50 contiguous stretches of the file; 30% held out for test.
- **Shallow, regularized XGBoost.** Depth 3, minimum child weight 10, L2 penalty 5, with **monotone constraints**:
  more errors can never lower the risk score. That is a rule from the domain, and it generalizes better.
- **Thresholds from the action policy, not from F1.** Catch as many failures as possible while at least 1 in 10
  alerts is real for rows and columns (cheap, automatic actions) and 1 in 5 for banks (a person approves each one).
  The threshold is picked on 4-fold cross-validated predictions, aiming at twice the promise, because precision on
  unseen failure episodes comes out lower than on the ones a model was tuned on. With that margin the promise held
  in about 80% of seeds. The 1-in-10 floor is also the economic breakeven (see [cost.md](cost.md)).
- **Registry gate: lift at least 10x.** Lift is average precision divided by the failure rate: how much better than
  chance the model puts real failures at the top of the list. It does not depend on a threshold, so it stays stable
  with few failure episodes.

Registered as version 4 (SageMaker pipeline, Dec 2):

| Level | Lift | Precision (promise) | Recall | Threshold |
|---|---|---|---|---|
| Row | 167x | 26% (at least 10%) | 64% | 0.96 |
| Column | 126x | 14% (at least 10%) | 70% | 0.95 |
| Bank | 78x | 33% (at least 20%) | 39% | 0.98 |
| Server | about 5x | 4% | 43% | blocked by the gate |

These are one held-out split (seed 0). The averages in section 3 are the better guide to what to expect.

## 5. Live results, and why they need care

The hourly fleet replays the stretches v4 never trained on, one row per component per hour, so live grading is a fair
test **for v4**. It is not fair for v3: v3 trained on a random 70% of all rows, including most of these stretches, so
v3's live numbers are inflated by the same leak. While v4 runs in shadow beside v3, the comparison checks how each
behaves in operation (alert volume, latency, errors, warning lead time). The quality comparison is the offline one
above.

The monitor also measures **early warning**: for each failure onset, whether the part was flagged in the 24 hours
before, and how many hours ahead.

## 6. Leak audit of v1 in the host account (Dec 13)

The first training run in account 701145280839 (pipeline execution `mh14t1hpsks5`, commit `55e5cd2`) registered
row, column and bank version 1 with exactly the Dec 2 numbers in section 4 (lift 167x / 126x / 78x): same recipe,
same split, same seed. `python ml/leak_audit.py` checks that split independently, on the same data
([evidence](evidence/final-leak-audit.txt)):

| Check | Row | Column | Bank |
|---|---|---|---|
| Failure episodes split across train and test (v3's leak) | 0 of 72 | 0 of 158 | 0 of 181 |
| Test failures with a training failure within 24 rows | 0 of 28 | 0 of 37 | 0 of 66 |
| Lift with training labels shuffled (chance is 1) | 0.6 | 1.4 | 0.9 |
| Lift on 5 other episode-safe splits | 28 to 173 | 38 to 94 | 17 to 38 |
| Lift on test rows with no identical row in training | 109 | 64 | 59 |
| Recall on those rows, at the alert threshold | 25% (8 failures) | 9% (11) | 5% (21) |

What it means:
- **The test set is unseen.** No failure is on both sides of the split, and a model trained on shuffled labels is no
  better than chance, so the scores come from real signal, not from the pipeline.
- **Seed 0 is a favourable split for column and bank.** Quote the range: lift 17x to 177x depending on the split,
  every split above the 10x gate.
- **Recall comes mostly from recurring error patterns.** About 28% of test rows have an identical feature row in
  training: coarse rows such as one past uncorrectable error with power and temperature at 1.0, which recur across
  many parts and are mostly healthy. They are the same pattern, not the same event. On test rows with no such twin
  the model still ranks failures far above chance, but few of them cross the alert threshold. PANIC is strongest at
  "this part already had an uncorrectable error and is likely to fail again"; failures with a new pattern are mostly
  missed.

Run locally the row lift is 177x rather than SageMaker's 167x: the same split, a slightly different XGBoost build.

## Limitations

- **Few failure episodes**, so wide error bars: ±0.1 to ±0.25 F1 between seeds at the row level. We report averages
  over seeds and say so.
- **HBM2 data, HBM3 targets.** Calchas comes from HBM2 on AI accelerators. A real deployment retrains on the target
  fleet's own logs and goes through shadow before it acts.
- **The features are the paper's** (one-day observation window, one-hour prediction window). Hourly scoring can
  only warn ahead of the labelled hour; longer lead time would need new labels.
- **"File order is component then time"** is inferred from the data (neighbour correlations of 0.97 to 0.99 and runs
  of failures). The processed tables have no timestamps or IDs.

## Reproduce

```
python ml/evaluation_study.py --seeds 5 --out build/evaluation_study.json   # every table above, a few minutes
python ml/leak_audit.py --out docs/evidence/final-leak-audit.txt              # section 6, about a minute
python ml/train.py --level row --train-dir sources/03-dataset/calchas-data/processed_data --model-dir build/m --output-dir build/o
```
