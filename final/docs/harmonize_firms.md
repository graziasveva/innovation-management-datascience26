# Technical appendix · Firm name harmonisation

Code: `src/harmonize_firms.py` · Input: `outputs/tables/firm_names.csv` and `outputs/tables/firm_name_families.csv` (from `src/export_firm_names.py`, PATSTAT PROD, family list `data/dataset_V6.csv`) · Output: `outputs/tables/firm_map.csv` (one row per name, with the step and evidence of its merge), `outputs/tables/firm_list.csv` (one row per firm) · Tests: `tests/test_indicators.py`

## 1. Problem

The present score ranks firms, but PATSTAT records applicant names. The sector's applicant companies carry 5,336 standardised names (`psn_name`), and one company can appear under hundreds of them: State Grid alone has 563. If each name counted as a firm, large groups would be split into many small ones, and the ranking would compare fragments of companies.

## 2. Principle: the names are the evidence

Two names become one firm only when **the names themselves** show that they belong together. **Nothing is merged by hand.**

- **Hand merges would be impossible to apply evenly.** We cannot track every rename, spin-off and merger among 5,336 names, and merging only the few we happen to know would treat firms unequally. An earlier version had four sourced manual merges (e.g. LSIS → LS ELECTRIC) and one sourced exception for Samsung; we removed them for this reason.
- **The method stays the tutorial's method.** It is tutorial 1's methods A and B, plus a few general naming rules. Each rule applies to every name in the same way and can be tested on the tutorial's gold standard (Section 6).

The consequence is that renames, spin-offs and mergers stay separate firms (Section 5).

## 3. Starting point

- **`psn_name`, as in the tutorials.** `psn_name` is the EEE-PPAT standardised name. It already merges many spellings, so it is less fragmented than `han_name` (5,336 vs 6,004 distinct names). We never use `person_name`, the name exactly as printed on the document.
- **Companies only.** `export_firm_names.py` keeps applicants whose `psn_sector` contains COMPANY, the same filter as the scoring.
- **Ids and alternative names.** For each `psn_name`, the export also gives its OECD HAN id and name (`han_id`, `han_name`) and its DOCDB standard name (`doc_std_name_id`, `doc_std_name`). Step 3 uses them, and Step 4 uses `han_name`. The export writes -1 for a missing id, and a missing id is never treated as a shared one.

## 4. Method

| Step | Rule | Example | Names merged |
|---|---|---|---:|
| 0 · Clean | tutorial 1 method B (`cleanco`), then method A (legal-form dictionary), after normalising the text | *THE AES CORPORATION* → *AES* | — |
| 1 · Same key | the same cleaned name | *AES CORPORATION, THE* = *THE AES CORPORATION* | 48 |
| 2 · Variant | same first word and number of words; the other words equal or abbreviated | *DOOSAN HEAVY IND. & CONSTRUCTION* = *DOOSAN HEAVY INDUSTRIES & CONSTRUCTION COMPANY* | 36 |
| 3 · Shared id | same HAN or DOCDB id, and both names agree with the id's own name | *TOSHIBA MITSUBISHI ELEC* = *TOSHIBA MITSUBISHI-ELECTRIC INDUSTRIAL SYSTEM CORPORATION* | 14 |
| 4 · Group name | the name contains another firm's group name, at a position where a parent's name appears | *NANJING POWER SUPPLY BRANCH OF STATE GRID JIANGSU …* → STATE GRID | 918 |

**Result:**
- 5,336 names become **4,312 firms**.
- All 17 firms in `config/firms_to_score.csv` are in the firm list.
- 163 firms have at least `min_families` = 5 families in the scoring window (2010–2019).

The steps are applied in this order. A name joins a firm when any step links it to any of the firm's names (union-find). The result does not depend on the order of the input (`test_deterministic`).

Each subsection below explains one decision. Where it says "without this rule", that is what we measured when we removed the rule from the final version, on V6 and on the gold standard.

### Step 0 · Cleaning a name

1. **Upper case, and full-width letters to ASCII** (Unicode NFKC). The Japanese office writes Latin names in full width (*ＴＤＫ*), so without this *ＴＤＫ* and *TDK* would differ.
2. **Apostrophes removed**, so that *XI'AN* = *XIAN*, the city.
3. **Text in brackets removed.** PATSTAT writes some names as "abbreviation (full name)", such as *IHI (ISHIKAWAJIMA-HARIMA HEAVY INDUSTRIES)* or *CNPC (CHINA NATIONAL PETROLEUM CORPORATION)*, and Chinese names often carry their city in brackets, as in *GOODWE (JIANGSU) POWER SUPPLY TECHNOLOGY*.
   - **Origin:** the rule comes from a team member's attempt (tutorial 1, notebook 11).
   - **Effect:** it creates 14 merges, all of which we checked by hand. Among them, Sungrow joins its Hefei and Shanghai subsidiaries (219 families), the CNPC units join CNPC, NTT DOCOMO joins NTT, and the city variants of GoodWe, Aiswei and Livesine merge. One firm of 1 family is split (*CCCC TIANJIN DREDGING*). F1 on the gold standard is unchanged.
   - **Cost:** sometimes the bracket holds the information. In the gold standard, *ADVANCE TRANSFORMER (A DIVISION OF PHILIPS …)* loses its link to Philips. We accept this because on our data the rule only helps.
4. **Accents removed** (Unicode NFKD, then ASCII), so that *ČESKÁ* = *CESKA*.
   - **Origin:** another team member's attempt.
   - **Why it is needed:** without it, method A deleted the letter itself, giving *ESKA*. On V6 it merges one name.
5. **Tutorial 1 method B, then method A.** `cleanco` removes legal forms, also abbreviated ones with dots (*S.p.A.*, *N.V.*). Method A then keeps only letters and digits, reads *&* as AND, and removes the legal-form words of the tutorial's list, plus KGAA, at both ends of the name.

**Names in Chinese, Japanese or Korean script (CJK).** 70 names are written only in CJK script.
- **The key is the whole name**, without its CJK legal form (*株式会社*, *有限公司*, …). Latin letters inside such a name are not a name of their own: *三星SDI株式会社* is Samsung SDI, not the Italian *SDI CORPORATION*, and *LG电子* (LG Electronics) is not *LG伊诺特* (LG Innotek).
- **One exception.** The Japanese office writes the applicant's Latin name after the Japanese one, e.g. *アリューム エナジー ピーティーワイ リミテッドＡＬＬＵＭＥ ＥＮＥＲＧＹ ＰＴＹ ＬＴＤ*. When a name ends in a Latin part that has a legal form, that part is the key. Without this exception, 17 names (25 families) stay apart from their Latin firm, among them LS ELECTRIC's and NEC's Japanese names.
- **Their own group names.** A CJK name gives no group name in Step 4, and no group name is searched for inside it.

### Step 1 · Same key

Two names with the same cleaned name are one firm.

### Step 2 · Spelling variant

Two names with the same first word and the same number of words are one firm when every other word is equal or a 3+ letter abbreviation of the other: *IND.* = *INDUSTRIES*, *ELEC* = *ELECTRIC*.

- **The first word must match exactly.** It is usually the distinctive word, so this keeps *POWER …* and *POWERKEEPER …* apart.
- **Abbreviations need at least 3 letters**, so a single letter such as *E* never matches *ELECTRIC*.

### Step 3 · Shared id

PATSTAT's HAN and DOCDB ids already link names, but an id is not always one company. For example, DOCDB id 52, named *HONDA MOTOR CO LTD*, also holds *TOSHIBA CORPORATION* and *DENSO CORPORATION*.

So a name joins the id only if it **agrees with the id's own name**: one of the two begins with the other, with abbreviations allowed as in Step 2. Example: HAN id 7569, named *SAMSUNG ELECT CO LTD*, holds *SAMSUNG ELECTRONICS*, *SAMSUNG CORPORATION* and *SAMSUNG SDI*. The first two agree with it, but *SAMSUNG SDI* does not.

- **Without this check, two names would merge whenever one began with the other.** Then *SAMSUNG SDI* (68 families) would merge into Samsung Electronics through the chain *SAMSUNG* → *SAMSUNG SDI*.
- **Step 3 is not tested on the gold standard**, which has no ids.

### Step 4 · Group name

Most of the merging happens here: a subsidiary usually carries its parent's name.

- **A firm's group name** is its cleaned name without organisational words at the end (GROUP, HOLDING, BRANCH, INSTITUTE, OF, …) and without CHINA at the start. *CHINA HUANENG GROUP CORPORATION* gives *HUANENG*.
  - Without dropping CHINA at the start, there would be 68 more firms, and gold-standard precision would fall from 0.984 to 0.979.
- **A group name needs one distinctive word**: 3+ letters, not a digit, and not a legal, organisational, sector or place word (the four word lists in the code).
  - Otherwise *ELECTRIC POWER* or *JIANGSU* would act as a parent.
  - The sector list includes *AEROSPACE*. Without it, the US *THE AEROSPACE CORPORATION* would absorb 18 names of Chinese aerospace firms.
  - China Southern Power Grid gets no group name, because all its words are sector or place words (Section 7).
- **Group names also come from `han_name`,** when the HAN id belongs to that one `psn_name` alone. State Grid's main name is *SGCC(STATE GRID CORPORATION OF CHINA)*; with the bracket dropped its key is *SGCC*, and the group name *STATE GRID* comes from its `han_name`.
  - Without this, there would be 168 more firms, and State Grid's provincial companies would become firms of their own (e.g. *STATE GRID JIANGSU ELECTRIC POWER*, 182 families).
- **Where a group name may appear:** at the start of a part of the name (parts are separated by commas), after a place word at the start (*SICHUAN HUANENG …* → HUANENG), or after *OF* or *OF CHINA* (*… BRANCH OF STATE GRID JIANGSU …* → STATE GRID).
  - Without "after OF", there would be 227 more firms: most State Grid units are named "X BRANCH OF STATE GRID …".
  - A group name in the middle of a name is not enough: *CHINA SALT HUANENG ENERGY STORAGE* is not Huaneng.
- **When several group names fit, the shortest wins**, e.g. *STATE GRID* rather than *STATE GRID JIANGSU ELECTRIC POWER*. All of State Grid's units then end up in one firm.

**Joint ventures.** A name that contains a second firm's group name anywhere, besides its own, is a possible joint venture: *TOSHIBA MITSUBISHI-ELECTRIC INDUSTRIAL SYSTEM CORPORATION* (TMEIC) contains *TOSHIBA* and *MITSUBISHI ELECTRIC*. Its firm is left apart rather than given to either parent. Three kinds of second group name do not count, each because otherwise real subsidiaries would be cut off:

- **A place word.** *STATE GRID SHANGHAI MUNICIPAL ELECTRIC POWER* contains the group name of the firm *SHANGHAI MUNICIPAL ELECTRIC POWER*, but SHANGHAI is a place. Without this exception, that company (221 families) would leave State Grid.
- **A group name of the name's own firm**, as already linked by Steps 1–3.
- **A longer group name that contains the first**, e.g. *ANSHAN POWER SUPPLY COMPANY OF STATE GRID LIAONING …* inside a name that also contains *STATE GRID*. Without this exception, gold-standard F1 would fall from 0.940 to 0.935.

The rule applies to the whole firm. *TOSHIBA MITSUBISHI ELEC* contains no second group name of its own (*ELEC* is not *ELECTRIC*), but Step 3 put it with TMEIC. Without the firm-level rule, it would take the whole TMEIC firm (41 families) into Toshiba. The script prints the 8 possible joint ventures. Among them is *SAMSUNG SDI COMPANY* (see Samsung in Section 5).

### Firm label

A firm is labelled with the group name that merged it (*STATE GRID*). Otherwise it takes the cleaned name of its name with the most families, preferring a Latin one.

### Counting families

`firm_list.csv` counts **distinct families** per firm, in all years and in the scoring window of `config/sector.yaml`. The counts come from `firm_name_families.csv`, which has 23,644 family × name links over 17,425 families.

- **Why not sum the rows of `firm_names.csv`:** a family filed under two names of one firm would count twice. Even a single name is counted several times that way, because it has one row per combination of ids. Summing would give State Grid 7,089 families instead of 4,054.
- **Step 3 is not affected:** `03_present_score.py` maps each name with `firm_of()` and counts distinct families itself.

## 5. What stays separate, by design

The rules see only names, so they leave apart:

- **Renames.** *LSIS* (77 families) and *LS ELECTRIC* (23) are the same company: LS Industrial Systems renamed itself in 2020. They are two firms, and both are large enough to be scored.
- **Spin-offs.** *LG CHEM* and *LG ENERGY SOLUTION* (the LG Chem battery spin-off of 2020) are two firms.
- **Mergers and acquisitions**, unless the new owner's name appears in the subsidiary's name.
- **Names written only in Chinese or Japanese**, e.g. *罗伯特·博世有限公司* (Robert Bosch), *三星SDI株式会社* (Samsung SDI) or *LS产电株式会社* (LS Industrial Systems). This is the Chinese office's translation of the applicant on the Chinese member of a family.
  - **Six of them reach 5 families in the scoring window:** *LS产电* and *LS 产电* (LSIS), *三星SDI* (Samsung SDI), *罗伯特·博世* (Bosch), *艾思玛太阳能技术* (SMA Solar) and *维斯塔斯风力系统集团* (Vestas).
  - **They add no families of their own.** Every one of their families is also a family of the Latin firm (e.g. 9 of 9 for Samsung SDI, 10 of 10 for LSIS), so the Latin firm's count is complete. Bosch has 27 families and GS Yuasa 14, with or without their CJK names.
  - **They never reach the score.** Step 3 scores the shortlist in `config/firms_to_score.csv`, which holds the Latin firms. The CJK names appear only as extra rows in `firm_list.csv`.

**Samsung.** *SAMSUNG CORPORATION* gives the group name *SAMSUNG*, so Samsung Electronics and Samsung Heavy Industries are merged under SAMSUNG (21 families). This agrees with the gold standard, which counts the Samsung business group as one organisation. Samsung SDI stays a firm of its own (68 families), but not because of its ownership: *SDI* is also the group name of another firm in the data (*SDI CORPORATION*), so *SAMSUNG SDI* looks like a joint venture of two group names. We keep this result because it follows from the rules, and we state openly how it arises.

## 6. Validation

We tested the method on the gold standard of tutorial 1 (3,192 names in 481 organisations), using the tutorial's pairwise precision, recall and F1. Methods A and B are shown with our Step 0 normalisation. The gold standard has no PATSTAT ids, so Step 3 is not tested.

| Method | Precision | Recall | F1 |
|---|---:|---:|---:|
| `psn_name` as it is | 1.000 | 0.000 | 0.000 |
| A · dictionary | 0.996 | 0.006 | 0.011 |
| B · cleanco | 0.996 | 0.006 | 0.012 |
| Team attempts in tutorial 1 (cleaning and aliases only) | 0.995 | 0.006–0.007 | 0.013 |
| **Ours** | **0.984** | **0.900** | **0.940** |

Cleaning alone hardly helps: in the gold standard, the names of one organisation are mostly different companies of one group (*NOKIA MOBILE PHONES*, *NOKIA DATA SYSTEMS*, …). Recall comes from Step 4, and the joint-venture rule and the generic word lists keep precision high.

## 7. Ideas we tested and did not use

| Idea | Source | Effect on V6 | Why not |
|---|---|---|---|
| Manual merges of renames and other-script names (LS ELECTRIC, Bosch, GS Yuasa, Samsung SDI) | earlier version | 7 names | Hand merges cannot be applied to every firm (Section 2); with distinct families, the CJK names add almost nothing |
| Samsung exception (*SAMSUNG CORPORATION* is not a parent) | earlier version | none on the scored firms | a hand rule; Samsung SDI stays apart anyway |
| Hand-written alias lists (e.g. LG CHEM and LG ENERGY SOLUTION → LG, LSIS → LS ELECTRIC, any name with "STATE GRID" → SGCC) | team attempt | — | hand merges, including a spin-off and a rename |
| Abbreviation map (TECHNOLOGIES → TECHNOLOGY, IND → INDUSTRIES, …) | team attempt | 2 merges | it splits TMEIC (41 families), because IND no longer matches INDUSTRIAL; Step 2 already handles abbreviations |
| Country words dropped at the end (USA, AMERICA, JAPAN, …) | team attempt | 2 merges (*YASKAWA AMERICA*, *NISSAN NORTH AMERICA*: 2 families) | one more word list for a small gain |
| Latin `han_name` or `doc_std_name` for a CJK `psn_name` | team attempt | none | in V6, these ids carry the same CJK name |
| Cut at C/O, DBA, FORMERLY; more legal forms (SARL, BVBA, PVT, …) | team attempt | none | no effect |
| Merge into a group only if the rest of the name is generic | our test | gold-standard F1 0.056 | it keeps almost every subsidiary apart |
| Merge a CJK-only name into the Latin firm that holds all its families | our test | 6 names above the threshold | it would use shared families, not names, as evidence; the Latin firms already count these families (Section 5) |

## 8. Limitations

**This is the closest we could get without a paid ownership database.** The method sees only names, so it cannot merge what the names do not show.

- **Subsidiaries whose names do not show their owner stay separate firms.** Examples:
  - NARI (State Grid)
  - Xuji (China Electrical Equipment Group)
  - Guizhou Power Grid and Guangdong Power Grid (China Southern Power Grid)
  - State Grid units named without "State Grid", e.g. *NANJING POWER SUPPLY COMPANY OF JIANGSU ELECTRIC POWER COMPANY*
- **Renames, spin-offs and CJK-only names stay separate** (Section 5). The largest case is LSIS / LS ELECTRIC. A ranking of all firms, rather than of the shortlist, would list the six CJK-only names above the threshold next to their Latin firms.
- **China Southern Power Grid is never grouped**: its group name has only sector and place words.
- **Unrelated firms that share a group word are sometimes merged**, e.g. *GUANGDONG IDEAL POWER* under the US *IDEAL POWER*.

## 9. Tests

`tests/test_indicators.py` checks each rule on a small hand-made example:
- cleaning: brackets, accents, CJK names;
- each of Steps 1–4;
- the joint-venture and place exceptions;
- that a missing id (-1) is not shared;
- that renames and spin-offs stay separate;
- distinct family counting;
- that the result does not depend on the input order;
- the pairwise F1 of the tutorial's example.
