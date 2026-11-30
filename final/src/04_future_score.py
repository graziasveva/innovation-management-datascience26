"""
Step 4 · Future score: our own algorithm for the value of the firms tomorrow (x-axis of the Magic Quadrant)
Team 27 · Utility-scale energy storage · client Enel

Grants and citations do not exist yet for recent filings, so the families first published in the last
`publication_years` years are scored with signals visible on the day they are published.

Ingredients (per family; each one becomes a percentile among the sector's recent families)
    originality     1 - sum of squared shares over the CPC subclasses of the families it cites, with the
                    small-sample correction N/(N-1)                    (Trajtenberg et al., 1997; Hall et al., 2001)
    recombination   pairs of CPC groups never seen together in an earlier family of the sector
                                                                        (Fleming, 2001; Verhoeven et al., 2016)
    hot_subfield    relative growth of the family's hottest CPC group, measured on complete years only
                                                                        (course construct, tutorial of 9 Nov)
    text_novelty    1 - mean similarity of the abstract to its k closest earlier sector abstracts
                                                                        (backward half of Kelly et al., 2021)
    Generality needs forward citations: it is not an ingredient, forward citations are an OUTCOME of the back-test.

Family score = weighted mean of the available percentiles. Firm score = mean over its recent families,
100 = the average recent family of the sector, pulled towards 100 for firms with few families (`shrinkage`).

Back-test (kickoff: "prove it works")
    freeze time at T (`backtest_freeze_year`): the same algorithm, with the families published up to T only;
    outcomes over T+1..T+N: forward citations, new offices in the family, grant; per firm also its later filings;
    compared with the baselines family size, backward citations and number of CPC groups (and each ingredient alone).

Input   data/families.csv (Step 0) · outputs/tables/present_scores.csv (Step 3: the firms to score)
        config/sector.yaml (sections patstat, future_score) · src/harmonize_firms.py (firm_of)
        PATSTAT (TIP): tls201 (families, dates, offices, grants), tls224 (CPC), tls206 + tls207 (applicants),
                       tls228 (family citations, both directions), tls203 (English abstracts)
Output  outputs/tables/future_scores.csv                 shortlisted firms: ingredients, score, rank
        outputs/tables/future_scores_all.csv             every firm with enough recent families (emerging players)
        outputs/tables/future_scores_robustness.csv      rank of the shortlist without each ingredient
        outputs/tables/future_scores_backtest.csv        correlation of each predictor with each outcome, with CIs
        outputs/tables/future_scores_backtest_firms.csv  the same at firm level
        outputs/figures/step4_backtest.png

Runs on TIP (needs `epo.tipdata`). Every choice is explained in docs/04_future_score.md.

    python src/04_future_score.py                         # parameters from config/sector.yaml
    python src/04_future_score.py --encoder graziasveva93/sbert-adapt-ub --freeze-year 2014   # one-off experiment
"""
from __future__ import annotations

import argparse
import importlib
from pathlib import Path

import numpy as np
import pandas as pd

from common import CONFIG_PATH, load_config
from harmonize_firms import firm_of          # psn_name -> firm (same folder; needs `pip install cleanco`)

step3 = importlib.import_module("03_present_score")   # same input reader as Step 3 (module name starts with a digit)

INGREDIENTS = ["originality", "recombination", "hot_subfield", "text_novelty"]
BASELINES = ["family_size", "backward_citations", "cpc_groups"]
OUTCOMES = ["forward_citations", "new_offices", "granted"]
ROOT = CONFIG_PATH.parents[1]                # final/: the paths in the config are relative to it


# --------------------------------------------------------------------------- configuration
def build_config(path: str | Path = CONFIG_PATH) -> dict:
    """The parameters of this step, read from config/sector.yaml."""
    y = load_config(path)
    f, p, comp = y["future_score"], y["present_score"], y["competition"]
    return dict(
        input_csv=ROOT / y["families_csv"],
        output_csv=ROOT / f["output_csv"],
        figure=ROOT / f["figure"],
        present_csv=ROOT / p["output_csv"],
        firms_csv=ROOT / p["firms_csv"] if p.get("firms_csv") else None,
        env=y["patstat"]["env"],
        chunk=y["patstat"]["chunk"],
        n_firms=comp["n_firms_to_score"],
        **{k: f[k] for k in ["publication_years", "data_cutoff", "completeness_lag", "keep_ipr", "weights",
                             "cpc_level", "min_cited", "hot_window", "min_group_families", "text_encoder",
                             "text_lookback", "text_top_k", "min_recent_families", "shrinkage",
                             "backtest_freeze_year", "backtest_outcome_years", "bootstrap"]},
    )


CONFIG = build_config()


# --------------------------------------------------------------------------- 1. PATSTAT
def fetch_from_patstat(family_ids: list[int], env: str, chunk: int, with_text: bool) -> dict:
    """Raw tables: applications, CPC, applicants, backward and forward family citations, CPC of the cited families,
    English abstracts."""
    from sqlalchemy import func
    from epo.tipdata.patstat import PatstatClient
    from epo.tipdata.patstat.database.models import (
        TLS201_APPLN, TLS203_APPLN_ABSTR, TLS206_PERSON, TLS207_PERS_APPLN, TLS224_APPLN_CPC,
        TLS228_DOCDB_FAM_CITN,
    )

    patstat = PatstatClient(env=env)
    db = patstat.orm()

    def run(make_query, ids, columns):
        ids = [int(v) for v in pd.unique(pd.Series(list(ids)).dropna())]
        parts = [patstat.df(make_query(ids[i:i + chunk])) for i in range(0, len(ids), chunk)]
        parts = [p for p in parts if len(p)]
        return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=columns)

    symbol = func.replace(TLS224_APPLN_CPC.cpc_class_symbol, " ", "")
    try:
        cols = ["appln_id", "docdb_family_id", "appln_auth", "appln_kind", "ipr_type", "granted",
                "appln_filing_year", "earliest_filing_year", "earliest_publn_year"]
        apps = run(lambda c: db.query(*(getattr(TLS201_APPLN, k) for k in cols))
                   .filter(TLS201_APPLN.docdb_family_id.in_(c)), family_ids, cols)
        apps = apps[apps.appln_id < 900_000_000]                    # drop PATSTAT dummy applications
        appln_ids = apps.appln_id.unique()

        cpc = run(lambda c: db.query(TLS224_APPLN_CPC.appln_id, symbol.label("cpc"))
                  .filter(TLS224_APPLN_CPC.appln_id.in_(c)), appln_ids, ["appln_id", "cpc"])

        owners = run(lambda c: db.query(
            TLS207_PERS_APPLN.appln_id, TLS206_PERSON.psn_name, TLS206_PERSON.psn_sector,
        ).join(TLS206_PERSON, TLS206_PERSON.person_id == TLS207_PERS_APPLN.person_id)
         .filter(TLS207_PERS_APPLN.applt_seq_nr > 0)
         .filter(TLS207_PERS_APPLN.appln_id.in_(c)), appln_ids, ["appln_id", "psn_name", "psn_sector"])

        # backward: the families cited by each sector family (originality, baseline)
        back = run(lambda c: db.query(
            TLS228_DOCDB_FAM_CITN.docdb_family_id.label("family"),
            TLS228_DOCDB_FAM_CITN.cited_docdb_family_id.label("cited_family"),
        ).filter(TLS228_DOCDB_FAM_CITN.docdb_family_id.in_(c)), family_ids, ["family", "cited_family"])

        # CPC subclasses of the cited families, through their applications (cut to 4 characters in the database)
        cited_cpc = run(lambda c: db.query(
            TLS201_APPLN.docdb_family_id.label("cited_family"), func.substr(symbol, 1, 4).label("cpc4"),
        ).join(TLS224_APPLN_CPC, TLS224_APPLN_CPC.appln_id == TLS201_APPLN.appln_id)
         .filter(TLS201_APPLN.docdb_family_id.in_(c)).distinct(), back.cited_family, ["cited_family", "cpc4"])

        # forward: who cites the sector families, and the first publication year of the citing family (outcome)
        fwd = run(lambda c: db.query(
            TLS228_DOCDB_FAM_CITN.docdb_family_id.label("citing_family"),
            TLS228_DOCDB_FAM_CITN.cited_docdb_family_id.label("cited_family"),
        ).filter(TLS228_DOCDB_FAM_CITN.cited_docdb_family_id.in_(c)), family_ids, ["citing_family", "cited_family"])
        years = run(lambda c: db.query(
            TLS201_APPLN.docdb_family_id.label("citing_family"),
            func.min(TLS201_APPLN.earliest_publn_year).label("citing_year"),
        ).filter(TLS201_APPLN.docdb_family_id.in_(c))
         .filter(TLS201_APPLN.earliest_publn_year < 9999)
         .group_by(TLS201_APPLN.docdb_family_id), fwd.citing_family, ["citing_family", "citing_year"])
        fwd = fwd.merge(years, on="citing_family", how="left")

        abstracts = pd.DataFrame(columns=["docdb_family_id", "abstract"])
        if with_text:
            abstracts = run(lambda c: db.query(
                TLS201_APPLN.docdb_family_id, TLS203_APPLN_ABSTR.appln_abstract.label("abstract"),
            ).join(TLS203_APPLN_ABSTR, TLS203_APPLN_ABSTR.appln_id == TLS201_APPLN.appln_id)
             .filter(TLS203_APPLN_ABSTR.appln_abstract_lg == "en")
             .filter(TLS201_APPLN.appln_id.in_(c)), appln_ids, ["docdb_family_id", "abstract"])
    finally:
        try:
            patstat.close_session()
        except Exception:
            pass

    print(f"PATSTAT ({env}): {len(apps):,} applications, {len(cpc):,} CPC rows, {len(owners):,} applicant links, "
          f"{len(back):,} backward and {len(fwd):,} forward family citations, {len(abstracts):,} English abstracts")
    return dict(apps=apps, cpc=cpc, owners=owners, back=back, cited_cpc=cited_cpc, fwd=fwd, abstracts=abstracts)


# --------------------------------------------------------------------------- 2. families, codes, firms
def cpc_code(symbols: pd.Series, level: str) -> pd.Series:
    """CPC symbol (blanks removed) at the chosen level: 'group' H01M10/0525 -> H01M10, 'subclass' -> H01M."""
    if level == "group":
        return symbols.str.split("/").str[0]
    if level == "subclass":
        return symbols.str[:4]
    raise ValueError("cpc_level must be 'group' or 'subclass'")


def prepare(raw: dict, cfg=CONFIG) -> dict:
    """Clean tables, one row per family or per (family, x) pair."""
    apps = raw["apps"].copy()
    for col in ["appln_auth", "appln_kind", "ipr_type", "granted"]:
        apps[col] = apps[col].astype(str).str.strip()
    if cfg["keep_ipr"]:
        apps = apps[apps.ipr_type.isin(cfg["keep_ipr"])]

    fam = (apps.groupby("docdb_family_id")
               .agg(priority_year=("earliest_filing_year", "min"), first_publn_year=("earliest_publn_year", "min")))
    fam = fam.where(fam < 9999)                                   # 9999 = unknown

    # CPC codes of each family at the chosen level, Y tags out (Y02E is on almost every family of the sector)
    c = raw["cpc"].dropna(subset=["cpc"]).merge(apps[["appln_id", "docdb_family_id"]], on="appln_id")
    c = c[~c.cpc.str.startswith("Y")]
    fam_cpc = (c.assign(code=cpc_code(c.cpc, cfg["cpc_level"]))[["docdb_family_id", "code"]]
                .drop_duplicates().reset_index(drop=True))

    # national applications: no PCT requests (WO), no translations of EP patents (kind T), as in Step 3
    national = apps[(apps.appln_auth != "WO") & (~apps.appln_kind.str.startswith("T"))]

    # owners: companies only, one name per firm, full counting of co-owned families (as in Step 3)
    own = raw["owners"].merge(apps[["appln_id", "docdb_family_id"]], on="appln_id")
    own = own[own.psn_sector.fillna("").str.contains("COMPANY")].copy()
    own["firm"] = own.psn_name.str.strip().map(firm_of)
    fam_firm = own[["docdb_family_id", "firm"]].drop_duplicates().reset_index(drop=True)

    back = raw["back"].drop_duplicates()
    back = back[back.family != back.cited_family]
    fwd = raw["fwd"].drop_duplicates(["citing_family", "cited_family"])
    fwd = fwd[fwd.citing_family != fwd.cited_family]
    texts = (raw["abstracts"].dropna().assign(abstract=lambda d: d.abstract.str.strip())
             .query("abstract != ''").drop_duplicates("docdb_family_id").set_index("docdb_family_id").abstract)
    return dict(fam=fam, fam_cpc=fam_cpc, national=national, fam_firm=fam_firm, back=back,
                cited_cpc=raw["cited_cpc"], fwd=fwd, texts=texts)


# --------------------------------------------------------------------------- 3. ingredients (pure functions)
def originality(back: pd.DataFrame, cited_cpc: pd.DataFrame, focal, min_cited: int = 2) -> pd.Series:
    """1 - sum of squared shares of the CPC subclasses of the cited families (Trajtenberg et al., 1997), times
    N/(N-1) for N cited families (Hall et al., 2001). A cited family weighs 1, split evenly over its subclasses.
    Fewer than `min_cited` cited families: missing."""
    focal = pd.Index(focal)
    cc = cited_cpc.dropna(subset=["cpc4"])
    cc = cc[~cc.cpc4.str.startswith("Y")].drop_duplicates()
    cc = cc.assign(w=1 / cc.groupby("cited_family").cpc4.transform("size"))
    m = back[back.family.isin(focal)].merge(cc, on="cited_family")
    if m.empty:
        return pd.Series(np.nan, index=focal)
    n = m.groupby("family").cited_family.nunique()
    s = m.groupby(["family", "cpc4"]).w.sum()
    s = s / s.groupby(level=0).transform("sum")
    value = ((1 - (s ** 2).groupby(level=0).sum()) * n / (n - 1)).clip(upper=1)
    return value.where(n >= min_cited).reindex(focal)


def code_pairs(fam_cpc: pd.DataFrame) -> pd.DataFrame:
    """Every pair (a < b) of codes on the same family: columns docdb_family_id, a, b."""
    p = fam_cpc.merge(fam_cpc, on="docdb_family_id", suffixes=("_a", "_b"))
    return p[p.code_a < p.code_b].rename(columns={"code_a": "a", "code_b": "b"})


def recombination(fam_cpc: pd.DataFrame, priority_year: pd.Series, known, focal) -> pd.Series:
    """Pairs of CPC codes of each focal family never seen together in a sector family with an EARLIER priority year,
    among the families known at the cutoff (first-time combinations: Fleming, 2001; Verhoeven et al., 2016).
    Same-year families do not count as earlier. A family with one code cannot recombine: 0."""
    focal = pd.Index(focal)
    pairs = code_pairs(fam_cpc[fam_cpc.docdb_family_id.isin(known)])
    pairs = pairs.assign(year=pairs.docdb_family_id.map(priority_year)).dropna(subset=["year"])
    first = pairs.groupby(["a", "b"]).year.min().rename("first_year")
    f = pairs[pairs.docdb_family_id.isin(focal)].join(first, on=["a", "b"])
    return f[f.first_year >= f.year].groupby("docdb_family_id").size().reindex(focal, fill_value=0).astype(float)


def hot_subfield(fam_cpc: pd.DataFrame, priority_year: pd.Series, known, focal, last_complete: int,
                 window: int = 3, min_families: int = 3) -> pd.Series:
    """Growth of each CPC group over the last `window` complete priority years vs the `window` years before,
    log((recent + 1) / (before + 1)), minus the same growth for the whole sector: > 0 = the group grows faster than
    the sector. Counted on the families known at the cutoff. A family takes its hottest group; groups with fewer than
    `min_families` families in the 2 x window years are too small to judge (missing if the family has no other)."""
    focal = pd.Index(focal)
    yr = priority_year.reindex(pd.Index(known))
    recent = yr.between(last_complete - window + 1, last_complete)
    before = yr.between(last_complete - 2 * window + 1, last_complete - window)
    sector = np.log((recent.sum() + 1) / (before.sum() + 1))
    k = fam_cpc[fam_cpc.docdb_family_id.isin(yr.index)]
    k = k.assign(recent=k.docdb_family_id.map(recent).astype(int), before=k.docdb_family_id.map(before).astype(int))
    g = k.groupby("code")[["recent", "before"]].sum()
    g = g[g.recent + g.before >= min_families]
    growth = np.log((g.recent + 1) / (g.before + 1)) - sector
    f = fam_cpc[fam_cpc.docdb_family_id.isin(focal)]
    return f.assign(growth=f.code.map(growth)).groupby("docdb_family_id").growth.max().reindex(focal)


def encode(texts: list[str], encoder: str):
    """Rows of unit length: TF-IDF (fitted on these texts only) or a sentence-transformers model."""
    if encoder == "tfidf":
        from sklearn.feature_extraction.text import TfidfVectorizer
        return TfidfVectorizer(stop_words="english", sublinear_tf=True, min_df=2, max_df=0.5).fit_transform(texts)
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(encoder).encode(texts, batch_size=64, normalize_embeddings=True,
                                               show_progress_bar=True)


def text_novelty(texts: pd.Series, priority_year: pd.Series, known, focal, lookback: int = 5, top_k: int = 5,
                 encoder: str = "tfidf") -> pd.Series:
    """1 - mean cosine similarity of each focal abstract to its `top_k` most similar sector abstracts with priority
    in the `lookback` years before (backward similarity of Kelly et al., 2021). The encoder only sees the families
    known at the cutoff. No English abstract, or fewer than top_k earlier ones: missing."""
    focal = pd.Index(focal)
    out = pd.Series(np.nan, index=focal)
    pool = texts[texts.index.isin(known)]
    pool = pool[pool.index.map(priority_year).notna()]
    if len(pool) <= top_k:
        return out
    X = encode(pool.tolist(), encoder)
    years = pool.index.map(priority_year).to_numpy()
    row = pd.Series(np.arange(len(pool)), index=pool.index)
    have = focal[focal.isin(pool.index)]
    for y in np.unique(years[row[have].to_numpy()]):
        idx = row[have][years[row[have].to_numpy()] == y]
        prior = np.where((years >= y - lookback) & (years < y))[0]
        if len(prior) < top_k:
            continue
        S = X[idx.to_numpy()] @ X[prior].T
        S = S.toarray() if hasattr(S, "toarray") else np.asarray(S)
        closest = -np.partition(-S, top_k - 1, axis=1)[:, :top_k]
        out[idx.index] = 1 - closest.mean(axis=1)
    return out


# --------------------------------------------------------------------------- 4. one score
def family_scores(ing: pd.DataFrame, weights: dict) -> pd.Series:
    """Each ingredient as a percentile among the scored families (0-1, ties averaged), then the weighted mean of the
    available ones: a family without an abstract is scored on the other ingredients."""
    w = pd.Series(weights, dtype=float)
    w = w[w > 0]
    p = ing[w.index].rank(pct=True)
    return (p.fillna(0) * w).sum(axis=1) / (p.notna() * w).sum(axis=1)


def firm_scores(cohort: pd.DataFrame, fam_firm: pd.DataFrame, shrinkage: float) -> pd.DataFrame:
    """One row per firm with recent families: mean of each ingredient, share of families with a new CPC pair, and the
    score (100 = average recent family of the sector, shrunk towards 100 with weight `shrinkage`)."""
    df = fam_firm.merge(cohort, left_on="docdb_family_id", right_index=True)
    g = df.groupby("firm")
    t = pd.DataFrame({"recent_families": g.docdb_family_id.nunique()})
    for k in INGREDIENTS:
        t[k] = g[k].mean()
    t["share_new_pair"] = g.recombination.apply(lambda s: (s > 0).mean())
    t["score_raw"] = 100 * g.family_score.mean() / cohort.family_score.mean()
    n = t.recent_families
    t["score"] = (n * t.score_raw + shrinkage * 100) / (n + shrinkage)
    return t


def score_cohort(data: dict, cutoff: int, cfg=CONFIG, verbose: bool = True) -> pd.DataFrame:
    """The families first published in the last `publication_years` years up to `cutoff`, with every ingredient and
    the family score, computed from the families published up to `cutoff` only."""
    fam = data["fam"]
    known = fam.index[fam.first_publn_year <= cutoff]
    focal = fam.index[fam.first_publn_year.between(cutoff - cfg["publication_years"] + 1, cutoff)]
    py = fam.priority_year
    last_complete = cutoff - cfg["completeness_lag"]

    ing = pd.DataFrame(index=focal)
    ing["originality"] = originality(data["back"], data["cited_cpc"], focal, cfg["min_cited"])
    ing["recombination"] = recombination(data["fam_cpc"], py, known, focal)
    ing["hot_subfield"] = hot_subfield(data["fam_cpc"], py, known, focal, last_complete,
                                       cfg["hot_window"], cfg["min_group_families"])
    weights = dict(cfg["weights"])
    if cfg["text_encoder"] and weights.get("text_novelty", 0) > 0:
        ing["text_novelty"] = text_novelty(data["texts"], py, known, focal, cfg["text_lookback"], cfg["text_top_k"],
                                           cfg["text_encoder"])
    else:
        ing["text_novelty"] = np.nan
        weights["text_novelty"] = 0
    ing["family_score"] = family_scores(ing, weights)
    ing["priority_year"] = py.reindex(focal)
    ing["first_publn_year"] = fam.first_publn_year.reindex(focal)

    if verbose:
        print(f"\nCutoff {cutoff}: {len(focal):,} families first published in "
              f"{cutoff - cfg['publication_years'] + 1}-{cutoff}, prior art = {len(known):,} families; "
              f"hot subfields measured on priority years up to {last_complete}")
        cov = ing[INGREDIENTS].notna().mean().map("{:.0%}".format)
        print("Families with each ingredient:", cov.to_dict())
    return ing


# --------------------------------------------------------------------------- 5. firms to score
def shortlist(all_firms: pd.Index, cfg=CONFIG) -> list[str]:
    """The firms of Step 3 (same y-axis and x-axis firms); else the Step 2 shortlist; else the largest recent ones."""
    if Path(cfg["present_csv"]).exists():
        return pd.read_csv(cfg["present_csv"]).firm.astype(str).tolist()
    if cfg["firms_csv"] and Path(cfg["firms_csv"]).exists():
        return list(dict.fromkeys(firm_of(n) for n in pd.read_csv(cfg["firms_csv"]).firm.astype(str).str.strip()))
    print(f"No Step 3 scores ({cfg['present_csv']}): scoring the {cfg['n_firms']} firms with most recent families")
    return list(all_firms[:cfg["n_firms"]])


def rank_desc(s: pd.Series) -> pd.Series:
    return s.rank(ascending=False, method="min")


def robustness(cohort: pd.DataFrame, fam_firm: pd.DataFrame, firms: list[str], cfg=CONFIG) -> pd.DataFrame:
    """Rank of the shortlisted firms without each ingredient and without shrinkage; prints Spearman with ours."""
    def ranks(weights, shrink=cfg["shrinkage"]):
        c = cohort.assign(family_score=family_scores(cohort, weights))
        return rank_desc(firm_scores(c, fam_firm, shrink).score.reindex(firms))

    active = {k: v for k, v in cfg["weights"].items() if v > 0 and cohort[k].notna().any()}
    out = {"ours": ranks(active)}
    for k in active:
        if len(active) > 1:
            out[f"without {k}"] = ranks({j: v for j, v in active.items() if j != k})
    out["no shrinkage"] = ranks(active, shrink=0)
    out = pd.DataFrame(out)
    print("Spearman correlation with our ranking (1 = same order):")
    print(out.corr(method="spearman")["ours"].drop("ours").round(2).to_string())
    return out


# --------------------------------------------------------------------------- 6. back-test
def family_outcomes(data: dict, focal, T: int, horizon: int) -> pd.DataFrame:
    """What happened to each focal family in T+1..T+horizon, and the baselines known at T."""
    focal = pd.Index(focal)
    out = pd.DataFrame(index=focal)
    f = data["fwd"]
    f = f[f.cited_family.isin(focal) & f.citing_year.between(T + 1, T + horizon)]
    out["forward_citations"] = f.groupby("cited_family").citing_family.nunique().reindex(focal, fill_value=0)

    nat = data["national"][data["national"].docdb_family_id.isin(focal)]
    at_T = nat[nat.appln_filing_year <= T].groupby("docdb_family_id").appln_auth.agg(set)
    by_end = nat[nat.appln_filing_year <= T + horizon].groupby("docdb_family_id").appln_auth.agg(set)
    at_T, by_end = at_T.reindex(focal), by_end.reindex(focal)
    at_T = at_T.map(lambda s: s if isinstance(s, set) else set())
    by_end = by_end.map(lambda s: s if isinstance(s, set) else set())
    out["new_offices"] = [len(b - a) for a, b in zip(at_T, by_end)]
    out["granted"] = nat.groupby("docdb_family_id").granted.apply(lambda s: float((s == "Y").any())).reindex(focal)

    out["family_size"] = at_T.map(len).replace(0, 1)               # Harhoff et al. (2003): offices known at T
    out["backward_citations"] = data["back"][data["back"].family.isin(focal)].groupby("family").size() \
        .reindex(focal, fill_value=0)
    out["cpc_groups"] = data["fam_cpc"][data["fam_cpc"].docdb_family_id.isin(focal)] \
        .groupby("docdb_family_id").size().reindex(focal, fill_value=0)
    return out.astype(float)


def spearman_table(df: pd.DataFrame, predictors: list[str], outcomes: list[str], n_boot: int, seed: int = 0,
                   ours: str = "future_score") -> pd.DataFrame:
    """Spearman correlation of each predictor with each outcome, its 95% bootstrap interval, the lift of the top 10%
    (mean outcome of the top decile / mean outcome), and the bootstrap interval of (ours - predictor)."""
    def corr(d):
        r = d.rank()
        return r.corr().loc[predictors, outcomes]

    d = df[predictors + outcomes].astype(float)
    point = corr(d)
    rng = np.random.default_rng(seed)
    boots = np.stack([corr(d.iloc[rng.integers(0, len(d), len(d))]).to_numpy() for _ in range(n_boot)]) \
        if n_boot and len(d) > 2 else np.full((1, len(predictors), len(outcomes)), np.nan)
    i_ours = predictors.index(ours)
    rows = []
    for i, p in enumerate(predictors):
        top = d[p] >= d[p].quantile(0.9)
        for j, o in enumerate(outcomes):
            diff = boots[:, i_ours, j] - boots[:, i, j]
            rows.append(dict(predictor=p, outcome=o, spearman=point.loc[p, o],
                             ci_low=np.nanpercentile(boots[:, i, j], 2.5), ci_high=np.nanpercentile(boots[:, i, j], 97.5),
                             ours_minus_this_low=np.nanpercentile(diff, 2.5), ours_minus_this_high=np.nanpercentile(diff, 97.5),
                             top10_lift=d.loc[top, o].mean() / d[o].mean() if d[o].mean() else np.nan, n=int(d[[p, o]].notna().all(axis=1).sum())))
    return pd.DataFrame(rows)


def backtest(data: dict, cfg=CONFIG) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Freeze at T, score with the data published up to T, compare with what happened next (families and firms)."""
    T, H = cfg["backtest_freeze_year"], cfg["backtest_outcome_years"]
    print(f"\n--- Back-test: frozen at {T}, outcomes over {T + 1}-{T + H}")
    cohort = score_cohort(data, T, cfg)
    if len(cohort) < 10:
        print("Too few families to back-test.")
        return pd.DataFrame(), pd.DataFrame()
    df = cohort.join(family_outcomes(data, cohort.index, T, H)).rename(columns={"family_score": "future_score"})
    # forward citations relative to the same publication year (two cohorts with different exposure)
    df["forward_citations"] = df.forward_citations / df.groupby("first_publn_year").forward_citations.transform("mean")
    candidates = [k for k in INGREDIENTS + BASELINES if df[k].notna().any()]
    constant = [k for k in candidates if df[k].nunique() < 2]
    if constant:
        print("Same value for every family at T, no correlation to measure (left out):", constant)
    predictors = ["future_score"] + [k for k in candidates if k not in constant]
    fam_table = spearman_table(df, predictors, OUTCOMES, cfg["bootstrap"]).assign(level="family")

    # firms: score at T vs their later activity in the sector and the impact of these families
    ff = data["fam_firm"]
    firms = firm_scores(cohort, ff, cfg["shrinkage"])
    firms = firms[firms.recent_families >= cfg["min_recent_families"]]
    py = data["fam"].priority_year
    fam_of = ff.assign(year=ff.docdb_family_id.map(py), publ=ff.docdb_family_id.map(data["fam"].first_publn_year))
    count = lambda rows: rows.groupby("firm").docdb_family_id.nunique().reindex(firms.index, fill_value=0)
    per_family = df.join(ff.set_index("docdb_family_id"), how="inner").groupby("firm")
    firm_df = pd.DataFrame({
        "future_score": firms.score,
        "volume": count(fam_of[fam_of.publ <= T]),                              # portfolio known at T (Ernst, 1998)
        "family_size": per_family.family_size.mean(),
        "later_families": count(fam_of[fam_of.year.between(T + 1, T + H)]),    # the firm's next filings in the sector
        "forward_citations": per_family.forward_citations.mean(),
    }).reindex(firms.index)
    firm_table = spearman_table(firm_df, ["future_score", "volume", "family_size"],
                                ["later_families", "forward_citations"], cfg["bootstrap"]).assign(level="firm")
    print(f"{len(df):,} families and {len(firm_df)} firms (>= {cfg['min_recent_families']} families) in the back-test")
    for table in (fam_table, firm_table):
        print(table.pivot(index="predictor", columns="outcome", values="spearman").round(2).to_string(), "\n")
    return fam_table, firm_table


def plot_backtest(table: pd.DataFrame, path: Path) -> None:
    """Spearman correlation (dot) and 95% interval (line) of each predictor with each outcome; ours highlighted."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ink, muted, grid, ours_c, other_c = "#191919", "#666666", "#e5e5e5", "#257de0", "#8c8c8c"
    titles = {"forward_citations": "Forward citations (5 y, relative)", "new_offices": "New offices in the family",
              "granted": "Granted"}
    preds = list(dict.fromkeys(table.predictor))[::-1]
    fig, axes = plt.subplots(1, len(OUTCOMES), figsize=(11, 0.45 * len(preds) + 1.4), sharey=True)
    for ax, o in zip(np.atleast_1d(axes), OUTCOMES):
        t = table[table.outcome == o].set_index("predictor").reindex(preds)
        y = np.arange(len(preds))
        colors = [ours_c if p == "future_score" else other_c for p in preds]
        ax.hlines(y, t.ci_low, t.ci_high, colors=colors, linewidth=2)
        ax.scatter(t.spearman, y, s=64, color=colors, zorder=3, edgecolors="white", linewidths=2)
        ax.axvline(0, color=muted, linewidth=1)
        ax.set_title(titles[o], fontsize=10, color=ink, loc="left")
        ax.grid(axis="x", color=grid, linewidth=0.8)
        ax.set_axisbelow(True)
        for side in ["top", "right", "left"]:
            ax.spines[side].set_visible(False)
        ax.tick_params(colors=muted, labelsize=9, length=0)
        ax.set_xlabel("Spearman correlation", fontsize=9, color=muted)
    ax0 = np.atleast_1d(axes)[0]
    ax0.set_yticks(np.arange(len(preds)))
    ax0.set_yticklabels([p.replace("_", " ") for p in preds], color=ink)
    ax0.get_yticklabels()[preds.index("future_score")].set_fontweight("bold")
    fig.suptitle("Back-test: does the future score predict what happened next?", x=0.01, ha="left", fontsize=12,
                 color=ink)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=200)
    plt.close(fig)


# --------------------------------------------------------------------------- main
def main(cfg=CONFIG, run_backtest: bool = True):
    family_ids = step3.load_family_ids(cfg["input_csv"])
    with_text = bool(cfg["text_encoder"]) and cfg["weights"].get("text_novelty", 0) > 0
    data = prepare(fetch_from_patstat(family_ids, cfg["env"], cfg["chunk"], with_text), cfg)

    fam = data["fam"]
    print("\nFamilies per first publication year (last 8):")
    print(fam.first_publn_year.value_counts().sort_index().tail(8).astype(int).to_string())
    cutoff = int(cfg["data_cutoff"] or fam.first_publn_year.max())

    # today: every firm with recent families, then the shortlist
    cohort = score_cohort(data, cutoff, cfg)
    first_year = data["fam_firm"].assign(y=data["fam_firm"].docdb_family_id.map(fam.priority_year)) \
        .groupby("firm").y.min()
    everyone = firm_scores(cohort, data["fam_firm"], cfg["shrinkage"]).assign(first_sector_year=first_year)
    everyone = everyone.sort_values("recent_families", ascending=False)
    firms = shortlist(everyone.index[everyone.recent_families >= cfg["min_recent_families"]], cfg)

    short = everyone.reindex(firms)
    short.index.name = "firm"
    none = short.recent_families.isna()
    if none.any():
        print("No recent family: no evidence of vision, placed at the lowest score:", list(short.index[none]))
        short.loc[none, "recent_families"] = 0
        short.loc[none, "score"] = short.score.min()
    short["rank"] = rank_desc(short.score).astype(int)
    short = short.sort_values("rank")
    visible = everyone[everyone.recent_families >= cfg["min_recent_families"]].copy()
    visible["rank"] = rank_desc(visible.score).astype(int)
    visible["in_shortlist"] = visible.index.isin(firms)

    out = Path(cfg["output_csv"])
    out.parent.mkdir(parents=True, exist_ok=True)
    short.round(4).to_csv(out)
    visible.sort_values("rank").round(4).to_csv(out.with_name(out.stem + "_all.csv"), index_label="firm")
    robustness(cohort, data["fam_firm"], firms, cfg).to_csv(out.with_name(out.stem + "_robustness.csv"),
                                                            index_label="firm")
    print(f"\nFuture score of the shortlist, saved to {out}:")
    print(short.round(3).to_string())
    emerging = visible[~visible.in_shortlist].sort_values("rank").head(10)
    print("\nBest-scored firms OUTSIDE the shortlist (candidate Visionaries):")
    print(emerging[["recent_families", "first_sector_year", "score", "rank"]].round(1).to_string())

    if run_backtest:
        fam_table, firm_table = backtest(data, cfg)
        if len(fam_table):
            pd.concat([fam_table, firm_table]).round(4).to_csv(out.with_name(out.stem + "_backtest.csv"), index=False)
            firm_table.round(4).to_csv(out.with_name(out.stem + "_backtest_firms.csv"), index=False)
            plot_backtest(fam_table, Path(cfg["figure"]))
            print(f"Back-test tables next to {out}, figure {cfg['figure']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Step 4 · future score of the sector's firms. "
                                     "Parameters come from config/sector.yaml; the options below override them once.")
    parser.add_argument("--config", default=CONFIG_PATH, help="YAML configuration (default: config/sector.yaml)")
    parser.add_argument("--input", help="CSV with a docdb_family_id column")
    parser.add_argument("--env", choices=["TEST", "PROD"])
    parser.add_argument("--cutoff", type=int, help="last publication year of the data (default: latest found)")
    parser.add_argument("--freeze-year", type=int, help="T of the back-test")
    parser.add_argument("--encoder", help="'tfidf', a sentence-transformers model name, or 'none' to skip text")
    parser.add_argument("--no-backtest", action="store_true")
    args = parser.parse_args()

    cfg = build_config(args.config)
    overrides = {"input_csv": args.input, "env": args.env, "data_cutoff": args.cutoff,
                 "backtest_freeze_year": args.freeze_year}
    cfg.update({k: v for k, v in overrides.items() if v is not None})
    if args.encoder:
        cfg["text_encoder"] = None if args.encoder == "none" else args.encoder
    main(cfg, run_backtest=not args.no_backtest)
