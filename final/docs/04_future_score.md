# Technical appendix · Step 4 · Future score

Code: `src/04_future_score.py` · Parameters: `config/sector.yaml` (section `future_score`) · Input: `data/families.csv` (Step 0), `outputs/tables/present_scores.csv` (Step 3, the firms to score), `outputs/tables/firm_map.csv`, PATSTAT on TIP · Output: `outputs/tables/future_scores*.csv`, `outputs/figures/step4_backtest.png`

## What it does

The future score ranks firms by how strong their technology is likely to be tomorrow. It is the x-axis of the Magic Quadrant ("completeness of vision"). The present score (Step 3) uses what has already happened to a patent: citations, grants, countries. Recent filings have none of these yet, so the future score uses only **signals visible on the day a family is published**. Its weights are **learned from the past**: which of these signals did predict, years later, the citations, grants and countries that make up the present score?

1. **Data.** For the families of the sector, the script queries PATSTAT for:
   - the applications (`tls201`), their CPC codes (`tls224`) and their applicants (`tls206`, `tls207`);
   - the **backward** citations, per citing publication and with its date (`tls211` → `tls212`), mapped to the cited families, and the CPC subclasses of the cited families;
   - the **forward** citations (`tls228`), dated by the citing family's first publication. These are used only as outcomes in the back-test;
   - the English abstracts (`tls203`).
2. **Seven ingredients per family** (next section). Each is computed **only from the data published up to the cutoff** (`as_of`): the classification codes known by then (IPC codes that each office gave its own application, dated by that application's publication: `cpc_dating: ipc_own_office`), the citations made by publications dated by then (`tls211` → `tls212`), and the abstract of the earliest application published by then. `tls228` (family citations) has no dates, so it is used only for the forward citations, an outcome.
3. **Back-test and weights.** Every family first published in a year T from 2014 to 2020 is scored as if we stood at the end of T. Its outcomes over the next 5 years are then measured. The weights are learned on T ≤ 2017 and judged on T = 2018–2020 only (see below).
4. **Family score.** Each ingredient becomes a percentile among the families scored together (0–1). The family score is the weighted mean of the percentiles the family has. A family without an English abstract is scored on the other ingredients.
5. **Firm score** = (1 − w) × quality + w × 100 × momentum, with w = `momentum_weight` = **0**: the back-test showed that momentum *anti*-predicts a firm's later filings (below), so it is reported in the table but not scored.
   - **Quality**: the mean family score of the firm's recent families (first published in the last 2 years). 100 = the average recent family. It is shrunk towards 100, `(n × raw + k × 100)/(n + k)` with `k = shrinkage`, so a firm with 2 lucky families cannot top the ranking.
   - **Momentum** (reported, weight 0): the firm's recent filing rate against the rate expected from its own previous 4 years, grown at the sector's pace: `(r + 0.5)/(p × g + 0.5)`. Here `r` and `p` are families per year, and `g` is the sector's growth between the two windows. 1 means the firm keeps pace with the sector. 0 means **no recent family**: the firm has stopped filing in the sector. Newcomers are capped at 3.
   - A firm with no recent family has no evidence of vision: it is placed `inactive_gap` (5) points below the lowest active firm of the sector and flagged `active = False`.
6. **Who is scored.** The quadrant's firm list, `config/firms_to_score.csv`, which Step 3 reads too. It holds the Step 3 incumbents still filing, the three largest that stopped filing, and the 5 best-scored Visionaries of the first full run. Newcomers with no family in Step 3's window (2010–2019) get no present score from Step 3: Step 5 places them at the bottom of the present axis. A second table scores **every firm** with at least `min_recent_families` recent families. Firms outside the Step 3 shortlist with a high future score are candidate **Visionaries**: young or small firms that the present score cannot see (client question 3).
7. **Robustness.** The shortlist ranking is recomputed under other choices and compared with ours (Spearman): without each ingredient, with equal weights, with momentum weighted 0.3 and 0.5, and without shrinkage.

## The seven ingredients

| Ingredient | What it captures | How it is computed (per family) | Source |
|---|---|---|---|
| Originality | the invention draws on many fields | 1 − Σ s² over the CPC subclasses of the cited families, × N/(N−1) for N cited families. Each cited family weighs 1, split evenly over its subclasses. Y tags excluded. Fewer than `min_cited` cited families: missing | Trajtenberg, Henderson & Jaffe (1997); correction from Hall, Jaffe & Trajtenberg (2001) |
| Recombination | the invention combines technologies in a new way | the **share** of its pairs of CPC groups that no sector family with an earlier priority year had. Families of the same year do not count as earlier. A family with one group: 0 | Fleming (2001); Verhoeven, Bakker & Veugelers (2016) |
| Hot subfield | the invention is filed where the sector is accelerating | per CPC group: log((n_recent + 1)/(n_before + 1)) over the last `hot_window` **complete** priority years vs the `hot_window` years before, minus the same growth for the whole sector. The family takes its hottest group | course construct (tutorial of 9 Nov) |
| Text novelty | the abstract says something the sector has not said before | 1 − mean cosine similarity to the `text_top_k` most similar sector abstracts with priority in the `text_lookback` years before. TF-IDF is fitted on the abstracts known at the cutoff | backward half of Kelly, Papanikolaou, Seru & Taddy (2021) |
| Family size | the applicant pays to protect it in many markets | distinct national offices where the family is already published | Harhoff, Scherer & Vopel (2003) |
| CPC groups | technological scope | number of CPC groups of the family | Lerner (1994) uses subclasses as a scope proxy |
| Backward citations | the invention was searched against much prior art | number of families it cites | Harhoff, Scherer & Vopel (2003): references to patent literature correlate with value |

**Why the share of new pairs, not the count?** A family with 10 groups has 45 pairs and a family with 3 has 3, so the count of new pairs mostly measures scope. In the first run, the count correlated 0.27 with later citations, while the number of CPC groups alone correlated 0.32. The share isolates novelty, and scope gets its own ingredient.

**Why family size, CPC groups and backward citations as ingredients, when they are also baselines?** All three are known on the day of publication, and the kickoff allows us to "combine, improve or replace" the ingredients. The claim we test is that the **combination beats each single indicator of the literature**. The baselines stay in the back-test as single predictors for that comparison.

**Why not generality?** Generality (Trajtenberg et al., 1997) needs forward citations, which recent families do not have yet. The same goes for the forward half of Kelly et al. (similarity to later patents). Both information sources serve instead as **outcomes** of the back-test.

## Back-test and learned weights

1. **Each family scored at its own publication year.** For T = 2014 … 2020, the families first published in T are scored with the families published up to T only. Hot subfields use the priority years complete at T (up to T − `completeness_lag`).
2. **Outcomes over T+1..T+5**, chosen to mirror the present score of Step 3:
   - **forward citations**: distinct citing families published in T+1..T+5 (influence);
   - **new offices**: offices where the family is published by T+5 but was not by T (globalization);
   - **granted**: at least one national application granted (success).
   - Per firm: its **later families** in the sector (T+1..T+5) and the mean forward citations of its families.
3. **Within-year ranks.** Every predictor and outcome is turned into a percentile within its publication year before pooling. Without this, a year with more citations would look like signal.
4. **Weights learned on T ≤ 2017 only.** The target is the mean of the three outcome percentiles. The weights come from non-negative least squares of that target on the seven ingredient percentiles, then are normalised to sum to 1. An ingredient that does not help gets 0. A negative weight ("novel is bad") would be hard to defend to a client.
5. **Judged on T = 2018–2020 only**, years the weights never saw. For each predictor (the future score, each ingredient, the baselines family size, CPC groups and backward citations, and at firm level volume) the script reports:
   - the Spearman correlation with each outcome and its 95% bootstrap interval;
   - the **interval of the difference ours − baseline**: entirely above 0 means we beat that baseline;
   - the **top-10% lift**: the mean outcome of the 10% best-scored families ÷ the mean outcome.

### What the first run showed (equal weights, single freeze year 2015)

| Predictor | ρ with forward citations |
|---|---|
| Future score (equal weights) | 0.02 |
| CPC groups (baseline) | 0.32 |
| Recombination, count of new pairs | 0.27 |
| Family size (baseline) | 0.24 |
| Hot subfield | −0.17 |
| Text novelty | −0.13 |

179 families. Equal weights let two ingredients with negative signal cancel the useful ones, and one freeze year gave too few families to tell signal from noise. This run motivated the three changes: learned weights, the rolling back-test with held-out years, and the share instead of the count.

### What the second run showed (learned weights, rolling back-test, test years 2018–2020)

- **Weights learned on 2014–2017 (433 families).** CPC groups 0.66, recombination 0.13, family size 0.11, originality 0.10, hot subfield 0, text novelty 0. The two "novelty" signals had negative correlations with the outcomes already on the tuning years: in this sector, entering fast-growing CPC groups and unusual wording do not predict later citations, grants or new offices.
- **Families (713).** The future score correlates 0.13 with forward citations, 0.10 with grant and 0.42 with new offices. Top-10% lift: 1.28 and 5.2. It does **not** beat the best single baseline: CPC groups on citations (difference [−0.04, −0.01]); backward citations on new offices (ns) and grant (0.29; difference [−0.28, −0.11]). Backward citations was not yet an ingredient, so it has been added.
- **Firms (51 firm-years).** Momentum correlated **−0.39** with the firm's later filings, while volume correlated +0.54. Firms with a burst of filings, mostly small newcomers at the cap, file less afterwards: regression to the mean. Momentum was dominating today's ranking (without it, Spearman 0.15 with ours), so its weight was set to 0.

### Final run · FROZEN (all inputs dated; codes = IPC from each application's own office)

The classification dating (`ipc_own_office`) was chosen **before** seeing its results, as the only option both complete and leak-free, and Step 4 was frozen on whatever it gave. Checks: 93% of IPC codes were given by the application's own office; 91–99% of the back-test families have at least one visible code at T in every year.

- **Weights learned on 2014–2017 (433 families):** family size 0.38, backward citations 0.26, originality 0.23, recombination 0.13; scope (classification groups), hot subfield and text novelty 0.
- **Test years 2018–2020 (713 families), Spearman within year:**

| Outcome | Future score | Best single baseline | Difference ours − baseline, 95% | Top-10% lift |
|---|---|---|---|---|
| Granted | 0.23 | backward citations 0.19 | [−0.02, +0.08]: same | 1.2 |
| New offices | 0.18 | family size 0.28 | [−0.21, +0.03]: same | 2.3 |
| Forward citations | 0.05 | backward citations 0.05 | [−0.04, +0.05]: same | 1.3 |

- **The look-ahead bias, measured.** With undated inputs, backward citations and scope each correlated 0.44 with new offices; with dated inputs, 0.05 and −0.01. Both links came from information created by the expansion itself: the new office's examiner citations, and its classification codes copied onto the family. A back-test without dating would have reported them as the best predictors.
- **Reading.** Nothing visible on the day of publication predicts later citations in this sector (best ρ = 0.05). The future score predicts grant and international expansion about as well as the best single indicator, and its top decile expands to 2.3× the average number of new offices. This is consistent with the kickoff's "open research problem" and with the known limits of forward-looking indicators.
- **Firms (51 firm-years):** no signal (−0.02 with later citations, −0.14 with later filings); volume +0.54 with later filings; momentum −0.39.
- **Robustness:** the shortlist ranking is stable to dropping any ingredient (Spearman ≥ 0.92) and to equal weights (0.90); momentum weighted 0.3 or 0.5 would change it (0.61, 0.50).
- **Office bias** and **thin evidence at the top** (Samsung SDI, Siemens and Toshiba rest on 1–2 recent families) remain: see the limits.

### Fourth run (citations dated; CPC per application, which still leaks) · SUPERSEDED

- **Weights learned on 2014–2017 (433 families):** CPC groups 0.54, backward citations 0.21, originality 0.15, recombination 0.09; family size, hot subfield and text novelty 0.
- **Test years 2018–2020 (713 families), Spearman within year:**

| Outcome | Future score | Best single baseline | Difference ours − baseline, 95% | Top-10% lift |
|---|---|---|---|---|
| Forward citations | 0.13 | CPC groups 0.15 | [−0.05, +0.01]: same | 1.2 |
| New offices | 0.41 | CPC groups 0.44 | [−0.05, −0.01]: slightly worse | 4.2 |
| Granted | 0.14 | backward citations 0.19 | [−0.13, +0.02]: same | 1.2 |

- **The leak was large for backward citations.** Their correlation with new offices fell from 0.44 to 0.05 once citations were dated: almost all of it came from citations added by the search reports of offices joined after T. Their correlation with grant fell from 0.29 to 0.19, and with forward citations from 0.12 to 0.05. CPC groups did not move (0.44), possibly because a family's CPC codes are copied onto all its members, including the older ones (see the limits).
- **Reading.** The future score predicts all three outcomes, but in this sector it does not beat the simplest indicator: technological scope. The "novelty" indicators of the literature add nothing (text novelty, hot subfield: weight 0) or little (originality, recombination).
- **Firms (51 firm-years):** the future score does not predict the firm's later citations (0.01) or filings (−0.15); volume does (+0.54). Momentum: −0.39.
- **Robustness:** dropping any ingredient leaves the shortlist ranking almost unchanged (Spearman ≥ 0.93); momentum weighted 0.3 or 0.5 would change it (0.64, 0.51).
- **Office bias** and **thin evidence at the top** (three of the four best-scored incumbents have 1–2 recent families) remain: see the limits.

### Third run (seven ingredients, momentum not scored) · SUPERSEDED: it leaked information from after T

In this run, CPC codes came from every application of the family, and backward citations from `tls228`, which has no dates. A family that expanded to the EPO after T gained, after T, the EP examiner's citations and extra CPC codes, and the back-test used them at T. Scope and backward citations, the two heaviest ingredients, were therefore partly a consequence of the outcome "new offices". The fix (`as_of`) dates both; the numbers below are kept only to show the size of the leak once the fixed run is in.

- **Weights learned on 2014–2017 (433 families):** backward citations 0.47, CPC groups 0.38, originality 0.10, recombination 0.05; family size, hot subfield and text novelty 0.
- **Test years 2018–2020 (713 families), Spearman within year:**

| Outcome | Future score | Best single baseline | Difference ours − baseline, 95% | Top-10% lift |
|---|---|---|---|---|
| New offices | 0.48 | backward citations 0.44 | [+0.01, +0.06]: **better** | 7.3 |
| Forward citations | 0.15 | CPC groups 0.15 | [−0.06, +0.05]: same | 1.6 |
| Granted | 0.24 | backward citations 0.29 | [−0.10, −0.01]: worse | 1.4 |

- **Firms (51 firm-years):** the future score does not predict the firm's later citations (0.02) or filings (−0.19); volume does (+0.54 with later filings). The x-axis therefore reads "the firm's recent inventions look valuable", not "the firm will grow".
- **Robustness:** dropping any single ingredient leaves the shortlist ranking unchanged (Spearman ≥ 0.99); momentum weighted 0.3 or 0.5 would change it (0.84, 0.82).
- **Office bias:** backward citations and CPC codes are richer for families examined at the EPO or USPTO, so firms filing abroad score higher than CN-only applicants (e.g. Guizhou Power Grid: 0 backward citations). Within-year ranks do not remove this.
- **Thin evidence at the top:** three of the four best-scored shortlisted firms have 1–2 recent families. Show recent families as bubble size in the quadrant.

### Limits of the back-test (to state in the deck)

- **Which classification codes were known at T.** Three options were tried, and the last was chosen **before** seeing its results, as the only one both complete and leak-free:
  - `application`: CPC per application (`tls224`). The codes of a family are copied onto all its members, so a code the EPO gave after T was visible at T (leak). Fourth run.
  - `action_date`: CPC by allocation date (`tls225`). No leak, but CPC only started in 2013 and many families were classified in bulk later: only 22% of the 2014 families had any visible code at T (codes hidden). Fifth run: future score 0.04 / 0.20 / 0.17 with citations / grant / new offices.
  - `ipc_own_office` (used): IPC codes (`tls209`) that the office gave its own application, dated by that application's publication. IPC exists for the whole period, and codes generated by another office (`ipc_gener_auth`) are dropped. The ingredient keeps the name `cpc_groups` in the code.
- **Recombination is "new to the sector",** not new to all of PATSTAT. A pair may be common in other sectors.
- **Citation coverage differs by office.** Most families are CN-only, and CN families carry fewer citations in PATSTAT. Originality covered 29% of the recent families in the first run.
- **"Granted" is today's status,** not the status at T+5. A family filed in 2020 has had less time to be granted. Within-year ranks remove most of this bias.
- **The firm-level back-test is small:** a few dozen firm-years. Read its intervals before its point estimates.
- **Momentum is not scored,** because of the firm-level back-test (51 firm-years). The robustness table shows the ranking at weights 0.3 and 0.5.

## Configuration (`config/sector.yaml`, section `future_score`)

| Variable | Value | What it does | Why this value |
|---|---|---|---|
| `publication_years` | 2 | recent families = first published in the last N years | kickoff: "the last 1–2 years of published applications" |
| `data_cutoff` | null | last publication year of the data | null = the latest year in the data (2026 in the first run: 673 families, enough) |
| `completeness_lag` | 3 | complete priority years = up to cutoff − lag | 2026 − 3 = 2023 = `years.last_complete` (18-month publication lag) |
| `keep_ipr` | [PI] | inventions only | as in Step 3: no utility models, no designs |
| `weights` | learned | how the ingredients are combined | learned on held-out years; a fixed dict is possible for experiments |
| `cpc_level` | group | CPC level of recombination, hot subfields and scope | subclasses (H01M) are too coarse for new pairs in one sector; subgroups are too fine and noisy |
| `min_cited` | 2 | minimum cited families for originality | with one cited family originality is 0 by construction |
| `hot_window` | 3 | years of each half of the growth comparison | smooths year-to-year noise |
| `min_group_families` | 3 | minimum families of a group to call it hot | a group going from 0 to 1 family is not a trend |
| `text_encoder` | tfidf | how abstracts become vectors | transparent and cheap (Kelly et al., 2021); the patent SBERT of tutorial 2 is a one-flag alternative |
| `text_lookback`, `text_top_k` | 5, 5 | prior art window and number of neighbours | Kelly et al. use 5 years of prior art; k = 5 is robust to one near-duplicate |
| `min_recent_families` | 3 | minimum recent families to be listed (all-firms table, firm back-test) | fewer is anecdote |
| `shrinkage` | 3 | strength of the pull of quality towards 100 | as much evidence as 3 average families |
| `momentum_weight` | 0 | share of momentum in the firm score | the back-test found momentum anti-predicts later filings (ρ −0.39) |
| `inactive_gap` | 5 | points below the lowest active firm for a firm with no recent family | no evidence of vision: below every active firm, without a tie |
| `momentum_past_years`, `momentum_cap` | 4, 3 | window of the firm's past rate; cap for newcomers | twice the recent window; without a cap, a newcomer with 0 past families would have infinite momentum |
| `backtest_years` | [2014, 2020] | publication years T back-tested | 2020 + 5 = 2025, the last year of citation data; before 2014 the sector is too small |
| `tune_last_year` | 2017 | weights learned on T ≤ 2017 | about half the back-test families to learn on, the later years to judge |
| `backtest_outcome_years` | 5 | outcome window | same 5-year window as influence in Step 3 |
| `bootstrap` | 500 | resamples for the intervals | stable 95% intervals in seconds |

## How to run

```bash
cd final
pytest tests/                                    # unit tests, including an end-to-end run on synthetic data
python src/04_future_score.py                    # after Step 3 (reads present_scores.csv for the firm list)
python src/04_future_score.py --weights equal    # the same without learned weights, for comparison
python src/04_future_score.py --encoder graziasveva93/sbert-adapt-ub   # text novelty with the patent SBERT
```

## What goes in the deck

- **One slide on the algorithm:** the seven ingredients with one line each, how the weights were learned, and the firm score formula.
- **One slide on the back-test:** the figure (test years only), plus one sentence on whether the future score beats the best single baseline. Use the printed difference interval and the top-10% lift.
- **The quadrant (Step 5):** the x-axis is `score` from `future_scores.csv`.
- **In the appendix:** this file, the learned weights (`future_scores_weights.csv`), the robustness table and the limits above.
