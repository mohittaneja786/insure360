
import streamlit as st
import os
import re

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.serving import (
    ChatMessage,
    ChatMessageRole
)

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

st.set_page_config(
    page_title="Insure360",
    page_icon="🛡️"
)

st.title("🛡️ Insure360 AI Assistant")

LLM_ENDPOINT = os.getenv(
    "LLM_ENDPOINT",
    "databricks-gpt-oss-20b"
)

WAREHOUSE_ID = os.getenv("DATABRICKS_WAREHOUSE_ID")

CATALOG = "insure360"


# ==========================================
# INSURE360 TABLE REGISTRY
# ==========================================

CATALOG = "insure360"

TABLE_REGISTRY = {
    # Silver Master
    "customer": "silver_master",
    "customer_cdc": "silver_master",
    "employee": "silver_master",
    "vendor": "silver_master",
    "insurance_products": "silver_master",
    "branch_master": "silver_master",
    "insurance_agents": "silver_master",

    # Silver Insurance
    "insurance_policy": "silver_insurance",
    "insurance_claims": "silver_insurance",
    "premium_transactions": "silver_insurance",
    "underwriting_records": "silver_insurance",

    # Silver Finance
    "accounts_payable": "silver_finance",
    "accounts_receivable": "silver_finance",
    "general_ledger": "silver_finance",

    # Silver Investment
    "insurance_investment_portfolio": "silver_investment",
    "investment_transactions": "silver_investment",
    "stock_market_prices": "silver_investment",
    "stock_market_daily_returns": "silver_investment"
}

# --------------------------------------------------
# DATABRICKS CLIENT
# --------------------------------------------------

@st.cache_resource
def get_workspace_client():
    return WorkspaceClient()

w = get_workspace_client()

# --------------------------------------------------
# SQL EXECUTION
# --------------------------------------------------

def execute_sql(statement):

    if not WAREHOUSE_ID:
        raise ValueError(
            "SQL Warehouse ID is not configured. "
            "Set DATABRICKS_WAREHOUSE_ID in app.yaml."
        )

    result = w.statement_execution.execute_statement(
        warehouse_id=WAREHOUSE_ID,
        statement=statement,
        wait_timeout="50s"
    )

    if result.status.state.value != "SUCCEEDED":
        raise RuntimeError(
            f"SQL execution status: {result.status.state}"
        )

    return result

# --------------------------------------------------
# BUSINESS QUESTION DETECTION
# --------------------------------------------------


def detect_count_question(question):

    q = question.lower().strip()

    # Only identify explicit count questions.
    count_intent = any(
        phrase in q
        for phrase in [
            "how many",
            "count",
            "total number",
            "number of",
            "total records",
            "number of records"
        ]
    )

    if not count_intent:
        return None

    entity_mapping = {
        # Insurance
        "insurance policies": "insurance_policy",
        "insurance policy": "insurance_policy",
        "policies": "insurance_policy",
        "policy": "insurance_policy",

        "insurance claims": "insurance_claims",
        "insurance claim": "insurance_claims",
        "claims": "insurance_claims",
        "claim": "insurance_claims",

        "premium transactions": "premium_transactions",
        "premium transaction": "premium_transactions",
        "prem transaction": "premium_transactions",

        "underwriting records": "underwriting_records",
        "underwriting record": "underwriting_records",

        # Finance
        "accounts payable": "accounts_payable",
        "account payable": "accounts_payable",
        "accounts receivable": "accounts_receivable",
        "account receivable": "accounts_receivable",
        "general ledger": "general_ledger",

        # Master
        "insurance agents": "insurance_agents",
        "insurance agent": "insurance_agents",
        "insurance products": "insurance_products",
        "insurance product": "insurance_products",

        "customers": "customer",
        "customer": "customer",
        "customer cdc": "customer_cdc",

        "employees": "employee",
        "employee": "employee",

        "vendors": "vendor",
        "vendor": "vendor",

        "branches": "branch_master",
        "branch": "branch_master",

        # Investment
        "insurance investment portfolios":
            "insurance_investment_portfolio",
        "insurance investment portfolio":
            "insurance_investment_portfolio",
        "investment portfolios":
            "insurance_investment_portfolio",
        "investment portfolio":
            "insurance_investment_portfolio",

        "investment transactions": "investment_transactions",
        "stock market daily returns": "stock_market_daily_returns",
        "daily returns": "stock_market_daily_returns",
        "stock market prices": "stock_market_prices"
    }

    # Match the longest entity phrase first.
    for entity in sorted(
        entity_mapping,
        key=len,
        reverse=True
    ):

        pattern = r"\b" + re.escape(entity) + r"\b"

        if re.search(pattern, q):
            return entity_mapping[entity]

    return None



# --------------------------------------------------
# SQL BUSINESS LOGIC
# --------------------------------------------------


def answer_business_question(question):

    table = detect_count_question(question)

    if not table:
        return None

    schema = TABLE_REGISTRY.get(table)

    if not schema:
        raise ValueError(
            f"Table {table} is not registered."
        )

    sql = f"""
        SELECT COUNT(*) AS total_count
        FROM `{CATALOG}`.`{schema}`.`{table}`
    """

    result = execute_sql(sql)

    rows = result.result.data_array or []

    if not rows:
        raise RuntimeError(
            "SQL returned no count result."
        )

    count = int(rows[0][0])

    return (
        f"Your total {table.replace('_', ' ')} "
        f"count is **{count:,}**."
    )

# --------------------------------------------------
# GENERAL LLM RESPONSE
# --------------------------------------------------

def ask_llm(question):

    response = w.serving_endpoints.query(
        name=LLM_ENDPOINT,
        messages=[
            ChatMessage(
                role=ChatMessageRole.SYSTEM,
                content=(
                    "You are Insure360, an insurance "
                    "information assistant. Explain "
                    "insurance concepts clearly. "
                    "Never invent policy coverage or "
                    "claim information. If information "
                    "is unavailable, say so."
                )
            ),
            ChatMessage(
                role=ChatMessageRole.USER,
                content=question
            )
        ],
        max_tokens=500,
        temperature=0.1
    )

    return response.choices[0].message.content

# --------------------------------------------------
# CHAT HISTORY
# --------------------------------------------------

if "messages" not in st.session_state:
    st.session_state.messages = []

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# --------------------------------------------------
# CHAT INPUT
# --------------------------------------------------

prompt = st.chat_input("Ask Insure360 anything...")

if prompt:

    st.session_state.messages.append(
        {"role": "user", "content": prompt}
    )

    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):

        try:

            st.write(
                "SQL routing:",
                detect_count_question(prompt) is not None
            )

            st.write(
                "Warehouse configured:",
                bool(WAREHOUSE_ID)
            )

            business_answer = answer_business_question(prompt)

            if business_answer is not None:

                answer = business_answer
                st.caption("Source: Databricks SQL")

            else:

                answer = ask_llm(prompt)
                st.caption("Source: LLM")

            st.markdown(answer)

            st.session_state.messages.append(
                {
                    "role": "assistant",
                    "content": answer
                }
            )

        except Exception as e:

            st.error(f"Insure360 error: {e}")
