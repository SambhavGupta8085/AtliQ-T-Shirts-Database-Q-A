# Using Gemini integration (python_gemini blueprint)
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_community.utilities import SQLDatabase
from langchain_experimental.sql import SQLDatabaseChain
from langchain_core.prompts import FewShotPromptTemplate, PromptTemplate
from langchain_experimental.sql.prompt import PROMPT_SUFFIX

from few_shots import few_shots

import os
import hashlib
import streamlit as st


@st.cache_resource
def get_db_connection():
    """Cache the database connection to avoid reconnecting on each query."""
    database_url = os.environ.get("DATABASE_URL")
    return SQLDatabase.from_uri(database_url, sample_rows_in_table_info=3)


@st.cache_resource
def get_llm():
    """Cache the LLM instance. Using gemini-2.5-flash (free tier model)."""
    return ChatGoogleGenerativeAI(
        model="gemini-2.5-flash",
        google_api_key=os.environ.get("GEMINI_API_KEY"),
        temperature=0.1
    )


def get_query_hash(question: str) -> str:
    """Generate a hash for the query to use as cache key."""
    return hashlib.md5(question.lower().strip().encode()).hexdigest()


def get_few_shot_db_chain():
    db = get_db_connection()
    llm = get_llm()

    postgres_prompt = """You are a PostgreSQL expert. Given an input question, first create a syntactically correct PostgreSQL query to run, then look at the results of the query and return the answer to the input question.
    Unless the user specifies in the question a specific number of examples to obtain, query for at most {top_k} results using the LIMIT clause as per PostgreSQL. You can order the results to return the most informative data in the database.
    Never query for all columns from a table. You must query only the columns that are needed to answer the question. Wrap each column name in double quotes (") only if needed to denote them as delimited identifiers.
    Pay attention to use only the column names you can see in the tables below. Be careful to not query for columns that do not exist. Also, pay attention to which column is in which table.
    Pay attention to use CURRENT_DATE function to get the current date, if the question involves "today".
    
    Use the following format:
    
    Question: Question here
    SQLQuery: Query to run with no pre-amble
    SQLResult: Result of the SQLQuery
    Answer: Final answer here
    
    No pre-amble.
    """

    example_prompt = PromptTemplate(
        input_variables=["Question", "SQLQuery", "SQLResult", "Answer"],
        template="\nQuestion: {Question}\nSQLQuery: {SQLQuery}\nSQLResult: {SQLResult}\nAnswer: {Answer}",
    )

    few_shot_prompt = FewShotPromptTemplate(
        examples=few_shots,
        example_prompt=example_prompt,
        prefix=postgres_prompt,
        suffix=PROMPT_SUFFIX,
        input_variables=["input", "table_info", "top_k"],
    )
    
    chain = SQLDatabaseChain.from_llm(llm, db, verbose=True, prompt=few_shot_prompt)
    return chain


def run_query_with_cache(question: str) -> tuple:
    """Run query with caching. Returns (response, from_cache)."""
    if "query_cache" not in st.session_state:
        st.session_state.query_cache = {}
    
    query_hash = get_query_hash(question)
    
    if query_hash in st.session_state.query_cache:
        return st.session_state.query_cache[query_hash], True
    
    chain = get_few_shot_db_chain()
    response = chain.run(question)
    
    st.session_state.query_cache[query_hash] = response
    
    return response, False


def parse_admin_command(command: str, inventory_context: str) -> dict:
    """Parse natural language admin command and return action details."""
    llm = get_llm()
    
    prompt = f"""You are an inventory management assistant. Parse the following admin command and extract the action.

Current inventory context:
{inventory_context}

Admin command: {command}

Respond in this exact JSON format only (no markdown, no extra text):
{{"action": "update_stock" or "update_discount" or "unknown", "operation": "set" or "increase" or "decrease", "brand": "brand name or null", "color": "color or null", "size": "size or null", "t_shirt_id": id_number or null, "value": number_value, "message": "human readable confirmation"}}

IMPORTANT: 
- Use "set" for absolute values: "set to X", "make it X", "change to X"
- Use "increase" for additions: "add X", "increase by X", "add X more"
- Use "decrease" for reductions: "reduce by X", "remove X", "decrease by X"

Examples:
- "Set Nike white XL stock to 100" -> {{"action": "update_stock", "operation": "set", "brand": "Nike", "color": "White", "size": "XL", "t_shirt_id": null, "value": 100, "message": "Set stock for Nike White XL to 100"}}
- "Increase Levi black M stock by 50" -> {{"action": "update_stock", "operation": "increase", "brand": "Levi", "color": "Black", "size": "M", "t_shirt_id": null, "value": 50, "message": "Increase stock for Levi Black M by 50"}}
- "Reduce Nike red S stock by 20" -> {{"action": "update_stock", "operation": "decrease", "brand": "Nike", "color": "Red", "size": "S", "t_shirt_id": null, "value": 20, "message": "Decrease stock for Nike Red S by 20"}}
- "Add 20% discount to t-shirt id 5" -> {{"action": "update_discount", "operation": "set", "brand": null, "color": null, "size": null, "t_shirt_id": 5, "value": 20, "message": "Set 20% discount for t-shirt ID 5"}}

Only return valid JSON, nothing else."""

    response = llm.invoke(prompt)
    
    import json
    try:
        content = response.content.strip()
        if content.startswith("```"):
            content = content.split("```")[1]
            if content.startswith("json"):
                content = content[4:]
        return json.loads(content.strip())
    except:
        return {"action": "unknown", "message": "Could not parse command. Please try again with a clearer instruction."}
