"""Builds the interactive demo (docs/demo/index.html, served by GitHub Pages).

Refits the notebook's models on the training period and stores only fitted model parts
and aggregate test totals in the page, no raw sales rows (Kaggle competition rules).
Needs data/rohlik_model_ready.csv (see data/README.md).

    python docs/demo/make_demo.py
"""
import json, logging, warnings
from pathlib import Path
import numpy as np
import pandas as pd
from prophet import Prophet
from prophet.utilities import regressor_coefficients
from statsmodels.tsa.statespace.sarimax import SARIMAX

warnings.filterwarnings("ignore")
logging.getLogger("cmdstanpy").setLevel(logging.WARNING)
ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent

df = pd.read_csv(ROOT / "data/rohlik_model_ready.csv")
df["date"] = pd.to_datetime(df["date"])
daily = (df[df["warehouse"] == "Prague_1"].sort_values("date").groupby("date")
         .agg({"sales": "sum", "total_discount": "sum", "holiday": "max"}).asfreq("D"))
train, test = daily[daily.index <= "2023-12-31"], daily[daily.index > "2023-12-31"]
tp = train.reset_index().rename(columns={"date": "ds", "sales": "y"})
sp = test.reset_index().rename(columns={"date": "ds", "sales": "y"})
act = test["sales"].values

# Same models as the notebook (section 7)
p_ar = SARIMAX(train["sales"], order=(7, 1, 1), seasonal_order=(0, 0, 0, 0)).fit(disp=False).forecast(steps=len(test)).values
m = Prophet(yearly_seasonality=True, weekly_seasonality=True, changepoint_prior_scale=0.01, uncertainty_samples=2000)
m.add_regressor("holiday")
m.add_regressor("total_discount")
m.fit(tp)
np.random.seed(42)
fc = m.predict(sp)

rc = regressor_coefficients(m).set_index("regressor")
ch, cd = float(rc.loc["holiday", "coef"]), float(rc.loc["total_discount", "coef"])
mh, md = float(rc.loc["holiday", "center"]), float(rc.loc["total_discount", "center"])
base = fc["yhat"].values - fc["extra_regressors_additive"].values  # forecast without holiday/promotion effects

np.random.seed(42)
samples = m.predictive_samples(sp)["yhat"]
qs = np.round(np.arange(0.05, 0.951, 0.01), 2)
Q = np.quantile(samples, qs, axis=1).T
off = Q - fc["yhat"].values[:, None]


def under_over(pred):
    diff = pred - act
    return float(np.maximum(0, -diff).sum()), float(np.maximum(0, diff).sum())


UO = [under_over(Q[:, j]) for j in range(len(qs))]
ua, oa = under_over(p_ar)
names = (df[df["holiday"] == 1][["date", "holiday_name"]].dropna().drop_duplicates("date"))
hn = dict(zip(names["date"].dt.strftime("%Y-%m-%d"), names["holiday_name"]))
days = [{"d": str(sp.ds[i].date()), "b": round(float(base[i]), 1), "h": int(sp.holiday[i]),
         "x": round(float(sp.total_discount[i]), 2), "o": [round(float(v), 1) for v in off[i]],
         "tr": round(float(fc.trend[i]), 1), "wk": round(float(fc.weekly[i]), 1), "yr": round(float(fc.yearly[i]), 1),
         "hn": hn.get(str(sp.ds[i].date()), "")} for i in range(len(sp))]
data = {"coef_h": ch, "coef_d": cd, "mean_h": mh, "mean_d": md, "qs": [float(q) for q in qs],
        "U": [u for u, _ in UO], "O": [o for _, o in UO], "UA": ua, "OA": oa, "n": len(sp), "days": days}
j633 = int(np.argmin(np.abs(qs - 0.63)))
print("Base ESG penalty: ARIMA %.2fM, Prophet 63%% %.2fM" % ((3.12 * ua + 1.81 * oa) / 1e6, (3.12 * UO[j633][0] + 1.81 * UO[j633][1]) / 1e6))
(HERE / "index.html").write_text((HERE / "template.html").read_text(encoding="utf-8").replace("__DATA__", json.dumps(data, separators=(",", ":"))), encoding="utf-8")
print("written", HERE / "index.html")
