"""
Unit tests for the indicators (kickoff: tests/ unit tests for indicators). Run from final/: pytest tests/

Tested now: the name harmonisation (each step on a small hand-made example) and its evaluation metric.
To add as each step is written:
    Step 2   HHI / CR4 on a hand-computed example; entrant = first patent ever in the year
    Step 3   normalise_citations (1 = cohort mean, small cohorts use the year mean); success on decided filings only
    Step 4   originality = 1 - sum(s^2) on a hand-computed example; a CPC pair seen before is not novel
    Step 5   quadrant labels at the cut-off
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from harmonize_firms import build_map, precision_recall_f1  # noqa: E402


def firms_of(names, **ids):
    df = pd.DataFrame({"psn_name": names, "families": 1, **ids})
    return build_map(df).set_index("psn_name").firm.to_dict()


def test_pairwise_f1_tutorial_example():
    """Tutorial 1, section 2.4: {NOKIA, NOKIA CORP, NOKIA OYJ} + NOKIAN TYRES all merged -> P 0.5, R 1, F1 0.67."""
    r = precision_recall_f1([1, 1, 1, 2], ["N", "N", "N", "N"])
    assert r["precision"] == 0.5 and r["recall"] == 1.0 and round(r["F1"], 2) == 0.67


def test_same_key_and_variant():
    f = firms_of(["LITHIUM ENERGY AND POWER & COMPANY", "LITHIUM ENERGY & POWER & COMPANY",
                  "DOOSAN HEAVY INDUSTRIES & CONSTRUCTION COMPANY", "DOOSAN HEAVY IND. & CONSTRUCTION"])
    assert f["LITHIUM ENERGY AND POWER & COMPANY"] == f["LITHIUM ENERGY & POWER & COMPANY"]          # step 1
    assert f["DOOSAN HEAVY INDUSTRIES & CONSTRUCTION COMPANY"] == f["DOOSAN HEAVY IND. & CONSTRUCTION"]  # step 2


def test_shared_id_needs_name_agreement():
    f = firms_of(["GS YUASA", "GS YUASA INTERNATIONAL", "TOSHIBA CORPORATION", "DENSO CORPORATION"],
                 doc_std_name_id=[1, 1, 2, 2], doc_std_name=["GS YUASA CORP"] * 2 + ["TOSHIBA KK"] * 2)
    assert f["GS YUASA"] == f["GS YUASA INTERNATIONAL"]
    assert f["TOSHIBA CORPORATION"] != f["DENSO CORPORATION"]          # same id, unrelated names: not merged


def test_missing_id_is_not_a_shared_id():
    """The export writes -1 when a name has no HAN / DOCDB id: two such names do not share an id."""
    names = ["GLOBAL ENERGY COMPANY", "GLOBAL ENERGY STORAGE COMPANY"]   # generic words: only step 3 can merge them
    f = firms_of(names, han_id=[-1, -1], han_name=["", ""], doc_std_name_id=[-1, -1], doc_std_name=["", ""])
    assert f[names[0]] != f[names[1]]
    f = firms_of(names, han_id=[7, 7], han_name=["GLOBAL ENERGY CO"] * 2)
    assert f[names[0]] == f[names[1]]


def test_co_owned_family_counts_once_per_firm():
    """A family filed under two names of one firm is one family of that firm (firm_list.csv)."""
    from harmonize_firms import count_families
    links = pd.DataFrame({"docdb_family_id": [1, 1, 2, 3], "priority_year": [2012, 2012, 2021, 2015],
                          "firm": ["STATE GRID", "STATE GRID", "STATE GRID", "HITACHI"]})
    c = count_families(links, "firm", (2010, 2019))
    assert c.loc["STATE GRID"].tolist() == [2, 1] and c.loc["HITACHI"].tolist() == [1, 1]


def test_group_name_positions_and_joint_ventures():
    f = firms_of(["STATE GRID CORPORATION OF CHINA", "STATE GRID JIANGSU ELECTRIC POWER COMPANY",
                  "NANJING POWER SUPPLY BRANCH OF STATE GRID JIANGSU ELECTRIC POWER COMPANY",
                  "CHINA HUANENG GROUP CORPORATION", "SICHUAN HUANENG KANGDING HYDROPOWER COMPANY",
                  "CHINA SALT HUANENG ENERGY STORAGE TECHNOLOGY COMPANY",
                  "TOSHIBA CORPORATION", "MITSUBISHI ELECTRIC CORPORATION",
                  "TOSHIBA MITSUBISHI-ELECTRIC INDUSTRIAL SYSTEM CORPORATION",
                  "EAST GROUP", "EAST CHINA ELECTRIC POWER RESEARCH INSTITUTE COMPANY"])
    assert f["NANJING POWER SUPPLY BRANCH OF STATE GRID JIANGSU ELECTRIC POWER COMPANY"] == "STATE GRID"   # after OF
    assert f["SICHUAN HUANENG KANGDING HYDROPOWER COMPANY"] == "HUANENG"                                  # after a place
    assert f["CHINA SALT HUANENG ENERGY STORAGE TECHNOLOGY COMPANY"] != "HUANENG"                         # not a position
    assert f["TOSHIBA MITSUBISHI-ELECTRIC INDUSTRIAL SYSTEM CORPORATION"] not in ("TOSHIBA", "MITSUBISHI ELECTRIC")
    assert f["EAST CHINA ELECTRIC POWER RESEARCH INSTITUTE COMPANY"] != f["EAST GROUP"]                   # EAST is generic


def test_catl_city_prefix_is_merged():
    """NINGDE is the Fujian city in CATL's Chinese name: rule 4 (group name after a place word) merges the two."""
    f = firms_of(["CONTEMPORARY AMPEREX TECHNOLOGY COMPANY", "NINGDE CONTEMPORARY AMPEREX TECHNOLOGY",
                  "JIANGSU CORE-CIRCLES AMPEREX TECHNOLOGY COMPANY"])
    assert f["NINGDE CONTEMPORARY AMPEREX TECHNOLOGY"] == f["CONTEMPORARY AMPEREX TECHNOLOGY COMPANY"]
    assert f["JIANGSU CORE-CIRCLES AMPEREX TECHNOLOGY COMPANY"] != f["CONTEMPORARY AMPEREX TECHNOLOGY COMPANY"]


def test_no_merge_without_evidence_in_the_names():
    f = firms_of(["PANASONIC CORPORATION", "SANYO ELECTRIC COMPANY"])     # owned by Panasonic, but nothing shows it
    assert f["SANYO ELECTRIC COMPANY"] != f["PANASONIC CORPORATION"]


def test_latin_letters_inside_a_cjk_name_are_not_a_name():
    f = firms_of(["三星SDI株式会社", "SDI CORPORATION", "LG电子株式会社", "LG伊诺特有限公司", "ＴＤＫ株式会社", "TDK CORPORATION",
                  "テンポラル・パワー・リミテッドＴＥＭＰＯＲＡＬ ＰＯＷＥＲ ＬＴＤ．", "TEMPORAL POWER"])
    assert f["三星SDI株式会社"] != f["SDI CORPORATION"]                   # Samsung SDI, not the Italian SDI
    assert f["LG电子株式会社"] != f["LG伊诺特有限公司"]                     # LG Electronics, LG Innotek
    assert f["ＴＤＫ株式会社"] == f["TDK CORPORATION"]                    # only a legal form in CJK script
    assert f["テンポラル・パワー・リミテッドＴＥＭＰＯＲＡＬ ＰＯＷＥＲ ＬＴＤ．"] == f["TEMPORAL POWER"]   # JP office: Latin name at the end


def test_shared_id_whose_name_contradicts_is_not_evidence():
    """HAN 7569 'SAMSUNG ELECT CO LTD' also holds SAMSUNG SDI: it confirms Samsung Electronics, not Samsung SDI
    (Samsung SDI may still join the SAMSUNG group name in step 4, but not through the shared id)."""
    df = pd.DataFrame({"psn_name": ["SAMSUNG CORPORATION", "SAMSUNG ELECTRONICS COMPANY", "SAMSUNG SDI COMPANY"],
                       "han_id": [7569] * 3, "han_name": ["SAMSUNG ELECT CO LTD"] * 3})
    m = build_map(df).set_index("psn_name")
    assert m.firm["SAMSUNG CORPORATION"] == m.firm["SAMSUNG ELECTRONICS COMPANY"]
    assert m.step["SAMSUNG SDI COMPANY"] != "3 shared id"


def test_a_firm_with_a_joint_venture_name_stays_apart():
    tmeic = ["TOSHIBA MITSUBISHI ELEC", "TOSHIBA MITSUBISHI-ELECTRIC INDUSTRIAL SYSTEM CORPORATION"]   # same DOCDB id
    f = firms_of(["TOSHIBA CORPORATION", "MITSUBISHI ELECTRIC CORPORATION", *tmeic,
                  "STATE GRID CORPORATION OF CHINA", "STATE GRID JIANGSU ELECTRIC POWER COMPANY", "ELECTRIC POWERKEEPER GROUP COMPANY",
                  "THE AEROSPACE CORPORATION", "SHANGHAI AEROSPACE POWER TECHNOLOGY COMPANY"],
                 doc_std_name_id=[1, 2, 3, 3, 4, 5, 6, 7, 8],
                 doc_std_name=["", "", "TOSHIBA MITSUBISHI ELEC", "TOSHIBA MITSUBISHI ELEC", "", "", "", "", ""])
    assert f[tmeic[0]] == f[tmeic[1]] and f[tmeic[0]] not in ("TOSHIBA", "MITSUBISHI ELECTRIC")
    assert f["STATE GRID JIANGSU ELECTRIC POWER COMPANY"] == "STATE GRID"          # POWER is not POWERKEEPER
    assert f["SHANGHAI AEROSPACE POWER TECHNOLOGY COMPANY"] != f["THE AEROSPACE CORPORATION"]   # AEROSPACE is generic


def test_renames_and_spin_offs_stay_separate():
    """Only the names are evidence: a rename or a spin-off is not visible in them, so it is not merged."""
    f = firms_of(["LSIS COMPANY", "LS ELECTRIC COMPANY", "LG CHEM", "LG ENERGY SOLUTION"])
    assert f["LSIS COMPANY"] != f["LS ELECTRIC COMPANY"]
    assert f["LG CHEM"] != f["LG ENERGY SOLUTION"]


def test_brackets_and_accents_are_cleaned():
    """PATSTAT writes some names as 'ABBREVIATION (FULL NAME)', or adds a city in brackets; accents are dropped."""
    f = firms_of(["IHI CORPORATION", "IHI (ISHIKAWAJIMA-HARIMA HEAVY INDUSTRIES)",
                  "GOODWE (JIANGSU) POWER SUPPLY TECHNOLOGY", "GOODWE POWER SUPPLY TECHNOLOGY",
                  "ČESKA ENERGETICKO-AUDITORSKA SPOLEČNOST", "CESKA ENERGETICKO AUDITORSKA SPOLECNOST"])
    assert f["IHI (ISHIKAWAJIMA-HARIMA HEAVY INDUSTRIES)"] == f["IHI CORPORATION"] == "IHI"
    assert f["GOODWE (JIANGSU) POWER SUPPLY TECHNOLOGY"] == f["GOODWE POWER SUPPLY TECHNOLOGY"]
    assert f["ČESKA ENERGETICKO-AUDITORSKA SPOLEČNOST"] == f["CESKA ENERGETICKO AUDITORSKA SPOLECNOST"]


def test_deterministic():
    names = ["STATE GRID CORPORATION OF CHINA", "STATE GRID HUNAN ELECTRIC POWER COMPANY", "HITACHI", "HITACHI POWER SOLUTIONS COMPANY"]
    assert firms_of(names) == firms_of(list(reversed(names)))


# --------------------------------------------------------------------------- Step 4 · future score
import importlib  # noqa: E402

import numpy as np  # noqa: E402

fs = importlib.import_module("04_future_score")        # module name starts with a digit


def test_originality_hand_example():
    """Family 1 cites A (H01M), B (H02J) and C (H01M + H02J, half each): shares 0.5 / 0.5 -> 1 - 0.5 = 0.5,
    times N/(N-1) = 3/2 -> 0.75. Family 2 cites one family only: below min_cited -> missing."""
    back = pd.DataFrame({"family": [1, 1, 1, 2], "cited_family": [10, 11, 12, 10]})
    cited = pd.DataFrame({"cited_family": [10, 11, 12, 12, 12], "cpc4": ["H01M", "H02J", "H01M", "H02J", "Y02E"]})
    o = fs.originality(back, cited, [1, 2], min_cited=2)
    assert abs(o[1] - 0.75) < 1e-12 and np.isnan(o[2])


def test_a_cpc_pair_seen_before_is_not_novel():
    """2010: {a, b}. 2012: {a, b, c} -> ab seen in 2010, ac and bc new = 2; {a, c} in the same year 2012 -> new = 1
    (same-year families are not earlier). One code only: 0."""
    fam_cpc = pd.DataFrame({"docdb_family_id": [1, 1, 2, 2, 2, 3, 3, 4], "code": list("ababcaca")})
    year = pd.Series({1: 2010, 2: 2012, 3: 2012, 4: 2012})
    r = fs.recombination(fam_cpc, year, known=[1, 2, 3, 4], focal=[2, 3, 4])
    assert r.new_pairs.to_dict() == {2: 2.0, 3: 1.0, 4: 0.0}
    assert abs(r.recombination[2] - 2 / 3) < 1e-12 and r.recombination[3] == 1.0 and r.recombination[4] == 0.0


def test_hot_subfield_is_growth_relative_to_the_sector():
    """window 1: sector 2 -> 3 families, group A 1 -> 2, group B 1 -> 1. A focal family in A and B takes A:
    log(3/2) - log(4/3) = log(9/8). A group never seen: missing."""
    fam_cpc = pd.DataFrame({"docdb_family_id": [1, 2, 3, 4, 5, 6, 6, 7], "code": list("BAAABABC")})
    year = pd.Series({1: 2019, 2: 2019, 3: 2020, 4: 2020, 5: 2020, 6: 2022, 7: 2022})
    h = fs.hot_subfield(fam_cpc, year, known=[1, 2, 3, 4, 5, 6, 7], focal=[6, 7], last_complete=2020,
                        window=1, min_families=2)
    assert abs(h[6] - np.log(9 / 8)) < 1e-12 and np.isnan(h[7])


def test_text_novelty_zero_for_a_copy_of_prior_art():
    texts = pd.Series({1: "vanadium redox flow battery electrolyte membrane",
                       2: "compressed air energy storage cavern turbine",
                       3: "vanadium redox flow battery electrolyte membrane",      # copy of 1
                       4: "superconducting magnetic coil flywheel"})               # no word shared with the past
    year = pd.Series({1: 2015, 2: 2015, 3: 2016, 4: 2016})
    n = fs.text_novelty(texts, year, known=[1, 2, 3, 4], focal=[3, 4], lookback=5, top_k=1)
    assert n[3] < 1e-9 and abs(n[4] - 1) < 1e-9


def test_as_of_hides_what_was_published_after_the_cutoff():
    """Family 1 is published in 2016 with code A and one citation; in 2019 an EP member adds code B, a citation and an
    English abstract. Seen at 2016: A and one citation, no abstract. Seen at 2019: everything."""
    data = {"cpc_app": pd.DataFrame({"docdb_family_id": [1, 1], "code": ["A", "B"], "year": [2016, 2019]}),
            "back": pd.DataFrame({"family": [1, 1], "cited_family": [10, 11], "year": [2016, 2019]}),
            "abstracts": pd.DataFrame({"docdb_family_id": [1], "year": [2019], "abstract": ["flow battery"]})}
    then, now = fs.as_of(data, 2016), fs.as_of(data, 2019)
    assert then["fam_cpc"].code.tolist() == ["A"] and then["back"].cited_family.tolist() == [10]
    assert then["texts"].empty and len(now["fam_cpc"]) == 2 and len(now["back"]) == 2 and len(now["texts"]) == 1


def test_family_score_uses_the_available_ingredients():
    ing = pd.DataFrame({"a": [1.0, 2.0], "b": [np.nan, 5.0]}, index=[1, 2])
    s = fs.family_scores(ing, {"a": 0.5, "b": 0.5})
    assert s[1] == 0.5 and s[2] == 1.0          # family 1: percentile of a only (0.5); family 2: (1 + 1) / 2


def test_firm_quality_shrinks_small_portfolios_towards_100():
    cohort = pd.DataFrame({k: 0.0 for k in fs.INGREDIENTS + ["new_pairs"]} | {"family_score": [0.9, 0.1, 0.5, 0.5]},
                          index=[1, 2, 3, 4])
    owners = pd.DataFrame({"docdb_family_id": [1, 2, 3, 4], "firm": ["X", "Y", "Y", "Y"]})
    t = fs.firm_scores(cohort, owners, shrinkage=3)
    assert abs(t.loc["X", "quality_raw"] - 180) < 1e-9 and abs(t.loc["X", "quality"] - (180 + 300) / 4) < 1e-9


def test_momentum_zero_when_stopped_and_capped_for_newcomers():
    """Cutoff 2026, recent = 2025-2026, past = 2021-2024. A: 1 family a year throughout; B: only past families
    (stopped); C: 2 recent, no past (newcomer). Sector: recent 4/2 = 2 a year, past 6/4 = 1.5 -> grows x 4/3."""
    publ = pd.Series({1: 2025, 2: 2026, 3: 2021, 4: 2022, 5: 2023, 6: 2024, 7: 2022, 8: 2023, 9: 2025, 10: 2026})
    owners = pd.DataFrame({"docdb_family_id": publ.index, "firm": list("AAAAAABBCC")})
    m = fs.momentum(owners, publ, cutoff=2026, recent_years=2, past_years=4, cap=3).momentum
    assert m["B"] == 0 and m["C"] == 3 and abs(m["A"] - 1.5 / (1 * 4 / 3 + 0.5)) < 1e-12


def synthetic_sector(n=600, seed=1):
    """Fake tables with the shapes prepare() returns, to run Step 4 end to end without PATSTAT."""
    rng = np.random.default_rng(seed)
    ids = np.arange(1, n + 1)
    prio = rng.integers(2005, 2026, n)
    fam = pd.DataFrame({"priority_year": prio, "first_publn_year": prio + rng.integers(1, 3, n)},
                       index=pd.Index(ids, name="docdb_family_id")).astype(float)
    groups = [f"H01M{i}" for i in range(60)]          # enough groups that some pairs are still new in 2014-2015
    publ = fam.first_publn_year.to_dict()
    cpc_app = pd.DataFrame([(f, g, publ[f] + rng.choice([0, 0, 0, 3]))   # some codes arrive with a later member
                            for f in ids for g in rng.choice(groups, rng.integers(1, 5), replace=False)],
                           columns=["docdb_family_id", "code", "year"]).groupby(["docdb_family_id", "code"]).year.min() \
        .reset_index()
    offices = ["CN", "EP", "US", "JP", "KR"]
    national = pd.DataFrame([(f, o, prio[f - 1] + d, prio[f - 1] + d + 1, rng.choice(["Y", "N"]))
                             for f in ids for o in rng.choice(offices, rng.integers(1, 4), replace=False)
                             for d in [rng.integers(0, 5)]],
                            columns=["docdb_family_id", "appln_auth", "appln_filing_year", "earliest_publn_year",
                                     "granted"])
    fam_firm = pd.DataFrame({"docdb_family_id": ids, "firm": rng.choice([f"FIRM {i}" for i in range(8)], n)})
    back = pd.DataFrame([(f, c, publ[f] + rng.choice([0, 0, 2])) for f in ids
                         for c in rng.choice(np.arange(10_000, 10_100), rng.integers(0, 6))],
                        columns=["family", "cited_family", "year"]).groupby(["family", "cited_family"]).year.min() \
        .reset_index()
    cited_cpc = pd.DataFrame({"cited_family": np.arange(10_000, 10_100),
                              "cpc4": rng.choice(["H01M", "H02J", "F03G", "Y02E"], 100)})
    citing = rng.choice(ids, 3 * n)
    cited = rng.choice(ids, 3 * n)
    fwd = pd.DataFrame({"citing_family": citing, "cited_family": cited,
                        "citing_year": fam.first_publn_year.reindex(citing).to_numpy()})
    fwd = fwd[fwd.citing_year > fam.first_publn_year.reindex(cited).to_numpy()]
    words = [f"w{i}" for i in range(60)]
    abstracts = pd.DataFrame({"docdb_family_id": ids, "year": [publ[f] for f in ids],
                              "abstract": [" ".join(rng.choice(words, 12)) for _ in ids]})
    return dict(fam=fam, cpc_app=cpc_app, national=national, fam_firm=fam_firm, back=back, cited_cpc=cited_cpc,
                fwd=fwd, abstracts=abstracts)


def test_future_score_end_to_end_on_synthetic_data(tmp_path):
    data = synthetic_sector()
    cfg = dict(fs.CONFIG, bootstrap=20, text_encoder="tfidf", min_recent_families=2, weights="learned",
               backtest_years=[2012, 2018], tune_last_year=2015)
    bt = fs.backtest(data, cfg)
    t = bt["table"]
    assert set(t.outcome) >= set(fs.OUTCOMES) and "future_score" in set(t.predictor)
    assert t.spearman.dropna().between(-1, 1).all() and (t.level == "firm").any()
    assert abs(bt["weights_table"].weight.sum() - 1) < 1e-9 and (bt["weights_table"].weight >= 0).all()
    fs.plot_backtest(t, tmp_path / "bt.png", bt["weights_table"].weight, "test subtitle")
    assert (tmp_path / "bt.png").stat().st_size > 0

    cohort = fs.score_cohort(data, 2026, cfg, weights=bt["weights"], verbose=False)
    assert len(cohort) and cohort.family_score.between(0, 1).all()
    firms = fs.firm_table(cohort, data, 2026, cfg)
    assert firms.score.notna().all() and (firms.loc[firms.recent_families == 0, "momentum"] == 0).all()
    if (~firms.active).any():                                    # inactive firms rank below every active one
        assert firms.score[~firms.active].max() < firms.score[firms.active].min()
    fs.robustness(cohort, data, list(firms.index[firms.recent_families > 0]), bt["weights"], 2026, cfg)
