AtliQ T-Shirts Database Q&A System

This project allows users to ask questions in plain English about a T-shirt inventory stored in a PostgreSQL database. The system converts those questions into SQL using Google Gemini AI and returns the result.
It is built using Streamlit, LangChain, PostgreSQL, and Gemini.

1. What this project does

Many people do not know SQL, but still want to check stock, prices, discounts, or inventory details.
This system solves that problem by allowing natural language questions like:

“How many medium-size black T-shirts are left?”

“Which brands are in stock?”

“Show me all T-shirts that have discounts.”

The AI automatically converts the question into SQL, runs it on the database, and shows the result.

2. Technology Used

Streamlit — user interface

Google Gemini (gemini-2.5-flash) — converts English questions into SQL

LangChain SQLDatabaseChain — executes SQL safely

PostgreSQL — inventory database

SQLAlchemy — database connection

Python — backend logic

You must set two environment variables:

GEMINI_API_KEY

DATABASE_URL

3. Database Structure
t_shirts table

id

brand

color

size

price

stock_quantity

discounts table

id

tshirt_id

pct_discount

The system can answer questions involving stock, pricing, discounts, and totals.

4. How It Works Internally

User enters a normal English question.

Gemini receives a prompt containing few-shot examples.

Gemini generates a SQL query.

The query is executed on PostgreSQL.

The result is returned to the user.

The system also caches results to reduce API calls.

5. Real-World Example

A person wants to check how many T-shirts are left, but they do not know SQL.

Question:

How many medium black t shirts are left in stock