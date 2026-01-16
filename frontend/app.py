import streamlit as st
import requests
import pandas as pd
import json
import os

# Get backend URL from env or default to localhost
st.set_page_config(page_title="askData Text-to-SQL", layout="wide")
BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:5000")
st.sidebar.info(f"🔌 Backend URL: {BACKEND_URL}")


st.title("askData: Text-to-SQL Assistant")

# Database schema section
with st.expander("Database Schema", expanded=False):
    try:
        schema_response = requests.get(f"{BACKEND_URL}/schema")
        schema = schema_response.json()

        st.subheader("Available Tables")
        for table, columns in schema.items():
            st.markdown(f"### 🗂️ `{table}`")
            df = pd.DataFrame(columns, columns=["Column Name", "Type"])
            st.table(df)

    except Exception as e:
        st.error(f"❌ Failed to load schema: {str(e)}")

# Text area with session state binding
user_query = st.text_area("Ask a question about your data:", height=100, key="user_query")

# Generate SQL Button
if st.button("Generate SQL"):
    if user_query.strip():
        with st.spinner("🤖 Generating SQL query..."):
            try:
                response = requests.post(
                    f"{BACKEND_URL}/generate_sql",
                    json={"query": user_query}
                )
                response_data = response.json()
                
                # Store in session state
                st.session_state.generated_sql = response_data.get("sql", "")
                st.session_state.explanation = response_data.get("explanation", "")
                # Clear previous results if any
                if "query_results" in st.session_state:
                    del st.session_state.query_results

            except Exception as e:
                st.error(f"❌ Error: {str(e)}")
    else:
        st.warning("⚠️ Please enter a question first.")

# Display Generated SQL if available
if "generated_sql" in st.session_state and st.session_state.generated_sql:
    col1, col2 = st.columns(2)

    with col1:
        st.subheader("🧠 Generated SQL")
        st.code(st.session_state.generated_sql, language="sql")

        # Execute Query Button
        if st.button("▶️ Execute Query"):
            with st.spinner("Running query..."):
                try:
                    exec_response = requests.post(
                        f"{BACKEND_URL}/execute_sql",
                        json={"sql": st.session_state.generated_sql}
                    )
                    st.session_state.query_results = exec_response.json()
                except Exception as e:
                    st.error(f"❌ Execution Error: {str(e)}")

        # Display results if available
        if "query_results" in st.session_state:
            results = st.session_state.query_results
            st.subheader("📊 Query Results")
            if results.get("data"):
                df = pd.DataFrame(results["data"])
                st.dataframe(df)

                # Offer download
                csv = df.to_csv(index=False).encode("utf-8")
                st.download_button(
                    "⬇️ Download Results as CSV",
                    data=csv,
                    file_name="query_results.csv",
                    mime="text/csv"
                )
            elif results.get("error"):
                 st.error(f"❌ Database Error: {results.get('error')}")
            else:
                st.info("ℹ️ Query returned no results.")

    with col2:
        st.subheader("📝 Explanation")
        st.write(st.session_state.get("explanation", "No explanation provided."))

# Sidebar examples
st.sidebar.header("💡 Example Questions")
examples = [

]

for example in examples:
    if st.sidebar.button(example):
        st.session_state.user_query = example
        st.experimental_rerun()
