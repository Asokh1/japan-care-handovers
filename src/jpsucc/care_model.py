from datetime import date

import duckdb
import lightgbm as lgb
import numpy as np

from jpsucc import evaluate
from jpsucc.care import identify_operators

TRAIN = [date(2021, 6, 30), date(2021, 12, 31), date(2022, 6, 30), date(2022, 12, 31),
         date(2023, 6, 30)]
VALIDATION = date(2024, 6, 30)
FINAL = date(2025, 6, 30)
LARGEST = 10
TOP = 0.05

# Services common enough among companies to count one by one; the rest are added up.
COUNTED = ("110", "130", "150", "160", "170", "210", "320", "331", "334", "410", "430", "720",
           "730", "760", "770", "780")

FEATURES = (
    "sites", "sites_nationwide", "services", "capacity", "capacity_unknown", "sites_gained",
    "sites_lost", "capacity_change", "first_seen", "oldest_number", "newest_number", "limited",
    "llc", *(f"service_{s}" for s in COUNTED), "service_other", "area_sites", "area_operators", "area_lost",
    "area_gained", "area_handed_over", "prefecture_lost",
    "buyers_near", "handed_over_near", "handed_over_prefecture",
)


def _prepare(con: duckdb.DuckDBPyConnection, day: date) -> None:
    # Only lists up to `day`. Later lists fill in missing corporate numbers, and a number that
    # appears later would show which companies survived.
    con.execute("""CREATE OR REPLACE TEMP TABLE known AS
        SELECT snapshot, service, site_id, operator_name, corporate_number, area_code, capacity
        FROM care_sites WHERE snapshot <= ? AND operator_name IS NOT NULL""", [day])
    identify_operators(con, "known")
    con.execute(r"""
        CREATE OR REPLACE TEMP TABLE listed AS
        WITH named AS (
            SELECT snapshot, service, site_id, area_code, left(area_code, 2) AS prefecture, operator,
                   regexp_replace(translate(operator_name, '㈱㈲（）', '株有()'), '[\s　()]', '', 'g')
                       AS name, TRY_CAST(capacity AS DOUBLE) AS capacity
            FROM known)
        SELECT *, dense_rank() OVER (ORDER BY snapshot) AS period,
               regexp_matches(name, '株式会社|有限会社|合同会社|^[株有]|[株有]$') AS company,
               percent_rank() OVER (PARTITION BY snapshot, service, prefecture ORDER BY site_id)
                   AS number_rank
        FROM named""")


def build(con: duckdb.DuckDBPyConnection, day: date, lists: int = 2) -> dict:
    # Features from the lists up to `day`; outcomes from the next `lists` half-yearly lists.
    _prepare(con, day)
    return con.execute(f"""
        WITH now AS (SELECT * FROM listed WHERE snapshot = $day),
        t AS (SELECT any_value(period) AS period FROM now),
        before AS (SELECT * FROM listed WHERE period = (SELECT period FROM t) - 1),
        lost AS (SELECT * FROM before ANTI JOIN now USING (service, site_id)),
        gained AS (SELECT * FROM now ANTI JOIN before USING (service, site_id)),
        -- Whether an operator later changed back is not known yet, so those are included.
        recent AS (
            SELECT service, site_id, new_site_id FROM care_events
            WHERE event = 'handover' AND group_sign IN ('none', 'changed_back')
              AND after <= $day AND after > $day - INTERVAL 13 MONTH),
        buyers AS (SELECT DISTINCT operator FROM now
                   JOIN recent r ON r.service = now.service AND r.new_site_id = now.site_id),
        near AS (
            SELECT area_code, count(DISTINCT operator) FILTER (WHERE operator IN (SELECT * FROM buyers))
                       AS buyers_near,
                   count(*) FILTER (WHERE (service, site_id) IN (SELECT (service, new_site_id) FROM recent))
                       / (count(*) + 50) AS handed_over_near
            FROM now GROUP BY 1),
        near_prefecture AS (
            SELECT prefecture, avg(((service, site_id) IN (SELECT (service, new_site_id) FROM recent))::INT)
                       AS handed_over_prefecture
            FROM now GROUP BY 1),
        nationwide AS (SELECT operator, count(DISTINCT site_id) AS sites_nationwide FROM now GROUP BY 1),
        was AS (SELECT operator, prefecture, count(DISTINCT site_id) AS sites, sum(capacity) AS capacity
                FROM before GROUP BY 1, 2),
        moves AS (
            SELECT operator, prefecture, sum(up) AS sites_gained, sum(down) AS sites_lost FROM (
                SELECT operator, prefecture, 1 AS up, 0 AS down FROM gained
                UNION ALL SELECT operator, prefecture, 0, 1 FROM lost) GROUP BY 1, 2),
        seen AS (SELECT operator, prefecture, (SELECT period FROM t) - min(period) AS first_seen
                 FROM listed WHERE period BETWEEN (SELECT period FROM t) - 1 AND (SELECT period FROM t)
                 GROUP BY 1, 2),
        passed AS (SELECT DISTINCT service, site_id FROM care_events
                   WHERE event = 'handover' AND after = $day),
        area AS (
            SELECT area_code, count(*) AS area_sites, count(DISTINCT operator) AS area_operators
            FROM now GROUP BY 1),
        area_was AS (
            SELECT area_code, count(*) AS n,
                   avg((l.site_id IS NOT NULL)::INT) AS area_lost,
                   avg((p.site_id IS NOT NULL)::INT) AS area_handed_over
            FROM before b LEFT JOIN lost l USING (service, site_id, area_code)
            LEFT JOIN passed p USING (service, site_id) GROUP BY 1),
        area_new AS (SELECT area_code, count(*) AS n FROM gained GROUP BY 1),
        prefecture_was AS (
            SELECT prefecture, avg((l.site_id IS NOT NULL)::INT) AS prefecture_lost
            FROM before b LEFT JOIN lost l USING (service, site_id, prefecture) GROUP BY 1),
        future AS (SELECT DISTINCT snapshot FROM care_sites WHERE snapshot > $day
                   ORDER BY 1 LIMIT {lists}),
        outcomes AS (
            SELECT service, site_id,
                   max((event = 'handover' AND group_sign = 'none'
                        AND matched_by <> 'address_only')::INT) AS handover,
                   max((event = 'closed')::INT) AS closed
            FROM care_events WHERE before >= $day AND after IN (SELECT snapshot FROM future)
            GROUP BY 1, 2)
        SELECT n.operator, n.prefecture,
               count(DISTINCT n.site_id) AS sites,
               any_value(sites_nationwide) AS sites_nationwide,
               count(DISTINCT n.service) AS services,
               coalesce(sum(n.capacity), 0) AS capacity,
               avg((n.capacity IS NULL)::INT) AS capacity_unknown,
               coalesce(any_value(m.sites_gained), 0) AS sites_gained,
               coalesce(any_value(m.sites_lost), 0) AS sites_lost,
               coalesce(coalesce(sum(n.capacity), 0) - any_value(was.capacity), 0) AS capacity_change,
               any_value(first_seen) AS first_seen,
               min(number_rank) AS oldest_number, max(number_rank) AS newest_number,
               bool_or(regexp_matches(n.name, '有限会社|^有|有$'))::INT AS limited,
               bool_or(contains(n.name, '合同会社'))::INT AS llc,
               {", ".join(f"count(*) FILTER (WHERE service = '{s}') AS service_{s}" for s in COUNTED)},
               count(*) FILTER (WHERE service NOT IN {COUNTED}) AS service_other,
               avg(area_sites) AS area_sites, avg(area_operators) AS area_operators,
               coalesce(avg((area_lost * w.n + 50 * prefecture_lost) / (w.n + 50)),
                        any_value(prefecture_lost)) AS area_lost,
               coalesce(avg(g.n / area_sites), 0) AS area_gained,
               coalesce(avg(area_handed_over * w.n / (w.n + 50)), 0) AS area_handed_over,
               any_value(prefecture_lost) AS prefecture_lost,
               avg(buyers_near) AS buyers_near, avg(handed_over_near) AS handed_over_near,
               any_value(handed_over_prefecture) AS handed_over_prefecture,
               coalesce(max(handover), 0) AS handover, coalesce(max(closed), 0) AS closed
        FROM now n
        JOIN nationwide USING (operator)
        LEFT JOIN was USING (operator, prefecture)
        LEFT JOIN moves m USING (operator, prefecture)
        LEFT JOIN seen USING (operator, prefecture)
        LEFT JOIN area USING (area_code)
        LEFT JOIN area_was w USING (area_code)
        LEFT JOIN area_new g USING (area_code)
        LEFT JOIN prefecture_was USING (prefecture)
        LEFT JOIN near USING (area_code)
        LEFT JOIN near_prefecture USING (prefecture)
        LEFT JOIN outcomes USING (service, site_id)
        WHERE company AND sites_nationwide <= {LARGEST}
        GROUP BY 1, 2 ORDER BY 1, 2
        """, {"day": day}).fetchnumpy()


def matrix(data: dict) -> np.ndarray:
    return np.column_stack([np.ma.filled(data[f].astype(float), np.nan) for f in FEATURES])


def fit_logistic(x, y, rounds=50, ridge=5.0):
    def shape(x):
        x = np.nan_to_num(x)
        return np.sign(x) * np.log1p(np.abs(x))

    mean, spread = shape(x).mean(axis=0), shape(x).std(axis=0)
    varies = spread > 1e-6  # a column with one value says nothing and breaks the fit
    spread = np.where(varies, spread, 1)

    def design(x):
        return np.column_stack([np.ones(len(x)), (shape(x) - mean) / spread * varies])

    a = design(x)
    beta = np.zeros(a.shape[1])
    beta[0] = np.log(y.mean() / (1 - y.mean()))
    penalty = np.r_[1e-6, np.full(a.shape[1] - 1, ridge)]

    def loss(beta):
        z = a @ beta
        return (np.logaddexp(0, z) - y * z).sum() + (penalty * beta ** 2).sum() / 2

    for _ in range(rounds):
        p = 1 / (1 + np.exp(-np.clip(a @ beta, -30, 30)))
        curvature = (a * (p * (1 - p))[:, None]).T @ a + np.diag(penalty)
        step = np.linalg.solve(curvature, a.T @ (y - p) - penalty * beta)
        # Handovers are rare, so a full step can overshoot.
        while loss(beta + step) > loss(beta) and np.abs(step).max() > 1e-9:
            step /= 2
        beta += step
        if np.abs(step).max() < 1e-8:
            break
    if not np.isfinite(beta).all():
        raise ValueError("The fit failed")

    def predict(new):
        return 1 / (1 + np.exp(-np.clip(design(new) @ beta, -30, 30)))

    predict.weights = dict(zip(FEATURES, beta[1:]))
    return predict


def fit_lightgbm(x, y, seeds=range(5)):
    settings = {"objective": "binary", "learning_rate": 0.03, "num_leaves": 15,
                "min_data_in_leaf": 200, "feature_fraction": 0.7, "bagging_fraction": 0.8,
                "bagging_freq": 1, "lambda_l2": 10, "num_threads": 4,
                "deterministic": True, "force_row_wise": True, "verbose": -1}
    models = [lgb.train(settings | {"seed": s}, lgb.Dataset(x, y), 200) for s in seeds]
    return lambda new: np.mean([m.predict(new) for m in models], axis=0)


def lift_range(found: np.ndarray, share: float = TOP) -> tuple[float, float]:
    rng = np.random.default_rng(0)
    draws = [found[rng.integers(0, len(found), len(found))].mean() / share for _ in range(3000)]
    return tuple(float(x) for x in np.percentile(draws, [2.5, 97.5]))


def validate(con: duckdb.DuckDBPyConnection) -> str:
    # Each test year is scored by a model that saw only outcomes finished by then. The final
    # year is deliberately out of reach here.
    tests = [(TRAIN[2], TRAIN[:1]), (TRAIN[4], TRAIN[:3]), (VALIDATION, TRAIN)]
    assert all(day < FINAL for day, _ in tests)
    data = {day: build(con, day) for day in (*TRAIN, VALIDATION)}
    x = {day: matrix(d) for day, d in data.items()}
    y = {day: np.asarray(d["handover"], float) for day, d in data.items()}
    found = {"logistic regression": [], "LightGBM": [], "number of sites": []}
    lines = ["# Care handovers: which small companies hand over a site within a year", "",
             "Lift of the top 5%. The final test year is not used.", "",
             f"| Test year | Companies | Handovers | {' | '.join(found)} |", "|---|" + "---:|" * 5]
    for day, train in tests:
        seen = np.concatenate([x[d] for d in train]), np.concatenate([y[d] for d in train])
        scores = {"logistic regression": fit_logistic(*seen)(x[day]),
                  "LightGBM": fit_lightgbm(*seen)(x[day]),
                  "number of sites": x[day][:, FEATURES.index("sites")]}
        for name, score in scores.items():
            found[name].append(evaluate.in_top(y[day], score, TOP))
        cells = " | ".join(f"{hits[-1].mean() / TOP:.2f}" for hits in found.values())
        lines.append(f"| {day:%B %Y} | {len(y[day]):,} | {int(y[day].sum())} | {cells} |")
    pooled = {name: np.concatenate(hits) for name, hits in found.items()}
    cells = " | ".join(
        "{:.2f} ({:.2f} to {:.2f})".format(p.mean() / TOP, *lift_range(p)) for p in pooled.values())
    lines.append(f"| All | | {len(pooled['LightGBM'])} | {cells} |")
    return "\n".join(lines) + "\n"


def score_year(con: duckdb.DuckDBPyConnection, day: date, train: list[date]) -> tuple[str, bool]:
    # The locked model on one year, judged by the marks in docs/care_protocol.md.
    data = {d: build(con, d) for d in (*train, day)}
    x = np.concatenate([matrix(data[d]) for d in train])
    y = np.concatenate([np.asarray(data[d]["handover"], float) for d in train])
    new, truth = matrix(data[day]), np.asarray(data[day]["handover"], float)
    score = fit_logistic(x, y)(new)
    one = new[:, FEATURES.index("sites_nationwide")] == 1
    top = evaluate.in_top(truth, score, TOP)
    rule = evaluate.in_top(truth, new[:, FEATURES.index("sites")], TOP)
    lead, low, high = evaluate.pooled_change(top, rule, TOP)
    small = evaluate.lift(truth[one], score[one], TOP)
    lift, chosen = top.mean() / TOP, int(len(truth) * TOP)
    marks = {
        "At least 100 companies with a handover": (f"{int(truth.sum())}", truth.sum() >= 100),
        "Top 5% at least 3.0 times the average": (
            "{:.2f} ({:.2f} to {:.2f})".format(lift, *lift_range(top)), lift >= 3),
        "Lead over number of sites is clear": (f"{lead:+.2f} ({low:+.2f} to {high:+.2f})", low > 0),
        "One-site companies at least 2.0 times": (f"{small:.2f}", small >= 2),
    }
    lines = [f"# Care handovers, test year {day:%B %Y}", "",
             f"Trained on {len(train)} snapshots, {int(y.sum())} handovers. {len(truth):,} companies "
             f"tested; 1 in {len(truth) / truth.sum():.0f} handed over a site.", "",
             "| Mark | Result | Passed |", "|---|---:|---|"]
    lines += [f"| {name} | {value} | {'yes' if ok else '**no**'} |" for name, (value, ok) in marks.items()]
    lines += ["", f"The top 5% ({chosen:,} companies) held {int(top.sum())} of the {int(truth.sum())}: 1 in "
              f"{chosen / max(top.sum(), 1):.0f}. Number of sites: {rule.mean() / TOP:.2f}. Top 1%: "
              f"{evaluate.lift(truth, score, 0.01):.2f}. Top 10%: {evaluate.lift(truth, score, 0.1):.2f}. "
              f"Expected {score.sum():.0f} handovers, saw {int(truth.sum())}."]
    return "\n".join(lines) + "\n", all(ok for _, ok in marks.values())


def rank_one_site(con: duckdb.DuckDBPyConnection, day: date) -> tuple[list[tuple], int]:
    # One-site companies on the list of `day`, most likely to hand over their site first.
    # Trained on every earlier snapshot whose 12-month outcomes had ended.
    days = [d for d, in con.execute(
        "SELECT DISTINCT snapshot FROM care_sites WHERE snapshot <= ? ORDER BY 1", [day]).fetchall()]
    train = days[1:-2]  # the first list has nothing before it to compare with
    data = {d: build(con, d) for d in train}
    x = np.concatenate([matrix(d) for d in data.values()])
    y = np.concatenate([np.asarray(d["handover"], float) for d in data.values()])
    now = build(con, day)
    new = matrix(now)
    score = fit_logistic(x, y)(new)
    one = np.flatnonzero(new[:, FEATURES.index("sites_nationwide")] == 1)
    named = {(o, p): rest for o, p, *rest in con.execute("""
        SELECT k.operator, left(k.area_code, 2), min(k.operator_name), min(k.site_id), min(c.site_name)
        FROM known k JOIN care_sites c USING (snapshot, service, site_id)
        WHERE snapshot = ? GROUP BY 1, 2""", [day]).fetchall()}
    capacity = new[:, FEATURES.index("capacity")]
    rows = []
    for place, i in enumerate(one[np.argsort(-score[one], kind="stable")], start=1):
        operator, prefecture = now["operator"][i], now["prefecture"][i]
        name, site, site_name = named[operator, prefecture]
        rows.append((place, operator, name, prefecture, site, site_name, round(float(score[i]), 6),
                     capacity[i]))
    return rows, len(train)
