"""
Firm name harmonisation: from PATSTAT applicant names to firms
Team 27 · Utility-scale energy storage · client Enel

Two names become one firm only when the names themselves show it. Nothing is merged by hand, so a rename
(LSIS -> LS ELECTRIC) or a spin-off (LG CHEM -> LG ENERGY SOLUTION) stays two firms. Every rule is explained,
with its effect, in docs/harmonize_firms.md.

    0. clean       tutorial 1 methods A and B (cleanco, then the legal-form dictionary), after: upper case, accents
                   and full-width letters to ASCII, text in brackets dropped ("IHI (ISHIKAWAJIMA-HARIMA ...)" -> IHI)
    1. same key    the same cleaned name
    2. variant     same first word and number of words, the other words equal or abbreviated (IND = INDUSTRIES)
    3. shared id   same HAN or DOCDB id, and both names agree with the id's own name
    4. group name  the name contains another firm's group name: at the start, after a place word or after "OF"
                   ("NANJING POWER SUPPLY BRANCH OF STATE GRID JIANGSU ..." -> STATE GRID). A firm with a name that
                   contains a second group name is a possible joint venture and stays apart.

Input   outputs/tables/firm_names.csv, firm_name_families.csv (src/export_firm_names.py, on TIP)
        ../tutorial_1/PATSTAT_500_label_datav4.csv (gold standard of tutorial 1)
Output  outputs/tables/firm_map.csv (one row per psn_name, with the step and evidence of its merge)
        outputs/tables/firm_list.csv (one row per firm, distinct families)
Used by 03_present_score.py through firm_of().    Run from final/:  python src/harmonize_firms.py
"""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from math import comb
from pathlib import Path

import pandas as pd
from cleanco import basename                      # tutorial 1, method B (pip install cleanco)

from common import load_config

ROOT = Path(__file__).resolve().parents[1]        # final/
OUT = ROOT / "outputs/tables"
GOLD_CSV = ROOT.parent / "tutorial_1/PATSTAT_500_label_datav4.csv"

# ------------------------------------------------------------------------------------------- word lists
LEGAL_FORMS = {                                   # tutorial 1, method A (+ KGAA)
    "INC", "INCORPORATED", "CORP", "CORPORATION", "CO", "COMPANY", "LTD", "LIMITED", "LLC", "LP", "PLC", "GMBH",
    "AG", "KG", "MBH", "SE", "SA", "SAS", "SPA", "SRL", "BV", "NV", "AB", "AS", "ASA", "OY", "OYJ", "KK", "KABUSHIKI",
    "KAISHA", "LTDA", "PTY", "THE", "AKTIENGESELLSCHAFT", "GESELLSCHAFT", "KGAA",
}
CJK_FORMS = ("股份有限公司", "有限责任公司", "有限公司", "株式会社", "股份公司", "公司")   # legal forms in CJK script
ORG_WORDS = LEGAL_FORMS | {"GROUP", "HOLDING", "HOLDINGS", "OF", "AND", "INTERNATIONAL", "RESEARCH", "INSTITUTE",
                           "CENTER", "CENTRE", "BRANCH", "BUREAU", "CHINA"}
SECTOR_WORDS = set("""ELECTRIC ELECTRICAL ELECTRICITY ELECTRONIC ELECTRONICS POWER ENERGY GRID NEW STORAGE BATTERY
    SUPPLY GENERATION NUCLEAR WIND SOLAR HYDRO HYDROPOWER THERMAL TECHNOLOGY TECHNOLOGIES TECH SCIENCE ENGINEERING
    DESIGN DEVELOPMENT SYSTEM SYSTEMS SERVICE SERVICES SOLUTIONS EQUIPMENT INDUSTRIAL INDUSTRIES INDUSTRY
    MANUFACTURING AUTOMATION CONTROL SMART INTELLIGENT ECONOMIC TEST PLANNING CONSTRUCTION INVESTMENT MOTOR
    CONSULTING MATERIALS CHEMICAL PRODUCTS INNOVATION PLANT STATION LITHIUM HYDROGEN FUEL CELL PHOTOVOLTAIC WATER
    GAS OIL COAL CLEAN GREEN RENEWABLE AUTOMOBILE GLOBAL CITY COUNTY DISTRICT TRAINING MARKETING TECHNICAL
    AEROSPACE""".split())
PLACES = set("""CHINA NATIONAL JAPAN KOREA AMERICA USA EUROPE GERMANY EAST WEST NORTH SOUTH CENTRAL EASTERN WESTERN
    NORTHERN SOUTHERN NORTHEAST NORTHWEST SOUTHEAST SOUTHWEST INNER MONGOLIA BEIJING TIANJIN HEBEI JIBEI SHANXI
    LIAONING JILIN HEILONGJIANG SHANGHAI JIANGSU ZHEJIANG ANHUI FUJIAN JIANGXI SHANDONG HENAN HUBEI HUNAN GUANGDONG
    GUANGXI HAINAN CHONGQING SICHUAN GUIZHOU YUNNAN TIBET SHAANXI GANSU QINGHAI NINGXIA XINJIANG HONG KONG TAIWAN
    SHENZHEN GUANGZHOU NANJING HANGZHOU WUHAN CHENGDU XIAN SUZHOU HEFEI QINGDAO DALIAN SHENYANG XIAMEN NINGBO
    ZHENGZHOU CHANGSHA JINAN FUZHOU KUNMING NANCHANG HARBIN CHANGCHUN TAIYUAN LANZHOU GUIYANG NANNING ZHUHAI FOSHAN NINGDE
    WUXI CHANGZHOU NANTONG XUCHANG ZHUZHOU BAODING""".split())
GENERIC = ORG_WORDS | SECTOR_WORDS | PLACES       # words that cannot make a group name on their own
CJK = re.compile(r"[぀-ヿ㐀-䶿一-鿿가-힯豈-﫿]")   # Chinese, Japanese and Korean characters


# ------------------------------------------------------------------------------------------- 0 · cleaning a name
def normalise(name) -> str:
    """Full-width letters to ASCII, upper case, no apostrophes (XI'AN -> XIAN), no text in brackets."""
    s = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(name)).upper().replace("'", "")).strip()
    return re.sub(r"\s+", " ", re.sub(r"\(.*?\)", " ", s)).strip() or s


def clean_with_dictionary(name: str) -> str:
    """Tutorial 1 method A: letters and digits only (accents dropped: Č -> C), '&' read as AND, legal forms
    dropped at both ends."""
    ascii_name = unicodedata.normalize("NFKD", name.upper()).encode("ascii", "ignore").decode()
    words = re.sub(r"[^A-Z0-9 ]", " ", ascii_name.replace("&", " AND ")).split()
    while words and words[-1] in LEGAL_FORMS | {"AND"}:
        words.pop()
    while words and words[0] in LEGAL_FORMS | {"AND"}:
        words.pop(0)
    return " ".join(words)


def strip_cjk_forms(n: str) -> str:
    """A name without CJK legal forms at either end (株式会社ＩＨＩ -> IHI) and the ▲▼ marks of Japanese names."""
    n = n.replace("▲", "").replace("▼", "").strip()
    for _ in range(3):
        for f in CJK_FORMS:
            n = n.removeprefix(f).removesuffix(f).strip()
    return n


def latin_part(name) -> str | None:
    """The name in Latin letters. For a name in CJK script: the Latin name at its end, if it has a legal form (the
    Japanese office writes 'アリューム エナジー...ＡＬＬＵＭＥ ＥＮＥＲＧＹ ＰＴＹ ＬＴＤ'); otherwise None, because Latin
    letters inside a CJK name are not a name of their own (三星SDI is Samsung SDI, not SDI)."""
    n = normalise(name)
    if not CJK.search(n):
        return n
    core = strip_cjk_forms(n)
    if not CJK.search(core):                                  # TDK株式会社 -> TDK
        return core
    tail = core[max(m.end() for m in CJK.finditer(core)):]
    return tail if set(re.sub(r"[^A-Z0-9 ]", " ", tail).split()) & LEGAL_FORMS else None


def name_key(name) -> str:
    """Tutorial 1 method B (cleanco, then method A) on the Latin name; a CJK name keeps its own form."""
    latin = latin_part(name)
    if latin is None:
        return strip_cjk_forms(normalise(name))
    return clean_with_dictionary(basename(latin)) or latin


# ------------------------------------------------------------------------------------------- comparing names
def abbrev(x: str, y: str) -> bool:
    """Equal words, or one is a 3+ letter abbreviation of the other (IND / INDUSTRIES)."""
    short, long = sorted((x, y), key=len)
    return x == y or (len(short) >= 3 and long.startswith(short))


def starts_with(y: list, x: list) -> bool:
    """The words y begin with the words x: same first word, the next ones equal or abbreviated."""
    return len(y) >= len(x) > 0 and y[0] == x[0] and all(abbrev(a, b) for a, b in zip(y[1:], x[1:]))


def group_name(key: str) -> tuple | None:
    """The name a firm gives its subsidiaries: its key without organisational words at the end and CHINA at the
    start (CHINA HUANENG GROUP -> HUANENG). None if no word is distinctive (3+ letters, not generic)."""
    words = key.split()
    while words and words[-1] in ORG_WORDS:
        words.pop()
    while words and words[0] == "CHINA":
        words.pop(0)
    return tuple(words) if any(w not in GENERIC and len(w) >= 3 and not w.isdigit() for w in words) else None


def positions(words):
    """Where a group name may start: at the start, after a place word, after OF (or OF CHINA)."""
    yield 0
    if words and words[0] in PLACES:
        yield 1
    for i, w in enumerate(words):
        if w == "OF":
            yield i + 1
            if words[i + 1:i + 2] == ["CHINA"]:
                yield i + 2


def contains(h: tuple, g: tuple) -> bool:
    return any(h[k:k + len(g)] == g for k in range(len(h)))


# ------------------------------------------------------------------------------------------- the map
def build_map(names: pd.DataFrame) -> pd.DataFrame:
    """One row per psn_name: firm, step, evidence. Needs psn_name; uses families, han_id, han_name,
    doc_std_name_id and doc_std_name when present."""
    names = names.assign(families=names.get("families", 1))
    for col in ("han_id", "doc_std_name_id"):            # the export writes -1 for "no id"
        if col in names:
            names[col] = names[col].where(names[col] >= 0)
    fam = names.groupby("psn_name").families.sum()
    psn = sorted(fam.index)
    key = {n: name_key(n) for n in psn}

    parent, evidence = {n: n for n in psn}, {}           # union-find: every name points towards its firm

    def find(n):
        while parent[n] != n:
            n = parent[n]
        return n

    def merge(a, b, step, why):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
            evidence.setdefault(a, (step, why))

    # 1 · same key
    first = {}
    for n in psn:
        if key[n] in first:
            merge(n, first[key[n]], "1 same key", f"same cleaned name as '{first[key[n]]}'")
        first.setdefault(key[n], n)

    # 2 · spelling variant: compared only within the same first word and number of words
    buckets = defaultdict(list)
    for k, n in first.items():
        buckets[(k.split()[0], len(k.split()))].append(n)
    for ns in buckets.values():
        for i, a in enumerate(ns):
            for b in ns[i + 1:]:
                if len(key[a].split()) >= 2 and starts_with(key[a].split(), key[b].split()):
                    merge(a, b, "2 variant", f"spelling variant of '{b}'")

    # 3 · shared PATSTAT id: the names that agree with the id's own name
    for col, id_name in (("han_id", "han_name"), ("doc_std_name_id", "doc_std_name")):
        if col in names and id_name in names:
            for ident, rows in names.dropna(subset=[col, id_name]).groupby(col):
                id_words = name_key(rows[id_name].iloc[0]).split()
                agree = [n for n in sorted(set(rows.psn_name))
                         if starts_with(*sorted((key[n].split(), id_words), key=len, reverse=True))]
                for n in agree[1:]:
                    merge(n, agree[0], "3 shared id", f"same {col} {int(ident)} ('{rows[id_name].iloc[0]}') as '{agree[0]}'")

    # 4 · group names: from each name, and from its han_name when the HAN id belongs to that name alone
    aliases = {n: {key[n]} for n in psn}
    if "han_name" in names:
        alone = names.groupby("han_id").psn_name.transform("nunique") == 1
        for n, h in names.loc[alone, ["psn_name", "han_name"]].dropna().itertuples(index=False):
            aliases[n].add(name_key(h))
    groups = {}                                          # group name -> the firm with the shortest name that gives it
    for n in psn:
        for k in sorted(aliases[n]):
            g = group_name(k)
            if g and (g not in groups or len(key[n]) < len(key[groups[g]])):
                groups[g] = n
    by_first = defaultdict(list)
    for g in groups:
        by_first[g[0]].append(g)
    parts = {n: [clean_with_dictionary(p).split() for p in (latin_part(n) or "").split(",") if p.strip()] for n in psn}

    def found_in(n, anywhere=False):
        """(group name, part, word) of each group name in name n: at a group position, or anywhere."""
        hits = []
        for p, words in enumerate(parts[n]):
            for i in (range(len(words)) if anywhere else set(positions(words))):
                for g in by_first.get(words[i] if i < len(words) else None, []):
                    if words[i:i + len(g)] == list(g) and groups[g] != n:
                        hits.append((g, p, i))
        return hits

    group_of, second_groups = {}, {}
    for n in psn:
        hits = found_in(n)
        if not hits:
            continue
        g, p, i = min(hits, key=lambda h: (len(h[0]), h[1], h[2]))    # the shortest: STATE GRID, not STATE GRID JIANGSU
        group_of[n] = g
        others = sorted({" ".join(h) for h, q, j in found_in(n, anywhere=True)
                         if not (q == p and i <= j < i + len(g))       # not the group name itself
                         and h[0] not in PLACES                         # STATE GRID SHANGHAI ...: a place, not a group
                         and find(groups[h]) != find(n)                 # not a group name of its own firm
                         and not contains(h, g)})                       # not a longer name of the same group
        if others:
            second_groups[n] = others

    # a firm with a possible joint venture among its names stays apart
    joint_firms = {find(n) for n in second_groups}
    in_joint_firm = {n for n in psn if find(n) in joint_firms}     # fixed before the merges below
    heads = {}                                           # firm -> the group name that merged others into it
    for n, g in group_of.items():
        if n in in_joint_firm:
            if n in second_groups:
                evidence.setdefault(n, ("0 kept", f"possible joint venture: contains '{' '.join(g)}' and {second_groups[n]}"))
            continue
        heads[groups[g]] = min(heads.get(groups[g], g), g, key=len)
        merge(n, groups[g], "4 group name", f"contains the group name '{' '.join(g)}' of '{groups[g]}'")

    # the firm's label: the group name that merged it, else the key of its largest name
    members = defaultdict(list)
    for n in psn:
        members[find(n)].append(n)
    label = {}
    for ms in members.values():
        hs = [heads[m] for m in ms if m in heads]
        name = " ".join(min(hs, key=lambda g: (len(g), g))) if hs else key[max(ms, key=lambda m: (fam[m], m.isascii(), m))]
        label.update({m: name for m in ms})
    return pd.DataFrame({"psn_name": psn, "firm": [label[n] for n in psn], "families": [fam[n] for n in psn],
                         "step": [evidence.get(n, ("0 kept", ""))[0] for n in psn],
                         "evidence": [evidence.get(n, ("", ""))[1] for n in psn]})


def firm_of(psn_name) -> str:
    """The firm of one psn_name, from firm_map.csv (03_present_score.py); a name not in the map is its own firm."""
    if not hasattr(firm_of, "lookup"):
        m = pd.read_csv(OUT / "firm_map.csv")
        firm_of.lookup = dict(zip(m.psn_name, m.firm))
    return firm_of.lookup.get(psn_name) or name_key(psn_name)


# ------------------------------------------------------------------------------------------- evaluation (tutorial 1, 2.4)
def precision_recall_f1(gold_groups, predicted_groups) -> dict:
    """Pairwise precision, recall and F1 of a predicted grouping against the gold groups."""
    df = pd.DataFrame({"gold": list(gold_groups), "pred": list(predicted_groups)})
    pairs = lambda sizes: sum(comb(int(s), 2) for s in sizes)
    tp, tp_fp, tp_fn = pairs(df.groupby(["gold", "pred"]).size()), pairs(df.groupby("pred").size()), pairs(df.groupby("gold").size())
    p, r = (tp / tp_fp if tp_fp else 1.0), (tp / tp_fn if tp_fn else 1.0)
    return {"groups found": df.pred.nunique(), "precision": p, "recall": r, "F1": 2 * p * r / (p + r) if p + r else 0.0}


def evaluate_on_gold(path=GOLD_CSV) -> pd.DataFrame:
    gold = pd.read_csv(path).rename(columns={"comp": "psn_name", "Group": "gold"})
    ours = build_map(gold[["psn_name"]]).set_index("psn_name").firm
    methods = {"psn_name as it is": gold.psn_name,
               "A · dictionary": gold.psn_name.map(lambda n: clean_with_dictionary(normalise(n))),
               "B · cleanco": gold.psn_name.map(name_key),
               "ours (steps 1, 2, 4: the gold standard has no ids)": gold.psn_name.map(ours)}
    return pd.DataFrame({m: precision_recall_f1(gold.gold, p) for m, p in methods.items()}).T


# ------------------------------------------------------------------------------------------- main
def count_families(links: pd.DataFrame, by: str, window) -> pd.DataFrame:
    """Distinct families per psn_name or firm, in all years and in the scoring window."""
    in_window = links[links.priority_year.between(*window)]
    return pd.DataFrame({"families": links.groupby(by).docdb_family_id.nunique(),
                         "families_in_window": in_window.groupby(by).docdb_family_id.nunique()}).fillna(0).astype(int)


def main():
    fmap = build_map(pd.read_csv(OUT / "firm_names.csv"))
    links = pd.read_csv(OUT / "firm_name_families.csv")          # family x psn_name: a family counts once per firm
    links["firm"] = links.psn_name.map(fmap.set_index("psn_name").firm)
    window = load_config()["present_score"]["window"]
    fmap = (fmap.drop(columns="families").join(count_families(links, "psn_name", window), on="psn_name")
                .sort_values(["firm", "families"], ascending=[True, False]))
    flist = (fmap.groupby("firm").agg(n_names=("psn_name", "size"), names=("psn_name", lambda s: " | ".join(s.head(8))))
             .join(count_families(links, "firm", window)).sort_values("families", ascending=False).reset_index()
             [["firm", "n_names", "families", "families_in_window", "names"]])
    fmap.to_csv(OUT / "firm_map.csv", index=False)
    flist.to_csv(OUT / "firm_list.csv", index=False)

    pd.set_option("display.width", 200)
    print(f"{len(fmap):,} psn_names -> {len(flist):,} firms (saved to {OUT})")
    print("Names merged by each step:", fmap.step.value_counts().sort_index().to_dict(), "\n")
    print("Gold standard of tutorial 1:\n" + evaluate_on_gold().round(3).to_string(), "\n")
    print("Largest firms:\n" + flist.head(25).drop(columns="names").to_string(index=False), "\n")
    jv = fmap[fmap.evidence.str.startswith("possible joint venture")]
    print("Left apart, possible joint ventures:\n" + jv[["psn_name", "evidence"]].to_string(index=False))


if __name__ == "__main__":
    main()
