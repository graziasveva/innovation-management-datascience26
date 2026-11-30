"""
Step 4 · Future score: our own algorithm for the value of the firms tomorrow (x-axis of the Magic Quadrant)
Team 27 · Utility-scale energy storage · client Enel

Grants and citations do not exist yet for recent filings, so the families first published in the last
`publication_years` years are scored with signals visible on the day they are published.

Ingredients (per family; each one becomes a percentile among the families scored together)
    originality     1 - sum of squared shares over the CPC subclasses of the families it cites, with the
                    small-sample correction N/(N-1)                    (Trajtenberg et al., 1997; Hall et al., 2001)
    recombination   share of its pairs of CPC groups never seen together in an earlier sector family
                                                                        (Fleming, 2001; Verhoeven et al., 2016)
    hot_subfield    relative growth of the family's hottest CPC group, measured on complete years only
                                                                        (course construct, tutorial of 9 Nov)
    text_novelty    1 - mean similarity of the abstract to its k closest earlier sector abstracts
                                                                        (backward half of Kelly et al., 2021)
    family_size     offices where the family is already published      (Harhoff, Scherer & Vopel, 2003)
    cpc_groups      number of CPC groups: technological scope          (Lerner, 1994)
    backward_citations  number of families it cites                    (Harhoff, Scherer & Vopel, 2003)
    Generality needs forward citations: it is not an ingredient, forward citations are an OUTCOME of the back-test.

Family score = weighted mean of the percentiles. The weights are LEARNED: non-negative least squares of the families'
later outcomes (forward citations, new offices, grant: the influence, globalization and success of Step 3) on the
ingredients, on the back-test's tuning years only.
Firm score = (1 - w) x quality + w x 100 x momentum, w = `momentum_weight` (0: the back-test found that momentum
anti-predicts a firm's later filings, so it is reported, not scored)
    quality   mean family score of its recent families, 100 = the average family, shrunk towards 100 for small firms
    momentum  its recent filing rate / its rate in the years before, relative to the sector (0 = stopped filing)
    A firm with no recent family has no evidence of vision: placed `inactive_gap` points below the lowest active firm.

Back-test (kickoff: "prove it works"): each family first published in T = 2014..2020 is scored with the data
published up to T only, then compared with its outcomes over T+1..T+5. Weights are learned on T <= 2017 and judged
on T = 2018-2020; baselines: family size, CPC groups, backward citations (and every ingredient alone).
At firm level: score at T vs the firm's later filings and citations, baseline volume (Ernst, 1998).

Input   data/families.csv (Step 0) · outputs/tables/present_scores.csv (Step 3: the firms to score)
        config/sector.yaml (sections patstat, future_score) · src/harmonize_firms.py (firm_of)
        PATSTAT (TIP): tls201 (families, dates, offices, grants), tls224 (CPC), tls206 + tls207 (applicants),
                       tls211 + tls212 (dated backward citations), tls228 (forward family citations),
                       tls203 (English abstracts)
Output  outputs/tables/future_scores.csv              shortlisted firms: ingredients, quality, momentum, score, rank
        outputs/tables/future_scores_all.csv          every firm with enough recent families (emerging players)
        outputs/tables/future_scores_robustness.csv   rank of the shortlist under other choices
        outputs/tables/future_scores_weights.csv      learned weights
        outputs/tables/future_scores_backtest.csv     correlation of each predictor with each outcome, with CIs
        outputs/figures/step4_backtest.png

Runs on TIP (needs `epo.tipdata`). Every choice is explained in docs/04_future_score.md.

    python src/04_future_score.py                         # parameters from config/sector.yaml
    python src/04_future_score.py --weights equal --encoder graziasveva93/sbert-adapt-ub   # one-off experiment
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

INGREDIENTS = ["originality", "recombination", "hot_subfield", "text_novelty", "family_size", "cpc_groups",
               "backward_citations"]
BASELINES = ["family_size", "cpc_groups", "backward_citations"]   # single indicators from the literature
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
                             "cpc_level", "cpc_dating", "min_cited", "hot_window", "min_group_families", "text_encoder",
                             "text_lookback", "text_top_k", "min_recent_families", "shrinkage", "momentum_weight",
                             "inactive_gap",
                             "momentum_past_years", "momentum_cap", "backtest_years", "tune_last_year",
                             "backtest_outcome_years", "bootstrap"]},
    )


CONFIG = build_config()


# --------------------------------------------------------------------------- 1. PATSTAT
def fetch_from_patstat(family_ids: list[int], env: str, chunk: int, with_text: bool) -> dict:
    """Raw tables: applications, CPC, applicants, DATED backward citations (per citing publication), forward family
    citations, CPC of the cited families, English abstracts (per application)."""
    from sqlalchemy import func
    from epo.tipdata.patstat import PatstatClient
    from epo.tipdata.patstat.database.models import (
        TLS201_APPLN, TLS203_APPLN_ABSTR, TLS206_PERSON, TLS207_PERS_APPLN, TLS209_APPLN_IPC, TLS211_PAT_PUBLN,
        TLS212_CITATION, TLS224_APPLN_CPC, TLS225_DOCDB_FAM_CPC, TLS228_DOCDB_FAM_CITN,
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

        # IPC per application with the office that generated each code: an office classifies its own application when
        # it publishes it, so own-office codes are dated by that publication and are never copied from later members
        ipc = run(lambda c: db.query(
            TLS209_APPLN_IPC.appln_id, func.replace(TLS209_APPLN_IPC.ipc_class_symbol, " ", "").label("ipc"),
            TLS209_APPLN_IPC.ipc_gener_auth,
        ).filter(TLS209_APPLN_IPC.appln_id.in_(c)), appln_ids, ["appln_id", "ipc", "ipc_gener_auth"])

        # family CPC with the date each code was allocated (and by which office): dates the codes for the back-test
        fam_symbol = func.replace(TLS225_DOCDB_FAM_CPC.cpc_class_symbol, " ", "")
        fam_cpc = run(lambda c: db.query(
            TLS225_DOCDB_FAM_CPC.docdb_family_id, fam_symbol.label("cpc"),
            TLS225_DOCDB_FAM_CPC.cpc_action_date, TLS225_DOCDB_FAM_CPC.cpc_gener_auth,
        ).filter(TLS225_DOCDB_FAM_CPC.docdb_family_id.in_(c)), family_ids,
            ["docdb_family_id", "cpc", "cpc_action_date", "cpc_gener_auth"])

        owners = run(lambda c: db.query(
            TLS207_PERS_APPLN.appln_id, TLS206_PERSON.psn_name, TLS206_PERSON.psn_sector,
        ).join(TLS206_PERSON, TLS206_PERSON.person_id == TLS207_PERS_APPLN.person_id)
         .filter(TLS207_PERS_APPLN.applt_seq_nr > 0)
         .filter(TLS207_PERS_APPLN.appln_id.in_(c)), appln_ids, ["appln_id", "psn_name", "psn_sector"])

        # backward, DATED: the citations made by each publication of the sector, with the date of that publication
        # (TLS211 -> TLS212, as in tutorial 3, notebook 30). TLS228 has no dates: a citation added in 2019 by the EP
        # search report of a family first published in 2016 would leak into a back-test frozen in 2016.
        back = run(lambda c: db.query(
            TLS211_PAT_PUBLN.appln_id, TLS211_PAT_PUBLN.publn_date, TLS212_CITATION.cited_pat_publn_id,
        ).join(TLS212_CITATION, TLS212_CITATION.pat_publn_id == TLS211_PAT_PUBLN.pat_publn_id)
         .filter(TLS212_CITATION.cited_pat_publn_id > 0)
         .filter(TLS211_PAT_PUBLN.appln_id.in_(c)).distinct(), appln_ids, ["appln_id", "publn_date", "cited_pat_publn_id"])
        back = back[back.cited_pat_publn_id < 900_000_001]           # artificial publications (tutorial 3)
        cited_fam = run(lambda c: db.query(
            TLS211_PAT_PUBLN.pat_publn_id.label("cited_pat_publn_id"),
            TLS201_APPLN.docdb_family_id.label("cited_family"),
        ).join(TLS201_APPLN, TLS201_APPLN.appln_id == TLS211_PAT_PUBLN.appln_id)
         .filter(TLS211_PAT_PUBLN.pat_publn_id.in_(c)), back.cited_pat_publn_id, ["cited_pat_publn_id", "cited_family"])
        back = (back.merge(apps[["appln_id", "docdb_family_id"]], on="appln_id")
                    .merge(cited_fam, on="cited_pat_publn_id")
                    .assign(year=lambda d: pd.to_datetime(d.publn_date, errors="coerce").dt.year)
                    .rename(columns={"docdb_family_id": "family"})[["family", "cited_family", "year"]])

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

        abstracts = pd.DataFrame(columns=["appln_id", "docdb_family_id", "abstract"])
        if with_text:
            abstracts = run(lambda c: db.query(
                TLS201_APPLN.appln_id, TLS201_APPLN.docdb_family_id,
                TLS203_APPLN_ABSTR.appln_abstract.label("abstract"),
            ).join(TLS203_APPLN_ABSTR, TLS203_APPLN_ABSTR.appln_id == TLS201_APPLN.appln_id)
             .filter(TLS203_APPLN_ABSTR.appln_abstract_lg == "en")
             .filter(TLS201_APPLN.appln_id.in_(c)), appln_ids, ["appln_id", "docdb_family_id", "abstract"])
    finally:
        try:
            patstat.close_session()
        except Exception:
            pass

    print(f"PATSTAT ({env}): {len(apps):,} applications, {len(cpc):,} CPC rows, {len(owners):,} applicant links, "
          f"{len(back):,} dated backward citations ({back.year.isna().mean():.1%} without a date, dropped), "
          f"{len(fwd):,} forward family citations, {len(abstracts):,} English abstracts")
    return dict(apps=apps, cpc=cpc, ipc=ipc, fam_cpc=fam_cpc, owners=owners, back=back, cited_cpc=cited_cpc, fwd=fwd,
                abstracts=abstracts)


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

    # each table keeps the YEAR its information became public, so that as_of(data, T) shows only what was known at T
    publ = apps.set_index("appln_id").earliest_publn_year
    publ = publ.where(publ < 9999)

    # CPC codes of each family at the chosen level, Y tags out (Y02E is on almost every family of the sector), with the
    # year the code became visible. `cpc_dating`:
    #   action_date  the allocation date of the code (tls225.cpc_action_date): a code the EPO gave in 2019 to a family
    #                published in 2016 is NOT seen in 2016. Codes re-allocated after a CPC revision carry the later date,
    #                so they are hidden too early rather than too late (no look-ahead; prints how often)
    #   application  the first published application carrying the code (tls224): codes are copied onto every member
    #                of the family, so a code given later can be seen too early (look-ahead)
    #   ipc_own_office  IPC codes (tls209) that the office gave its OWN application, dated by that application's
    #                publication: complete (IPC exists for the whole period) and never copied from later members
    first_publ = fam.first_publn_year
    dating = cfg.get("cpc_dating", "ipc_own_office")
    if dating == "ipc_own_office":
        c = raw["ipc"].dropna(subset=["ipc"]).merge(apps[["appln_id", "docdb_family_id", "appln_auth"]], on="appln_id")
        gener = c.ipc_gener_auth.fillna("").astype(str).str.strip()
        own = (gener == c.appln_auth) | (gener == "")               # blank = not recorded: kept, dated by its application
        print(f"IPC codes: {own.mean():.0%} given by the application's own office (kept), "
              f"{(gener == '').mean():.0%} with no generating office recorded")
        c = c[own]
        c = c.assign(code=cpc_code(c.ipc, cfg["cpc_level"]), year=c.appln_id.map(publ))
    elif dating == "action_date":
        c = raw["fam_cpc"].dropna(subset=["cpc"])
        c = c[~c.cpc.str.startswith("Y") & c.docdb_family_id.isin(fam.index)]
        year = pd.to_datetime(c.cpc_action_date, errors="coerce").dt.year
        missing = year.isna().mean()
        year = year.fillna(c.docdb_family_id.map(first_publ))         # no date: known at first publication
        late = (year > c.docdb_family_id.map(first_publ) + 2).mean()
        print(f"CPC codes dated by allocation: {missing:.1%} without a date (set to the first publication), "
              f"{late:.0%} allocated more than 2 years after the family's first publication")
        c = c.assign(code=cpc_code(c.cpc, cfg["cpc_level"]), year=year)
    else:
        c = raw["cpc"].dropna(subset=["cpc"]).merge(apps[["appln_id", "docdb_family_id"]], on="appln_id")
        c = c[~c.cpc.str.startswith("Y")]
        c = c.assign(code=cpc_code(c.cpc, cfg["cpc_level"]), year=c.appln_id.map(publ))
    cpc_app = c.dropna(subset=["year"]).groupby(["docdb_family_id", "code"]).year.min().reset_index()

    # national applications: no PCT requests (WO), no translations of EP patents (kind T), as in Step 3
    national = apps[(apps.appln_auth != "WO") & (~apps.appln_kind.str.startswith("T"))]

    # owners: companies only, one name per firm, full counting of co-owned families (as in Step 3)
    own = raw["owners"].merge(apps[["appln_id", "docdb_family_id"]], on="appln_id")
    own = own[own.psn_sector.fillna("").str.contains("COMPANY")].copy()
    own["firm"] = own.psn_name.str.strip().map(firm_of)
    fam_firm = own[["docdb_family_id", "firm"]].drop_duplicates().reset_index(drop=True)

    back = raw["back"].dropna(subset=["year"])
    back = back[back.family != back.cited_family].groupby(["family", "cited_family"]).year.min().reset_index()
    fwd = raw["fwd"].drop_duplicates(["citing_family", "cited_family"])
    fwd = fwd[fwd.citing_family != fwd.cited_family]
    abstracts = (raw["abstracts"].dropna().assign(abstract=lambda d: d.abstract.str.strip(),
                                                   year=lambda d: d.appln_id.map(publ))
                 .query("abstract != ''").dropna(subset=["year"])[["docdb_family_id", "year", "abstract"]])
    return dict(fam=fam, cpc_app=cpc_app, national=national, fam_firm=fam_firm, back=back,
                cited_cpc=raw["cited_cpc"], fwd=fwd, abstracts=abstracts)


def as_of(data: dict, cutoff: int) -> dict:
    """What could be seen at the end of `cutoff`: the CPC codes of the applications published by then, the citations
    made by publications dated by then, and the abstract of the earliest application published by then.
    (Remaining leak: CPC codes are today's classification of those applications; reclassification is not dated.)"""
    c = data["cpc_app"]
    b = data["back"]
    t = data["abstracts"]
    t = t[t.year <= cutoff].sort_values("year", kind="stable").drop_duplicates("docdb_family_id")
    return dict(fam_cpc=c.loc[c.year <= cutoff, ["docdb_family_id", "code"]],
                back=b.loc[b.year <= cutoff, ["family", "cited_family"]],
                texts=t.set_index("docdb_family_id").abstract)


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




def recombination(fam_cpc: pd.DataFrame, priority_year: pd.Series, known, focal) -> pd.DataFrame:
    """Per focal family: `new_pairs`, the pairs of its CPC codes never seen together in a sector family with an
    EARLIER priority year, among the families known at the cutoff (first-time combinations: Fleming, 2001;
    Verhoeven et al., 2016); and `recombination`, the SHARE of its pairs that are new. The count grows with the
    number of codes (scope, a baseline of its own); the share does not. Same-year families do not count as earlier.
    A family with one code has no pair: 0."""
    focal = pd.Index(focal)
    pairs = code_pairs(fam_cpc[fam_cpc.docdb_family_id.isin(known)])
    pairs = pairs.assign(year=pairs.docdb_family_id.map(priority_year)).dropna(subset=["year"])
    first = pairs.groupby(["a", "b"]).year.min().rename("first_year")
    f = pairs[pairs.docdb_family_id.isin(focal)].join(first, on=["a", "b"])
    g = f.assign(new=(f.first_year >= f.year).astype(float)).groupby("docdb_family_id").new
    out = pd.DataFrame({"new_pairs": g.sum(), "pairs": g.size()}).reindex(focal, fill_value=0).astype(float)
    out["recombination"] = (out.new_pairs / out.pairs.where(out.pairs > 0)).fillna(0.0)
    return out[["new_pairs", "recombination"]]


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


_EMBEDDINGS: dict = {}


def text_vectors(texts: pd.Series, pool_index: pd.Index, encoder: str):
    """Vectors of the pool's abstracts. TF-IDF is refitted on the pool, i.e. on the words known at the cutoff;
    a sentence-transformers model is fixed, so each abstract is encoded once and reused across cutoffs."""
    pool = texts.loc[pool_index].tolist()
    if encoder == "tfidf":
        return encode(pool, encoder)
    cache = _EMBEDDINGS.setdefault(encoder, {})
    new = [t for t in dict.fromkeys(pool) if t not in cache]
    if new:
        cache.update(zip(new, encode(new, encoder)))
    return np.vstack([cache[t] for t in pool])


def text_novelty(texts: pd.Series, priority_year: pd.Series, known, focal, lookback: int = 5, top_k: int = 5,
                 encoder: str = "tfidf") -> pd.Series:
    """1 - mean cosine similarity of each focal abstract to its `top_k` most similar sector abstracts with priority
    in the `lookback` years before (backward similarity of Kelly et al., 2021). Only the families known at the cutoff
    are used. No English abstract, or fewer than top_k earlier ones: missing."""
    focal = pd.Index(focal)
    out = pd.Series(np.nan, index=focal)
    pool = texts[texts.index.isin(known)]
    pool = pool[pool.index.map(priority_year).notna()]
    if len(pool) <= top_k:
        return out
    X = text_vectors(texts, pool.index, encoder)
    years = pool.index.map(priority_year).to_numpy()
    row = pd.Series(np.arange(len(pool)), index=pool.index)
    have = row[focal[focal.isin(pool.index)]]
    for y in np.unique(years[have.to_numpy()]):
        idx = have[years[have.to_numpy()] == y]
        prior = np.where((years >= y - lookback) & (years < y))[0]
        if len(prior) < top_k:
            continue
        S = X[idx.to_numpy()] @ X[prior].T
        S = S.toarray() if hasattr(S, "toarray") else np.asarray(S)
        closest = -np.partition(-S, top_k - 1, axis=1)[:, :top_k]
        out[idx.index] = 1 - closest.mean(axis=1)
    return out


def offices_published(national: pd.DataFrame, focal, year: int) -> pd.Series:
    """Distinct national offices where each family has an application published by `year`."""
    focal = pd.Index(focal)
    nat = national[national.docdb_family_id.isin(focal) & (national.earliest_publn_year <= year)]
    return nat.groupby("docdb_family_id").appln_auth.nunique().reindex(focal, fill_value=0).astype(float)


# --------------------------------------------------------------------------- 4. scores
def score_cohort(data: dict, cutoff: int, cfg=CONFIG, n_years: int | None = None, weights: dict | None = None,
                 verbose: bool = True) -> pd.DataFrame:
    """The families first published in the last `n_years` years up to `cutoff`, with every ingredient (and the family
    score if `weights` are given), computed from the families published up to `cutoff` only."""
    n_years = n_years or cfg["publication_years"]
    fam = data["fam"]
    known = fam.index[fam.first_publn_year <= cutoff]
    focal = fam.index[fam.first_publn_year.between(cutoff - n_years + 1, cutoff)]
    py = fam.priority_year
    last_complete = cutoff - cfg["completeness_lag"]
    seen = as_of(data, cutoff)                                    # only what was public at the end of `cutoff`

    ing = pd.DataFrame(index=focal)
    ing["originality"] = originality(seen["back"], data["cited_cpc"], focal, cfg["min_cited"])
    ing = ing.join(recombination(seen["fam_cpc"], py, known, focal))
    ing["hot_subfield"] = hot_subfield(seen["fam_cpc"], py, known, focal, last_complete,
                                       cfg["hot_window"], cfg["min_group_families"])
    ing["text_novelty"] = text_novelty(seen["texts"], py, known, focal, cfg["text_lookback"], cfg["text_top_k"],
                                       cfg["text_encoder"]) if cfg["text_encoder"] else np.nan
    ing["family_size"] = offices_published(data["national"], focal, cutoff).clip(lower=1)
    fc = seen["fam_cpc"]
    ing["cpc_groups"] = fc[fc.docdb_family_id.isin(focal)].groupby("docdb_family_id").size() \
        .reindex(focal, fill_value=0).astype(float)
    b = seen["back"]
    ing["backward_citations"] = b[b.family.isin(focal)].groupby("family").size().reindex(focal, fill_value=0) \
        .astype(float)
    ing["priority_year"] = py.reindex(focal)
    ing["first_publn_year"] = fam.first_publn_year.reindex(focal)
    ing["cohort"] = cutoff
    if weights is not None:
        ing["family_score"] = family_scores(ing, weights)

    if verbose:
        print(f"\nCutoff {cutoff}: {len(focal):,} families first published in {cutoff - n_years + 1}-{cutoff}, "
              f"prior art = {len(known):,} families; hot subfields measured on priority years up to {last_complete}")
        print("Families with each ingredient:", ing[INGREDIENTS].notna().mean().map("{:.0%}".format).to_dict())
    return ing


def family_scores(ing: pd.DataFrame, weights: dict, by: str | None = None) -> pd.Series:
    """Each ingredient as a percentile (0-1, ties averaged) among the families scored together (within `by` if
    given), then the weighted mean of the available ones: a family without an abstract is scored on the others."""
    w = pd.Series(weights, dtype=float)
    w = w[w > 0]
    cols = list(w.index)
    p = ing[cols].groupby(ing[by]).rank(pct=True) if by else ing[cols].rank(pct=True)
    return (p.fillna(0) * w).sum(axis=1) / (p.notna() * w).sum(axis=1)


def firm_scores(cohort: pd.DataFrame, fam_firm: pd.DataFrame, shrinkage: float) -> pd.DataFrame:
    """Quality: one row per firm with families in `cohort`; mean of each ingredient, share of families with a new CPC
    pair, and the mean family score (100 = average family of the cohort), shrunk towards 100 with weight `shrinkage`."""
    df = fam_firm.merge(cohort, left_on="docdb_family_id", right_index=True)
    g = df.groupby("firm")
    t = pd.DataFrame({"recent_families": g.docdb_family_id.nunique()})
    for k in INGREDIENTS:
        t[k] = g[k].mean()
    t["share_new_pair"] = g.new_pairs.apply(lambda s: (s > 0).mean())
    t["quality_raw"] = 100 * g.family_score.mean() / cohort.family_score.mean()
    n = t.recent_families
    t["quality"] = (n * t.quality_raw + shrinkage * 100) / (n + shrinkage)
    return t


def momentum(fam_firm: pd.DataFrame, first_publn_year: pd.Series, cutoff: int, recent_years: int, past_years: int,
             cap: float = 3.0, prior: float = 0.5) -> pd.DataFrame:
    """Recent filing rate of each firm (families first published per year, last `recent_years` years) against the rate
    expected from its own past (`past_years` before) grown at the sector's pace: (r + prior) / (p x sector + prior).
    1 = keeps pace with the sector, 0 = no recent family (stopped filing), capped at `cap` for newcomers."""
    r_lo, p_lo, p_hi = cutoff - recent_years + 1, cutoff - recent_years - past_years + 1, cutoff - recent_years
    y = fam_firm.docdb_family_id.map(first_publn_year)
    g = fam_firm.assign(r=y.between(r_lo, cutoff), p=y.between(p_lo, p_hi)).groupby("firm")[["r", "p"]].sum()
    r, p = g.r / recent_years, g.p / past_years
    R = first_publn_year.between(r_lo, cutoff).sum() / recent_years
    P = first_publn_year.between(p_lo, p_hi).sum() / past_years
    sector = R / P if P > 0 else 1.0
    m = ((r + prior) / (p * sector + prior)).where(r > 0, 0.0).clip(upper=cap)
    return pd.DataFrame({"recent_rate": r, "past_rate": p, "momentum": m})


def firm_table(cohort: pd.DataFrame, data: dict, cutoff: int, cfg=CONFIG, beta: float | None = None,
               shrink: float | None = None) -> pd.DataFrame:
    """Every firm of the sector: quality (from `cohort`), momentum at `cutoff`, and the future score
    (1 - beta) x quality + beta x 100 x momentum. A firm with no recent family has no evidence of vision: it is placed
    `inactive_gap` points below the lowest active firm (flag `active` = False)."""
    beta = cfg["momentum_weight"] if beta is None else beta
    shrink = cfg["shrinkage"] if shrink is None else shrink
    q = firm_scores(cohort, data["fam_firm"], shrink)
    m = momentum(data["fam_firm"], data["fam"].first_publn_year, cutoff, cfg["publication_years"],
                 cfg["momentum_past_years"], cfg["momentum_cap"])
    t = m.join(q, how="outer")
    t["recent_families"] = t.recent_families.fillna(0)
    t["momentum"] = t.momentum.fillna(0)
    t["active"] = t.recent_families > 0
    t["score"] = ((1 - beta) * t.quality + beta * 100 * t.momentum).where(t.active)
    t["score"] = t.score.fillna(t.score.min() - cfg["inactive_gap"])
    return t


def rank_desc(s: pd.Series) -> pd.Series:
    return s.rank(ascending=False, method="min")


# --------------------------------------------------------------------------- 5. back-test
def family_outcomes(data: dict, focal, T: int, horizon: int) -> pd.DataFrame:
    """What happened to each focal family in T+1..T+horizon."""
    focal = pd.Index(focal)
    out = pd.DataFrame(index=focal)
    f = data["fwd"]
    f = f[f.cited_family.isin(focal) & f.citing_year.between(T + 1, T + horizon)]
    out["forward_citations"] = f.groupby("cited_family").citing_family.nunique().reindex(focal, fill_value=0)
    nat = data["national"]
    out["new_offices"] = offices_published(nat, focal, T + horizon) - offices_published(nat, focal, T)
    nat = nat[nat.docdb_family_id.isin(focal)]
    out["granted"] = nat.groupby("docdb_family_id").granted.apply(lambda s: float((s == "Y").any())).reindex(focal)
    return out.astype(float)


def learn_weights(panel: pd.DataFrame, by: str = "cohort") -> pd.DataFrame:
    """Non-negative least squares of the target (mean of the outcome percentiles: later influence, globalization and
    success) on the ingredient percentiles, both within each cohort. Non-negative: an ingredient that does not help
    gets 0, never a negative weight that would be hard to defend. Weights sum to 1."""
    from scipy.optimize import nnls

    cols = [k for k in INGREDIENTS if panel[k].nunique() > 1]
    P = panel[cols].groupby(panel[by]).rank(pct=True).fillna(0.5)          # missing ingredient -> neutral
    Y = panel[OUTCOMES].groupby(panel[by]).rank(pct=True).mean(axis=1)
    ok = Y.notna()
    w, _ = nnls((P[ok] - 0.5).to_numpy(), (Y[ok] - Y[ok].mean()).to_numpy())
    w = pd.Series(w, index=cols)
    if w.sum() == 0:
        print("No ingredient predicts the outcomes on the tuning years: equal weights.")
        w[:] = 1.0
    return pd.DataFrame({"weight": (w / w.sum()).reindex(INGREDIENTS, fill_value=0.0),
                         "spearman_with_target": P[ok].corrwith(Y[ok]).reindex(INGREDIENTS)})


def correlation_table(df: pd.DataFrame, predictors: list[str], outcomes: list[str], n_boot: int, by: str = "cohort",
                      ours: str = "future_score", seed: int = 0) -> pd.DataFrame:
    """Spearman correlation of each predictor with each outcome, ranks taken WITHIN each cohort (so a year with more
    citations does not count as signal), pooled over cohorts; 95% bootstrap interval; interval of (ours - predictor):
    entirely above 0 = ours is better; top-10% lift = mean outcome of the top decile / mean outcome."""
    raw = df[predictors + outcomes].astype(float)
    R = raw.groupby(df[by]).rank(pct=True)
    point = R.corr().loc[predictors, outcomes]
    rng = np.random.default_rng(seed)
    boots = np.stack([R.iloc[rng.integers(0, len(R), len(R))].corr().loc[predictors, outcomes].to_numpy()
                      for _ in range(n_boot)]) if n_boot and len(R) > 2 else np.full((1, len(predictors), len(outcomes)), np.nan)
    i_ours = predictors.index(ours)
    rows = []
    for i, p in enumerate(predictors):
        top = R[p] >= 0.9
        kind = "ours" if p == ours else "baseline" if p in BASELINES + ["volume"] else "ingredient"
        for j, o in enumerate(outcomes):
            diff = boots[:, i_ours, j] - boots[:, i, j]
            rows.append(dict(predictor=p, kind=kind, outcome=o, spearman=point.loc[p, o],
                             ci_low=np.nanpercentile(boots[:, i, j], 2.5), ci_high=np.nanpercentile(boots[:, i, j], 97.5),
                             ours_minus_this_low=np.nanpercentile(diff, 2.5),
                             ours_minus_this_high=np.nanpercentile(diff, 97.5),
                             top10_lift=raw.loc[top, o].mean() / raw[o].mean() if raw[o].mean() else np.nan,
                             n=int(raw[[p, o]].notna().all(axis=1).sum())))
    return pd.DataFrame(rows)


def firm_panel(panel: pd.DataFrame, data: dict, years, cfg=CONFIG) -> pd.DataFrame:
    """One row per (T, firm with enough families published in T-1..T): its future score at T, and what followed."""
    ff, fam = data["fam_firm"], data["fam"]
    H = cfg["backtest_outcome_years"]
    y = ff.docdb_family_id.map(fam.first_publn_year)
    rows = []
    for T in years:
        c = panel[panel.cohort.isin([T - 1, T])]
        t = firm_table(c, data, T, cfg)
        t = t[t.recent_families >= cfg["min_recent_families"]]
        if t.empty:
            continue
        per = c.join(ff.set_index("docdb_family_id"), how="inner").groupby("firm")
        count = lambda rows_: rows_.groupby("firm").docdb_family_id.nunique().reindex(t.index, fill_value=0)
        rows.append(pd.DataFrame({
            "cohort": T, "future_score": t.score, "quality": t.quality, "momentum": t.momentum,
            "volume": count(ff[y <= T]),                                   # portfolio published by T (Ernst, 1998)
            "family_size": per.family_size.mean().reindex(t.index),
            "later_families": count(ff[y.between(T + 1, T + H)]),          # the firm's next families in the sector
            "forward_citations": per.forward_citations.mean().reindex(t.index),
        }))
    return pd.concat(rows) if rows else pd.DataFrame()


def backtest(data: dict, cfg=CONFIG) -> dict:
    """Score each family first published in T with the data up to T, for every T of `backtest_years`; learn the
    weights on T <= `tune_last_year`; judge them on the later years only."""
    lo, hi = cfg["backtest_years"]
    tune, H = cfg["tune_last_year"], cfg["backtest_outcome_years"]
    print(f"\n--- Back-test: families first published in {lo}-{hi}, each scored with the data up to its "
          f"publication year T, outcomes over T+1..T+{H}")
    parts = []
    for T in range(lo, hi + 1):
        c = score_cohort(data, T, cfg, n_years=1, verbose=False)
        if len(c):
            c = c.join(family_outcomes(data, c.index, T, H))
            mean = c.forward_citations.mean()
            c["forward_citations"] = c.forward_citations / mean if mean > 0 else 0.0   # relative to the same year
            parts.append(c)
    panel = pd.concat(parts)
    print(panel.groupby("cohort")[INGREDIENTS].apply(lambda d: d.notna().mean()).round(2)
          .assign(with_cpc=panel.groupby("cohort").cpc_groups.apply(lambda x: (x > 0).mean()).round(2),
                  families=panel.groupby("cohort").size()).to_string())

    if cfg["weights"] == "learned":
        weights_table = learn_weights(panel[panel.cohort <= tune])
        print(f"\nWeights learned on {lo}-{tune} ({(panel.cohort <= tune).sum():,} families):")
    else:
        w = pd.Series(cfg["weights"], dtype=float).reindex(INGREDIENTS, fill_value=0.0)
        weights_table = pd.DataFrame({"weight": w / w.sum()})
        print("\nFixed weights (config):")
    print(weights_table.round(3).to_string())
    weights = weights_table.weight[weights_table.weight > 0].to_dict()
    panel["family_score"] = family_scores(panel, weights, by="cohort")
    panel["future_score"] = panel.family_score

    test = panel[panel.cohort > tune]
    candidates = [k for k in INGREDIENTS if test[k].nunique() > 1]
    predictors = ["future_score"] + candidates
    tables = [
        correlation_table(test, predictors, OUTCOMES, cfg["bootstrap"]).assign(level="family", sample="test"),
        correlation_table(panel, predictors, OUTCOMES, cfg["bootstrap"]).assign(level="family", sample="all (in-sample)"),
    ]
    firms = firm_panel(panel, data, range(tune + 1, hi + 1), cfg)
    if len(firms) > 5:
        tables.append(correlation_table(firms, ["future_score", "quality", "momentum", "volume", "family_size"],
                                        ["later_families", "forward_citations"], cfg["bootstrap"])
                      .assign(level="firm", sample="test"))
    table = pd.concat(tables, ignore_index=True)

    print(f"\nTest years {tune + 1}-{hi}: {len(test):,} families, {len(firms)} firm-years "
          f"(>= {cfg['min_recent_families']} families). Spearman within each year:")
    for (level, sample), t in table.groupby(["level", "sample"], sort=False):
        if sample == "test":
            print(f"[{level}]\n" + t.pivot(index="predictor", columns="outcome", values="spearman")
                  .reindex(t.predictor.unique()).round(2).to_string() + "\n")
    verdict(table)
    return dict(panel=panel, weights=weights, weights_table=weights_table, table=table)


def verdict(table: pd.DataFrame) -> None:
    """Prints, on the test years, ours vs the best baseline for each outcome."""
    t = table[(table.level == "family") & (table["sample"] == "test")]
    print("Future score vs the best single baseline (test years; difference interval above 0 = we beat it):")
    for o in OUTCOMES:
        s = t[t.outcome == o].set_index("predictor")
        base = s[s.kind == "baseline"]
        if base.empty:
            continue
        b = base.spearman.idxmax()
        print(f"  {o:18s} ours {s.loc['future_score', 'spearman']:.2f} · best baseline {b} {base.loc[b, 'spearman']:.2f}"
              f" · difference 95% [{s.loc[b, 'ours_minus_this_low']:+.2f}, {s.loc[b, 'ours_minus_this_high']:+.2f}]"
              f" · top-10% lift {s.loc['future_score', 'top10_lift']:.2f}")


def plot_backtest(table: pd.DataFrame, path: Path, weights: pd.Series | None = None, subtitle: str | None = None) -> None:
    """Spearman correlation (dot) and 95% interval (line) of each predictor with each outcome, test years; ours
    highlighted, with a reference line at its value so "beats / ties / trails" reads at a glance. Labels carry the
    learned weight of each ingredient (w 0 = left out of the score)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    table = table[(table.level == "family") & (table["sample"] == "test")]
    ink, muted, grid, ours_c, ours_light, other_c = "#191919", "#666666", "#e5e5e5", "#257de0", "#a8c9f0", "#8c8c8c"
    titles = {"forward_citations": "Forward citations (5 y)", "new_offices": "New offices in the family",
              "granted": "Granted"}
    preds = list(table.drop_duplicates("predictor").predictor)[::-1]

    def label(p):
        name = p.replace("_", " ")
        if p == "future_score" or weights is None or p not in weights.index:
            return name
        return f"{name} · w {weights[p]:.2f}"

    fig, axes = plt.subplots(1, len(OUTCOMES), figsize=(11, 0.42 * len(preds) + 1.9), sharey=True)
    for ax, o in zip(np.atleast_1d(axes), OUTCOMES):
        t = table[table.outcome == o].set_index("predictor").reindex(preds)
        y = np.arange(len(preds))
        colors = [ours_c if p == "future_score" else other_c for p in preds]
        ax.axvline(t.loc["future_score", "spearman"], color=ours_light, linewidth=1.2, linestyle="--", zorder=1)
        ax.axvline(0, color=muted, linewidth=1, zorder=1)
        ax.hlines(y, t.ci_low, t.ci_high, colors=colors, linewidth=2, zorder=2)
        ax.scatter(t.spearman, y, s=56, color=colors, zorder=3, edgecolors="white", linewidths=1)
        ax.set_title(titles[o], fontsize=10, color=ink, loc="left")
        ax.grid(axis="x", color=grid, linewidth=0.8)
        ax.set_axisbelow(True)
        for side in ["top", "right", "left"]:
            ax.spines[side].set_visible(False)
        ax.tick_params(colors=muted, labelsize=9, length=0)
        ax.set_xlabel("Spearman correlation (within year)", fontsize=9, color=muted)
    ax0 = np.atleast_1d(axes)[0]
    ax0.set_yticks(np.arange(len(preds)))
    ax0.set_yticklabels([label(p) for p in preds], color=ink)
    ax0.get_yticklabels()[preds.index("future_score")].set_fontweight("bold")
    fig.suptitle("Back-test on unseen years: does the future score predict what happened next?", x=0.01, y=0.99,
                 ha="left", fontsize=12, color=ink)
    if subtitle:
        fig.text(0.01, 0.925, subtitle, ha="left", fontsize=9, color=muted)
    fig.tight_layout(rect=(0, 0, 1, 0.92 if subtitle else 0.96))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=200)
    plt.close(fig)


# --------------------------------------------------------------------------- 6. firms to score, robustness
def shortlist(by_size: pd.Index, cfg=CONFIG) -> list[str]:
    """The quadrant's firm list (config `present_score.firms_csv`, shared with Step 3); else the firms Step 3 scored;
    else the largest recent ones. The list comes first: Step 3 drops the firms with no family in its window (newcomers),
    and those are exactly the Visionaries the future score is for."""
    if cfg["firms_csv"] and Path(cfg["firms_csv"]).exists():
        return list(dict.fromkeys(firm_of(n) for n in pd.read_csv(cfg["firms_csv"]).firm.astype(str).str.strip()))
    if Path(cfg["present_csv"]).exists():
        return pd.read_csv(cfg["present_csv"]).firm.astype(str).tolist()
    print(f"No Step 3 scores ({cfg['present_csv']}): scoring the {cfg['n_firms']} firms with most recent families")
    return list(by_size[:cfg["n_firms"]])


def robustness(cohort: pd.DataFrame, data: dict, firms: list[str], weights: dict, cutoff: int,
               cfg=CONFIG) -> pd.DataFrame:
    """Rank of the shortlisted firms under other choices; prints the Spearman correlation with ours."""
    def ranks(w, **kw):
        c = cohort.assign(family_score=family_scores(cohort, w))
        return rank_desc(firm_table(c, data, cutoff, cfg, **kw).score.reindex(firms))

    out = {"ours": ranks(weights)}
    for k in weights:
        if len(weights) > 1:
            out[f"without {k}"] = ranks({j: v for j, v in weights.items() if j != k})
    out["equal weights"] = ranks({k: 1.0 for k in INGREDIENTS if cohort[k].nunique() > 1})
    for beta in [0.0, 0.3, 0.5]:
        if beta != cfg["momentum_weight"]:
            out[f"momentum weight {beta}"] = ranks(weights, beta=beta)
    out["no shrinkage"] = ranks(weights, shrink=0.0)
    out = pd.DataFrame(out)
    print("Spearman correlation with our ranking (1 = same order):")
    print(out.corr(method="spearman")["ours"].drop("ours").round(2).to_string())
    return out


# --------------------------------------------------------------------------- main
SHOW = ["recent_families", "quality", "momentum", "score", "rank", "first_sector_year", "share_new_pair"] + INGREDIENTS


def main(cfg=CONFIG, run_backtest: bool = True):
    family_ids = step3.load_family_ids(cfg["input_csv"])
    data = prepare(fetch_from_patstat(family_ids, cfg["env"], cfg["chunk"], bool(cfg["text_encoder"])), cfg)
    fam = data["fam"]
    print("\nFamilies per first publication year (last 8):")
    print(fam.first_publn_year.value_counts().sort_index().tail(8).astype(int).to_string())
    cutoff = int(cfg["data_cutoff"] or fam.first_publn_year.max())
    out = Path(cfg["output_csv"])
    out.parent.mkdir(parents=True, exist_ok=True)

    # 1. back-test first: it also learns the weights
    if run_backtest:
        bt = backtest(data, cfg)
        weights = bt["weights"]
        bt["table"].round(4).to_csv(out.with_name(out.stem + "_backtest.csv"), index=False)
        bt["weights_table"].round(4).to_csv(out.with_name(out.stem + "_weights.csv"), index_label="ingredient")
        n_test = (bt["panel"].cohort > cfg["tune_last_year"]).sum()
        subtitle = (f"Test years {cfg['tune_last_year'] + 1}-{cfg['backtest_years'][1]} · {n_test:,} families · "
                    f"weights learned on {cfg['backtest_years'][0]}-{cfg['tune_last_year']} · "
                    f"dashed line = future score · w = learned weight · 95% bootstrap intervals")
        plot_backtest(bt["table"], Path(cfg["figure"]), bt["weights_table"].weight, subtitle)
        print(f"Back-test tables next to {out}, figure {cfg['figure']}")
    elif cfg["weights"] == "learned":
        print("No back-test, so no learned weights: equal weights.")
        weights = {k: 1.0 for k in INGREDIENTS}
    else:
        weights = {k: v for k, v in cfg["weights"].items() if v > 0}

    # 2. today: every firm, then the shortlist
    cohort = score_cohort(data, cutoff, cfg, weights=weights)
    first_year = data["fam_firm"].assign(y=data["fam_firm"].docdb_family_id.map(fam.priority_year)) \
        .groupby("firm").y.min()
    everyone = firm_table(cohort, data, cutoff, cfg).assign(first_sector_year=first_year)
    everyone = everyone.sort_values("recent_families", ascending=False)
    enough = everyone.recent_families >= cfg["min_recent_families"]
    firms = shortlist(everyone.index[enough], cfg)

    missing = [f for f in firms if f not in everyone.index]
    if missing:
        print("Not found among the sector's applicants (check the label against outputs/tables/firm_list.csv):", missing)
    short = everyone.reindex(firms)
    short.index.name = "firm"
    short["score"] = short.score.fillna(everyone.score.min())     # firm not found at all: as an inactive firm
    short["active"] = short.active.fillna(False).astype(bool)
    if (~short.active).any():
        print(f"No family published in {cutoff - cfg['publication_years'] + 1}-{cutoff}, placed below every active "
              f"firm: {list(short.index[~short.active])}")
    short["rank"] = rank_desc(short.score).astype(int)
    short = short.sort_values("rank")
    visible = everyone[enough].copy()
    visible["rank"] = rank_desc(visible.score).astype(int)
    visible["in_shortlist"] = visible.index.isin(firms)

    short.round(4).to_csv(out)
    visible.sort_values("rank").round(4).to_csv(out.with_name(out.stem + "_all.csv"), index_label="firm")
    robustness(cohort, data, firms, weights, cutoff, cfg).to_csv(out.with_name(out.stem + "_robustness.csv"),
                                                                 index_label="firm")
    print(f"\nFuture score of the shortlist, saved to {out}:")
    print(short[SHOW].round(2).to_string())
    print("\nBest-scored firms OUTSIDE the shortlist (candidate Visionaries):")
    print(visible[~visible.in_shortlist].sort_values("rank").head(10)[SHOW[:7]].round(2).to_string())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Step 4 · future score of the sector's firms. "
                                     "Parameters come from config/sector.yaml; the options below override them once.")
    parser.add_argument("--config", default=CONFIG_PATH, help="YAML configuration (default: config/sector.yaml)")
    parser.add_argument("--input", help="CSV with a docdb_family_id column")
    parser.add_argument("--env", choices=["TEST", "PROD"])
    parser.add_argument("--cutoff", type=int, help="last publication year of the data (default: latest found)")
    parser.add_argument("--backtest-years", nargs=2, type=int, metavar=("FROM", "TO"))
    parser.add_argument("--tune-last", type=int, help="last year used to learn the weights")
    parser.add_argument("--weights", choices=["learned", "equal"])
    parser.add_argument("--encoder", help="'tfidf', a sentence-transformers model name, or 'none' to skip text")
    parser.add_argument("--no-backtest", action="store_true")
    args = parser.parse_args()

    cfg = build_config(args.config)
    overrides = {"input_csv": args.input, "env": args.env, "data_cutoff": args.cutoff,
                 "backtest_years": args.backtest_years, "tune_last_year": args.tune_last}
    cfg.update({k: v for k, v in overrides.items() if v is not None})
    if args.weights:
        cfg["weights"] = "learned" if args.weights == "learned" else {k: 1.0 for k in INGREDIENTS}
    if args.encoder:
        cfg["text_encoder"] = None if args.encoder == "none" else args.encoder
    main(cfg, run_backtest=not args.no_backtest)
