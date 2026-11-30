# Technical appendix · Step 4 · Future score

Code: `src/04_future_score.py` · Parameters: `config/sector.yaml` (section `future_score`) · Input: `data/families.csv` (Step 0), `outputs/tables/present_scores.csv` (Step 3, the firms to score), `outputs/tables/firm_map.csv`, PATSTAT on TIP · Output: `outputs/tables/future_scores*.csv`, `outputs/figures/step4_backtest.png`

## What it does

The future score ranks firms by how strong their technology is likely to be tomorrow. It is the x-axis of the Magic Quadrant ("completeness of vision"). The present score (Step 3) uses what has already happened to a patent: citations, grants, countries. Recent filings have none of these yet, so the future score uses only **signals visible on the day a family is published**.

1. **Data.** For the families of the sector, the script queries PATSTAT for:
   - the applications (`tls201`), their CPC codes (`tls224`) and their applicants (`tls206`, `tls207`);
   - the **backward** citations between families (`tls228`: the families each sector family cites), and the CPC subclasses of the cited families;
   - the **forward** citations (`tls228`: who cites the sector families, dated by the citing family's first publication). These are used only as outcomes in the back-test;
   - the English abstracts (`tls203`).
2. **Which families are scored.** Those first published in the last `publication_years` years of the data (the "last 1–2 years of published applications" of the kickoff). By default the cutoff is the latest publication year in the data.
3. **Four ingredients per family** (next section). Each is computed **only from the families published up to the cutoff**.
4. **Family score.** Each ingredient becomes a percentile among the scored families (0–1). The family score is the weighted mean of the percentiles the family has. A family without an English abstract is scored on the other three.
5. **Firm score.** The mean family score of the firm's recent families, relative to the average recent family of the sector: **100 = the average recent family**. It is then shrunk towards 100: `score = (n × raw + k × 100) / (n + k)`, with `n` the firm's recent families and `k = shrinkage`. This way, a firm with 2 lucky families cannot top the ranking.
6. **Who is scored.** The firms of Step 3, so both axes of the quadrant cover the same firms. A second table scores **every firm** with at least `min_recent_families` recent families. Firms outside the Step 3 shortlist with a high future score are candidate **Visionaries**: young or small firms that the present score cannot see (client question 3).
7. **Robustness.** The shortlist ranking is recomputed without each ingredient and without shrinkage, then compared with ours (Spearman).
8. **Back-test.** See below.

## The four ingredients

| Ingredient | What it captures | How it is computed (per family) | Source |
|---|---|---|---|
| Originality | the invention draws on many fields | 1 − Σ s² over the CPC subclasses of the cited families, × N/(N−1) for N cited families. Each cited family weighs 1, split evenly over its subclasses. Y tags excluded. Fewer than `min_cited` cited families: missing | Trajtenberg, Henderson & Jaffe (1997); correction from Hall, Jaffe & Trajtenberg (2001) |
| Recombination | the invention combines technologies in a new way | the number of pairs of its CPC groups that **no sector family with an earlier priority year** had. Families of the same year do not count as earlier. A family with one group: 0 | Fleming (2001); Verhoeven, Bakker & Veugelers (2016) |
| Hot subfield | the invention is filed where the sector is accelerating | per CPC group: log((n_recent + 1)/(n_before + 1)) over the last `hot_window` **complete** priority years vs the `hot_window` years before, minus the same growth for the whole sector. The family takes its hottest group | course construct (tutorial of 9 Nov) |
| Text novelty | the abstract says something the sector has not said before | 1 − mean cosine similarity to the `text_top_k` most similar sector abstracts with priority in the `text_lookback` years before. TF-IDF is fitted on the abstracts known at the cutoff only | backward half of Kelly, Papanikolaou, Seru & Taddy (2021) |

**Why not generality?** Generality (Trajtenberg et al., 1997) needs forward citations, which recent families do not have yet. The same goes for the forward half of Kelly et al. (similarity to later patents). Both information sources are used instead as **outcomes** of the back-test, which is where the future becomes observable.

**Why percentiles?** The four ingredients have very different scales and distributions. Recombination is a count with many zeros; hot subfield is a log-ratio that can be negative. The ratio to the mean used in Step 3 does not work for them. Percentiles put all four on 0–1 and make the weights mean what they say.

## Back-test: does it work?

The kickoff asks to "freeze time at T, compute the score using only data available at T, measure what happened after T, compare with baselines".

1. **Freeze at T** (`backtest_freeze_year`, 2015). The same function scores the families first published in T−1..T, using only the families published up to T. Hot subfields use the priority years complete at T (up to T − `completeness_lag`).
2. **Outcomes over T+1..T+N** (`backtest_outcome_years`, 5):
   - **forward citations**: distinct citing families published in T+1..T+N, divided by the mean of the same publication year (the two years have different exposure);
   - **new offices**: national offices added to the family after T (the applicant decided the invention was worth more protection);
   - **granted**: at least one national application granted.
   - Per firm: **later families**, the firm's sector families with priority in T+1..T+N.
3. **Baselines**, all known at T:
   - **family size**: offices filed by T (Harhoff, Scherer & Vopel, 2003);
   - **backward citations**: the number of cited families;
   - **CPC groups**: the number of groups, a proxy for scope;
   - per firm, **volume**: families published by T (Ernst, 1998).
   - Each ingredient alone is also a baseline: it is the literature's indicator.
4. **Statistics.** Spearman correlation of each predictor with each outcome, with a 95% bootstrap interval (`bootstrap` resamples of families). The **interval of the difference ours − baseline** tells whether we beat a baseline: if it lies entirely above 0, yes. **Top-10% lift** is the mean outcome of the 10% best-scored families divided by the mean outcome: "the families we would flag are cited X times more than average".

### Limits of the back-test (to state in the deck)

- **CPC codes and the firm map are today's.** Classes get reclassified, and the firm map is built on current names. Both leak a little information from after T.
- **Recombination is "new to the sector",** not new to all of PATSTAT. A pair may be common in other sectors.
- **Citation coverage differs by office.** Most families are CN-only, and CN families carry fewer citations in PATSTAT, so originality is missing for many of them. Read the coverage line the script prints.
- **Weights are equal, not fitted.** Fitting them on the back-test and reporting the same back-test would overfit. To fit them, fit at T = 2013 and test at T = 2015.

## Configuration (`config/sector.yaml`, section `future_score`)

| Variable | Value | What it does | Why this value |
|---|---|---|---|
| `publication_years` | 2 | recent families = first published in the last N years | kickoff: "the last 1–2 years of published applications" |
| `data_cutoff` | null | last publication year of the data | null = the latest year in the data; check that it is a full year |
| `completeness_lag` | 3 | complete priority years = up to cutoff − lag | 2026 − 3 = 2023 = `years.last_complete` (18-month publication lag) |
| `keep_ipr` | [PI] | inventions only | as in Step 3: no utility models, no designs |
| `weights` | 0.25 each | weights of the ingredients | no ingredient preferred a priori; the back-test shows which ones carry signal |
| `cpc_level` | group | CPC level of recombination and hot subfields | subclasses (H01M) are too coarse for new pairs in one sector; subgroups are too fine and noisy |
| `min_cited` | 2 | minimum cited families for originality | with one cited family originality is 0 by construction |
| `hot_window` | 3 | years of each half of the growth comparison | smooths year-to-year noise |
| `min_group_families` | 3 | minimum families of a group to call it hot | a group going from 0 to 1 family is not a trend |
| `text_encoder` | tfidf | how abstracts become vectors | transparent and cheap (Kelly et al., 2021); the patent SBERT of tutorial 2 is a one-flag alternative |
| `text_lookback`, `text_top_k` | 5, 5 | prior art window and number of neighbours | Kelly et al. use 5 years of prior art; k = 5 is robust to one near-duplicate |
| `min_recent_families` | 3 | minimum recent families to be scored (all-firms table, back-test) | fewer is anecdote |
| `shrinkage` | 3 | strength of the pull towards 100 | as much evidence as 3 average families |
| `backtest_freeze_year` | 2015 | T of the back-test | leaves 5 complete years of outcomes before the 2025 citation data end |
| `backtest_outcome_years` | 5 | outcome window | same 5-year window as influence in Step 3 |
| `bootstrap` | 500 | resamples for the intervals | stable 95% intervals in seconds |

## How to run

```bash
cd final
python src/04_future_score.py                    # after Step 3 (reads present_scores.csv for the firm list)
python src/04_future_score.py --encoder graziasveva93/sbert-adapt-ub   # text novelty with the patent SBERT
python src/04_future_score.py --freeze-year 2013 # back-test at another T
pytest tests/                                    # unit tests, including an end-to-end run on synthetic data
```

## What goes in the deck

- **One slide on the algorithm:** the four ingredients with one line each, and the formula of the firm score.
- **One slide on the back-test:** the figure, plus one sentence on whether the future score beats the baselines and by how much (the difference interval, the top-10% lift).
- **The quadrant (Step 5):** the x-axis is `score` from `future_scores.csv`.
- **In the appendix:** this file, the robustness table and the limits above.
