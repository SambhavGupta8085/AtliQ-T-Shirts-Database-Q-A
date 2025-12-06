# AtliQ T-Shirts Database Q&A System

## Overview

This is a natural language to SQL query system for T-shirt inventory management. The application allows users to ask questions about T-shirt inventory in plain English, which are then converted to SQL queries using Google Gemini AI and executed against a PostgreSQL database. The system includes inventory management features, query caching, and data visualization capabilities.

## User Preferences

Preferred communication style: Simple, everyday language.

## System Architecture

### Frontend Architecture

**Problem**: Need an interactive interface for users to query inventory data using natural language.

**Solution**: Streamlit-based web application with session state management.

**Key Design Decisions**:
- Streamlit provides rapid development with built-in state management and caching
- Session state tracks query history for user context
- Page configuration optimized for wide layout to display data tables and visualizations
- Caching decorators (`@st.cache_data`, `@st.cache_resource`) minimize database calls and API requests

**Pros**: Fast development, built-in reactive UI, easy deployment
**Cons**: Limited customization compared to full frontend frameworks

### AI/LLM Integration

**Problem**: Convert natural language questions into accurate SQL queries for inventory data.

**Solution**: Google Gemini AI (gemini-2.5-flash) with LangChain's SQLDatabaseChain and few-shot learning.

**Key Design Decisions**:
- Few-shot prompting with 6 example question-SQL-answer triplets to guide the model
- PostgreSQL-specific prompt engineering to ensure correct syntax
- Query hashing for cache key generation to avoid redundant API calls
- Temperature set to 0.1 for deterministic, consistent query generation
- LangChain's SQLDatabaseChain handles the complete flow: question → SQL → execution → natural language answer

**Alternatives Considered**: Direct SQL generation without few-shot examples would be less accurate for domain-specific queries involving discounts and revenue calculations.

**Pros**: High accuracy for inventory queries, cost-effective with free tier, cached responses reduce API costs
**Cons**: Requires careful prompt engineering, dependent on external API availability

### Database Architecture

**Problem**: Store and query T-shirt inventory and discount information efficiently.

**Solution**: PostgreSQL relational database with two normalized tables.

**Schema Design**:
- `t_shirts` table: Core inventory data (brand, color, size, price, stock_quantity)
- `discounts` table: Separate discount management linked via foreign key to t_shirts
- Primary keys use serial (auto-increment) for simple ID management
- Foreign key relationship enforces referential integrity

**Key Design Decisions**:
- Normalization separates discounts from base inventory to allow flexible discount management
- Stock quantity and pricing stored as integers for simplicity
- SQLAlchemy for database connections with connection pooling
- Parameterized queries using text() to prevent SQL injection

**Pros**: Clean separation of concerns, flexible discount management, data integrity
**Cons**: Requires JOIN operations for discount-related queries

### Caching Strategy

**Problem**: Minimize redundant database queries and expensive LLM API calls.

**Solution**: Multi-level caching using Streamlit's caching decorators and query hashing.

**Key Design Decisions**:
- `@st.cache_resource` for LLM instance and database connection (persists across reruns)
- `@st.cache_data(ttl=300)` for inventory data (5-minute expiration)
- MD5 hashing of normalized questions for cache key generation
- Manual cache clearing when inventory data changes (stock updates, discount changes)

**Pros**: Significant performance improvement, reduced API costs, better user experience
**Cons**: Cache invalidation must be manually managed for data mutations

### Data Access Layer

**Problem**: Provide safe, efficient database operations for queries and updates.

**Solution**: SQLAlchemy engine with connection context managers and parameterized queries.

**Key Design Decisions**:
- Environment variable for DATABASE_URL to support different environments
- Connection pooling via SQLAlchemy engine
- Context managers (`with engine.connect()`) ensure proper connection cleanup
- Parameterized queries using named parameters prevent SQL injection
- Explicit transaction commits for write operations
- pandas read_sql for efficient data frame creation from query results

**Pros**: Safe from SQL injection, automatic resource cleanup, efficient connection management
**Cons**: Requires careful transaction management for data consistency

### Few-Shot Learning Implementation

**Problem**: Ensure LLM generates accurate SQL for complex inventory queries involving discounts and aggregations.

**Solution**: Six hand-crafted example queries covering common inventory question patterns.

**Key Design Decisions**:
- Examples cover: simple filters, aggregations, discount calculations, revenue projections
- Complex queries demonstrate JOIN patterns with COALESCE for handling missing discounts
- Examples use both SUM and COUNT aggregations
- Discount calculation pattern: `total_amount * ((100-COALESCE(discounts.pct_discount,0))/100)`
- FewShotPromptTemplate in LangChain integrates examples into the system prompt

**Pros**: Dramatically improves query accuracy for domain-specific patterns
**Cons**: Requires manual curation and maintenance of example queries

## External Dependencies

### Third-Party Services
- **Google Gemini API**: LLM service for natural language to SQL conversion
  - Model: gemini-2.5-flash (free tier)
  - Authentication: GEMINI_API_KEY environment variable
  - Used via: langchain_google_genai.ChatGoogleGenerativeAI

### Database
- **PostgreSQL**: Primary data store
  - Connection: DATABASE_URL environment variable
  - Access via: SQLAlchemy engine and LangChain SQLDatabase utility
  - Schema: t_shirts and discounts tables

### Python Packages
- **Streamlit**: Web application framework
- **LangChain**: LLM orchestration framework
  - langchain_google_genai: Gemini integration
  - langchain_community.utilities: SQL database utilities
  - langchain_experimental.sql: SQLDatabaseChain
  - langchain_core.prompts: Prompt templating
- **SQLAlchemy**: Database ORM and connection management
- **pandas**: Data manipulation for inventory visualizations
- **hashlib**: Query hashing for cache keys (standard library)

### Environment Configuration
Required environment variables:
- `DATABASE_URL`: PostgreSQL connection string
- `GEMINI_API_KEY`: Google Gemini API authentication key