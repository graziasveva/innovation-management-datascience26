# Step 3 · Present score: what it is, what we found

> **In one sentence:** Step 3 answers *"which firms in utility-scale energy storage hold the most valuable patents today?"* It gives every main firm one number, the **present score**. That number becomes the vertical axis of the Magic Quadrant in Step 5.

---

## 1. What the course asks for (kickoff, slide "Deck Step 3")

The slide gives two tasks:

1. **Pick the most interesting companies.** We choose how many, depending on the story we want to tell.
2. **Give each one a score for its value today**, built from **four areas**. We may adapt how each area is measured.

| Area | What it captures | Suggested measure (per firm) | Source |
|---|---|---|---|
| **Influence** | technological impact | forward citations within 5 years, divided by the average of patents from the same field and year; averaged over the firm's families | Hall, Jaffe & Trajtenberg (2001, 2005) |
| **Volume** | weight in the sector | the firm's patent families ÷ all the sector's families in the time window | Ernst (1998) |
| **Success** | quality as judged by examiners | granted ÷ filed applications, on filings old enough to have been decided | Guellec & van Pottelsberghe (2000) |
| **Globalization** | breadth of market protection | average number of countries (patent offices) per family | Harhoff, Scherer & Vopel (2003) |

**Where it fits in the project:**
- The kickoff calls the present score *"ability to execute"*: the y-axis of the Magic Quadrant (Step 5). The future score (Step 4) is the x-axis.
- It counts towards **"valuation methodology"**, 20 % of the grade. The kickoff adds: *"Top marks on valuation methodology go to algorithms that improve on the literature."*

```mermaid
flowchart LR
    S2["Step 2<br/>Competitive landscape<br/>(who are the players?)"] --> S3["Step 3<br/>PRESENT score<br/>(strong today?)"]
    S2 --> S4["Step 4<br/>FUTURE score<br/>(strong tomorrow?)"]
    S3 -->|"y-axis: ability to execute"| S5["Step 5<br/>Magic Quadrant"]
    S4 -->|"x-axis: completeness of vision"| S5
    S5 --> S6["Step 6<br/>Recommendation to Enel<br/>(buy or partner?)"]
```

---

## 2. The words you need (for people new to patents)

| Word | Plain meaning |
|---|---|
| **Patent application** | a request to an office (China's CNIPA, the European EPO, the US USPTO…) to protect an invention in that territory |
| **Patent family** | all the applications for *the same invention* in different countries. We count **families**, so an invention filed in 5 countries counts once, not 5 times |
| **Priority year** | the year the invention was first filed anywhere: the closest date to when it was invented |
| **CPC code** | a label for the technology field, like a library shelf number (e.g. *H02J* = power distribution) |
| **Citation** | a later patent refers to an earlier one as "prior art". Being cited a lot means others build on your invention |
| **Grant** | the office examined the application and accepted it as a real invention |
| **PATSTAT** | the European Patent Office's database of all patents worldwide; we query it on the TIP platform |
| **Firm map** | our table that puts the many name variants of one company together (State Grid appears under 284 names!) |

---

## 3. How the score is built, step by step

```mermaid
flowchart TD
    A["6,838 patent families<br/>of the sector (Step 0)"] --> B["Keep inventions only<br/>(no utility models, no designs)"]
    B --> C["Keep priority years 2010–2019<br/>→ 1,162 families"]
    C --> D["Who owns each family?<br/>companies only, names → firms<br/>(firm map)"]
    D --> E["Pick the 15 largest firms<br/>(at least 5 families each)"]
    E --> F1["Volume"]
    E --> F2["Influence"]
    E --> F3["Success"]
    E --> F4["Globalization"]
    F1 & F2 & F3 & F4 --> G["Compare each to the average firm<br/>(average = 1)"]
    G --> H["Weight each 25 %, add up, × 100<br/>= PRESENT SCORE (100 = average firm)"]
    H --> I["Robustness check:<br/>does the ranking change<br/>if we change the recipe?"]
```

**Why only 2010–2019?** A patent needs time before we can judge it. It takes a few years to be granted or refused, and 5 years to collect citations. Recent patents can't be judged yet; they belong to the **future** score (Step 4).

### The four indicators in plain words

- **Volume: "how big is the portfolio?"** Number of families. We use the **logarithm** of the count, so a giant with 180 families counts as clearly bigger than a firm with 12, but not 15× bigger. Without it, State Grid's size alone decided the ranking.
- **Influence: "do others build on their inventions?"** We count citations within 5 years of publication, then compare each patent with patents from the **same field and year** (1.0 = average for its field and year). This is fair: older patents have had more time to be cited, and some fields simply cite more.
- **Success: "do examiners accept their applications?"** Share of applications that were granted, at all offices.
- **Globalization: "in how many countries do they protect it?"** Protecting an invention in many countries is expensive, so firms only do it for inventions they think are valuable.

### Worked example: why Samsung SDI is first

Each indicator is divided by the average of the 15 firms, then multiplied by 25 points (25 % of 100):

| Firm | Volume | Influence | Success | Globalization | **Score** |
|---|---:|---:|---:|---:|---:|
| Samsung SDI | 24.6 | **44.6** | 30.3 | **39.1** | **138.6** |
| Kobe Steel | 34.0 | 29.5 | 27.3 | **39.7** | **130.5** |
| State Grid | **49.8** | 32.6 | 28.6 | 12.0 | **123.0** |

The average firm gets 25 + 25 + 25 + 25 = **100**:
- **Samsung SDI** is small (12 families), but its patents are cited almost twice as much as average and protected in 3+ countries.
- **State Grid** has by far the most patents, but files almost only in China (globalization 12 instead of 25).

```mermaid
flowchart LR
    subgraph SDI["Samsung SDI = 138.6"]
      direction TB
      v1["Volume 24.6"] --- i1["Influence 44.6"] --- s1["Success 30.3"] --- g1["Globalization 39.1"]
    end
    subgraph SG["State Grid = 123.0"]
      direction TB
      v2["Volume 49.8"] --- i2["Influence 32.6"] --- s2["Success 28.6"] --- g2["Globalization 12.0"]
    end
```

---

## 4. What we found (final run)

| Rank | Firm | Families | Score | Strong at |
|---:|---|---:|---:|---|
| 1 | Samsung SDI (KR) | 12 | 138.6 | influence, globalization |
| 2 | Kobe Steel (JP) | 34 | 130.4 | globalization, size |
| 3 | State Grid (CN) | 180 | 123.0 | size (largest portfolio by far) |
| 4 | GS Yuasa (JP) | 9 | 113.5 | globalization |
| 5 | LS Electric (KR) | 30 | 112.9 | success (79 % granted) |
| 6 | Robert Bosch (DE) | 12 | 112.5 | globalization |
| 7 | NARI (CN, part of State Grid) | 11 | 108.1 | influence, success |
| 8 | Hitachi (JP) | 9 | 105.8 | influence |
| 9–15 | Panasonic, Siemens, Xuji, Guizhou Power Grid, Sanyo, Toshiba, Chengdu Dingzhihui | 6–12 | 64–94 | below average |

**The findings this step delivers:**

1. **Two kinds of leaders today.**
   - *Quality leaders*: Samsung SDI, Kobe Steel, GS Yuasa and Bosch. Their portfolios are smaller, but highly cited and protected worldwide.
   - *Size leader*: State Grid, with the largest portfolio by far, protected almost only in China.
2. **The field is Chinese, but its global value is not (yet).** 86 % of all families are filed only in China, and only 5 % have a European filing. The firms that protect their inventions internationally are mostly Japanese, Korean and German.
3. **The ranking is robust.** We recomputed it without each indicator in turn, with another combination method (`rrf`) and with linear volume. The order stays very similar: rank correlation 0.84–0.98, where 1 = identical.
4. **Recent growth isn't visible yet.** The sector exploded after 2019, with about 4,000 of its families filed in 2021–2025. Those firms can't be judged on present value yet. That is the job of the future score (Step 4).

---

## 5. The decisions we made, and why

| Decision | What we chose | Why |
|---|---|---|
| Time window | priority years 2010–2019 | old enough to be decided and cited; 2010–2018 held only 13 % of families |
| Which offices count for success | all offices | with only the European office, success covered 5 % of families and State Grid had no data at all |
| Minimum portfolio | 5 families | with 10, only 6 firms qualified: too few for a quadrant |
| Volume | logarithm | with plain counts, State Grid's size alone gave it 190 of its 261 points |
| Weights | 25 % each | no indicator is preferred a priori; the robustness check shows what each changes |
| Only inventions | no utility models | utility models (very common in China) are not examined like inventions |

All of these live in `final/config/sector.yaml`. The full explanation is in `final/docs/03_present_score.md`.

---

## 6. What to keep in mind (limitations)

- **Name-based firm map.** We merge company names only when the names show they belong together, because we have no paid ownership database such as Orbis. So subsidiaries with their own names are scored as separate firms:
  - NARI and State Grid;
  - Sanyo and Panasonic;
  - Xuji (China Electrical Equipment Group);
  - Guizhou Power Grid (China Southern Power Grid).

  Three cases where one company appeared twice under another name (a rename, or a Chinese or Japanese name) we checked by hand with a source: LS Electric, Bosch, GS Yuasa.
- **Small portfolios.** The leader, Samsung SDI, rests on 12 families, and some firms on 6–9. Their rates are less stable than those of large firms.
- **The score is relative.** 100 = the average of *these* 15 firms. Adding or removing a firm changes everyone's score a little.
- **Success mixes offices.** Grant practices differ between China, Japan, the US and Europe.
