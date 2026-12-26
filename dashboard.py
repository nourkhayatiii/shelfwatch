"""Run: streamlit run dashboard.py"""
import json

import altair as alt
import pandas as pd
import streamlit as st

from shelfwatch.config import ROOT
from shelfwatch.store import Database

COLORS = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00"]

st.set_page_config(page_title="Shelfwatch", layout="wide")
st.title("Shelfwatch")
db = Database()
products = [p for url in db.tracked() if (p := db.latest(url))]
if not products:
    st.info("No data yet. Run `python -m shelfwatch demo`, then reload this page.")
    st.stop()

days = st.sidebar.slider("Changes in the last (days)", 1, 60, 7)
min_pct = st.sidebar.slider("Smallest price move (%)", 0, 30, 5)
changes = db.changes(days, min_pct)
moves = [c for c in changes if c.field == "price"]

a, b, c, d = st.columns(4)
a.metric("Products monitored", len(products))
b.metric("Price drops", sum(m.pct < 0 for m in moves))
c.metric("Out of stock now", sum(p.in_stock is False for p in products))
d.metric("To review", sum(p.needs_review for p in products))

monitor, quality = st.tabs(["Monitoring", "Extraction quality"])
with monitor:
    title = st.selectbox("Product", sorted({p.title for p in products if p.title}))
    points = [
        {"store": p.store, "date": pd.to_datetime(h.taken_at), "price": h.price}
        for p in products if p.title == title for h in db.history(p.url) if h.price is not None
    ]
    currency = next((p.currency for p in products if p.title == title), None) or ""
    chart = alt.Chart(pd.DataFrame(points)).mark_line(interpolate="step-after", strokeWidth=2).encode(
        x=alt.X("date:T", title=None),
        y=alt.Y("price:Q", title=f"Price ({currency})", scale=alt.Scale(zero=False)),
        color=alt.Color("store:N", title="Store", scale=alt.Scale(range=COLORS)),
        tooltip=["store", alt.Tooltip("date:T", format="%d %b"), alt.Tooltip("price:Q", format=".2f")],
    )
    st.altair_chart(chart, width="stretch")

    st.subheader("Recent changes")
    if changes:
        st.dataframe(
            pd.DataFrame([{"Date": x.seen_at[:10], "Store": x.store, "Product": x.title,
                           "What": x.field, "Before": x.old, "After": x.new, "%": x.pct} for x in changes]),
            hide_index=True, width="stretch")
    else:
        st.write("No change matches these filters.")

    st.subheader("Current prices")
    table = pd.DataFrame([{"Product": p.title, "Store": p.store, "Price": p.price} for p in products])
    st.dataframe(table.pivot_table(index="Product", columns="Store", values="Price").round(2), width="stretch")

with quality:
    runs = sorted((ROOT / "evals" / "results").glob("*.json"))
    if not runs:
        st.info("No evaluation yet. Run `python evals/run.py rules`.")
    else:
        data = [json.loads(r.read_text("utf-8")) for r in runs]
        st.caption("Share of correct fields on the labelled pages, per extractor.")
        st.dataframe(pd.DataFrame({r["extractor"]: {**r["fields"], "ALL": r["score"]} for r in data})
                     .style.format("{:.0%}", na_rep="-"), width="stretch")
