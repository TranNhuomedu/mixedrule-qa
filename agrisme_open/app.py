"""Conversational market-intelligence dashboard (Streamlit) on top of the hybrid RAG pipeline.

Run:
  pip install streamlit plotly
  set PYTHONUTF8=1
  set LLM_BACKEND=hf
  set LLM_MODEL=Qwen/Qwen2.5-7B-Instruct
  set SQL_MODEL=models/t2sql-7b-leak5-merged
  streamlit run agrisme_open/app.py

Shows the answer, a provenance panel (route, executed SQL with rows, retrieved chunks, forecast), a chart when the
SQL result has a time or category dimension, and suggested follow-up questions.
"""
import os
import sys

import pandas as pd
import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agrisme_open.llm import get_llm  # noqa: E402
from agrisme_open.pipeline import HybridRAG  # noqa: E402

DB = os.environ.get("AGRI_DB", "data/agriprice_eval.db")
DOCS = os.environ.get("AGRI_DOCS", "docs")

st.set_page_config(page_title="AgriPrice assistant", layout="wide")
st.title("AgriPrice market-intelligence assistant")
st.caption("Open WFP price data + public regulations + local open-weight models. Every answer shows its evidence.")


@st.cache_resource(show_spinner="Loading models (first call only)...")
def load_system(mode):
    llm = get_llm()
    sql_llm = get_llm("SQL_MODEL") if os.environ.get("SQL_MODEL") else None
    return HybridRAG(DB, DOCS, llm, sql_llm=sql_llm, mode=mode)


with st.sidebar:
    st.header("Settings")
    mode = st.selectbox("Configuration", ["hybrid", "hybrid_norouter", "sql_rag", "text_rag", "llm_only"], index=0)
    st.markdown(f"**Generator:** `{os.environ.get('LLM_MODEL', '?')}`  \n**Text-to-SQL:** `{os.environ.get('SQL_MODEL', 'same as generator')}`")
    st.markdown("**Examples**")
    examples = [
        "What was the average wholesale price of Rice in An Giang in 2021?",
        "Giá bán buôn gạo thay đổi bao nhiêu phần trăm từ 2020 sang 2021?",
        "Is Dong Thap currently an expensive market for Rice under our procurement policy?",
        "Has the rice price risen enough over the last three months to trigger the approval rule for long forward contracts?",
        "What wholesale price of Rice in An Giang should we expect next month?",
        "What certificate does an enterprise need to export rice?",
    ]
    for e in examples:
        if st.button(e, use_container_width=True):
            st.session_state["q"] = e

q = st.text_input("Ask a question (Vietnamese or English)", value=st.session_state.get("q", ""))
if st.button("Ask", type="primary") and q.strip():
    rag = load_system(mode)
    with st.spinner("Retrieving evidence and generating the answer..."):
        res = rag.answer(q.strip())
    st.session_state["last"] = res

res = st.session_state.get("last")
if res:
    left, right = st.columns([3, 2])
    with left:
        st.subheader("Answer")
        st.markdown(res["answer"] or "_no answer_")
        if res.get("value") is not None:
            st.metric("Key value", f"{res['value']:,.0f}" if isinstance(res["value"], (int, float)) else str(res["value"]))
        st.caption(f"route: **{res['route'] or mode}** · latency {res['latency_s']} s")

        # chart when the SQL result has a time/category dimension
        sql = res.get("sql")
        if sql and not sql.get("error") and sql.get("rows") and len(sql["rows"]) > 1 and len(sql["columns"]) >= 2:
            df = pd.DataFrame(sql["rows"], columns=sql["columns"])
            xcol, ycol = df.columns[0], df.columns[-1]
            if pd.api.types.is_numeric_dtype(df[ycol]):
                st.subheader("Chart")
                st.bar_chart(df.set_index(xcol)[ycol]) if df[xcol].dtype == object else st.line_chart(df.set_index(xcol)[ycol])
        fc = res.get("forecast")
        if fc and not fc.get("error"):
            st.subheader("Forecast")
            hist = pd.DataFrame({"month": [fc["last_observed"][0]], "price": [fc["last_observed"][1]], "kind": ["observed"]})
            fdf = pd.DataFrame(fc["forecast"], columns=["month", "price"]); fdf["kind"] = "forecast"
            st.line_chart(pd.concat([hist, fdf]).set_index("month")["price"])
            st.caption(f"model: {fc['model']} · low-confidence flag applies when expected error exceeds 10 %")

    with right:
        st.subheader("Provenance")
        if sql:
            with st.expander("SQL evidence", expanded=True):
                st.code(sql.get("sql") or "", language="sql")
                if sql.get("error"):
                    st.error(sql["error"])
                elif sql.get("rows"):
                    st.dataframe(pd.DataFrame(sql["rows"], columns=sql["columns"]), use_container_width=True, height=180)
        if res.get("docs"):
            with st.expander("Document evidence", expanded=True):
                for src, chunk, score in res["docs"]:
                    st.markdown(f"**{src}** (score {score:.2f})  \n{chunk}")
        if fc:
            with st.expander("Forecast evidence", expanded=False):
                st.json(fc)

    st.subheader("Follow-up questions")
    follow = ["Compare this with the previous year.", "Show the monthly series for the same market.", "Which market was cheapest in the same period?"]
    cols = st.columns(len(follow))
    for c, f in zip(cols, follow):
        if c.button(f):
            st.session_state["q"] = f
            st.rerun()
