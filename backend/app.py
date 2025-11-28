import os
import sqlite3
import json
import requests
import logging
import socket
from flask import Flask, request, jsonify
from flask_cors import CORS
from sqlalchemy import create_engine, inspect
from chromadb import HttpClient
from chromadb.config import Settings
from langchain_ollama import OllamaLLM, OllamaEmbeddings
# Set up logging
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

app = Flask(__name__)
CORS(app)

# Environment config
SQLITE_PATH = os.environ.get("SQLITE_PATH", "/data/sample.db")
OLLAMA_URL = f"http://{os.environ.get('OLLAMA_HOST', 'ollama')}:{os.environ.get('OLLAMA_PORT', '11434')}"
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "mistral")
CHROMA_HOST = os.environ.get("CHROMADB_HOST", "localhost")
CHROMA_PORT = int(os.environ.get("CHROMADB_PORT", 8000))

# Initialize global vector client/collection
chroma_client = HttpClient(host=CHROMA_HOST, port=CHROMA_PORT, settings=Settings(anonymized_telemetry=False))
schema_collection = chroma_client.get_or_create_collection("db_schema")
embedder = OllamaEmbeddings(base_url=OLLAMA_URL, model=OLLAMA_MODEL)
llm = OllamaLLM(base_url="http://ollama:11434", model="mistral")

def get_db_connection():
    conn = sqlite3.connect(SQLITE_PATH)
    conn.row_factory = sqlite3.Row
    return conn

@app.route("/generate_sql", methods=["POST"])
def generate_sql():
    data = request.get_json()
    user_query = data.get("query", "").strip()
    logger.info(f"📥 Received query: {user_query}")
    
    # Step 1: Embed user query
    embedded_prompt = embedder.embed_query(user_query)
    docs = schema_collection.query(query_embeddings=[embedded_prompt], n_results=1)

    if not docs.get("documents") or not docs["documents"][0]:
        return {"response": "❌ No matching schema found in Chroma DB. Please ensure schema is embedded."}

    related_schema = docs["documents"][0][0]
    logger.info(f"🔍 Closest schema: {related_schema}")

    # Step 2: Prompt for SQL generation with improved schema guidance
    sql_prompt = f"""
        You are a SQLite query generator.
        Follow these rules:
        1. Generate precise, efficient SQLite-compliant queries based on schema analysis.
        2. Use ONLY the tables and relationships defined in the schema below.
        3. The database has ONLY these tables: customers, products, orders, and order_details and do not use any other tables.
        4. Use a maximum limit of 1000 whenever a limit is not specified.
        5. Always use the column names provided in the schema and never reference columns outside of that.
        6. Use SQLite-specific features when appropriate.
        7. Make sure that the query fully answers the user's question.
        8. NEVER reference tables that are not explicitly defined in the schema.
        9. For questions about sales or purchases, use the order_details table which contains quantity data.
        
        Available tables and relationships:
        - customers (customer_id, first_name, last_name, email, state, city, signup_date)
        - products (product_id, name, category, price, inventory)
        - orders (order_id, customer_id, order_date, total_amount, status)
        - order_details (id, order_id, product_id, quantity, price)
        
        Relationships:
        - orders.customer_id references customers.customer_id
        - order_details.order_id references orders.order_id
        - order_details.product_id references products.product_id

        User: Using this schema analysis {related_schema}, generate a SQLite query FOR: {user_query}

        Always Return pure JSON in the format:
        {{
          "query": "string",
          "explanation": "string"
        }}
        """

    try:
        response_json = llm.invoke(sql_prompt)
        logger.info(f"SQLite LLM Response: {response_json}")
        
        try:
            parsed = json.loads(response_json)
            val_sql = parsed.get("query")
            explanation = parsed.get("explanation", "")
            return jsonify({
                "sql": val_sql,
                "explanation": explanation
            })
        except json.JSONDecodeError:
            logger.error(f"Failed to parse JSON response: {response_json}")
            return jsonify({"response": "❌ Failed to parse JSON response from LLM."})
    except Exception as e:
        logger.error(f"Error generating SQL: {str(e)}")
        return jsonify({"response": f"❌ Failed to generate SQL query: {str(e)}"})


@app.route("/schema", methods=["GET"])
def get_schema():
    try:
        engine = create_engine(f"sqlite:///{SQLITE_PATH}")
        inspector = inspect(engine)
        schema = {}
        for table_name in inspector.get_table_names():
            columns = [{"Column Name": col["name"], "Type": str(col["type"])} for col in inspector.get_columns(table_name)]
            schema[table_name] = columns
        return jsonify(schema)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# -----------------------------------
# Initialize SQLite database
def init_sample_db():
    logger.info("🛠 Initializing sample SQLite database...")
    conn = sqlite3.connect(SQLITE_PATH)
    cursor = conn.cursor()

    # Create sample tables
    cursor.executescript("""
    CREATE TABLE IF NOT EXISTS customers (
        customer_id INTEGER PRIMARY KEY,
        first_name TEXT NOT NULL,
        last_name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        state TEXT,
        city TEXT,
        signup_date DATE
    );
    CREATE TABLE IF NOT EXISTS products (
        product_id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        category TEXT,
        price DECIMAL(10, 2) NOT NULL,
        inventory INTEGER DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS orders (
        order_id INTEGER PRIMARY KEY,
        customer_id INTEGER,
        order_date DATE NOT NULL,
        total_amount DECIMAL(10, 2) NOT NULL,
        status TEXT DEFAULT 'pending',
        FOREIGN KEY (customer_id) REFERENCES customers (customer_id)
    );
    CREATE TABLE IF NOT EXISTS order_details (
        id INTEGER PRIMARY KEY,
        order_id INTEGER,
        product_id INTEGER,
        quantity INTEGER NOT NULL,
        price DECIMAL(10, 2) NOT NULL,
        FOREIGN KEY (order_id) REFERENCES orders (order_id),
        FOREIGN KEY (product_id) REFERENCES products (product_id)
    );
    """)

    # Insert sample data only if empty
    cursor.execute("SELECT COUNT(*) FROM customers")
    if cursor.fetchone()[0] == 0:
        logger.info("Adding sample data...")
        cursor.executescript("""
        INSERT INTO customers (first_name, last_name, email, state, city, signup_date) VALUES
            ('John', 'Doe', 'john.doe@example.com', 'California', 'Los Angeles', '2023-01-15'),
            ('Jane', 'Smith', 'jane.smith@example.com', 'New York', 'Brooklyn', '2023-02-20');
        INSERT INTO products (name, category, price, inventory) VALUES
            ('Laptop', 'Electronics', 1200.00, 30),
            ('Phone', 'Electronics', 800.00, 50);
        """)
    
    conn.commit()
    conn.close()

# -----------------------------------
# Initialize Chroma Vectorstore
def init_vector_store():
    logger.info("🚀 Initializing Chroma Vectorstore...")

    global chroma_client, schema_collection, embedder

    chroma_client = HttpClient(host=CHROMA_HOST, port=CHROMA_PORT, settings=Settings(anonymized_telemetry=False))
    schema_collection = chroma_client.get_or_create_collection(name="db_schema")

    embedder = OllamaEmbeddings(base_url=OLLAMA_URL, model="nomic-embed-text")

    # If already populated, skip
   # if schema_collection.count() > 0:
    #    logger.info(f"🟡 Vector DB already initialized with {schema_collection.count()} entries. Clearing for fresh initialization.")
     #   schema_collection.delete(where={})

    # Prepare richer semantic schema descriptions
    schema_docs = [
        {
            "doc": """
Database Schema Overview:
The database contains four tables: customers, products, orders, and order_details.
These tables support an e-commerce system where customers can place orders for products.

The 'customers' table contains:
- customer_id (PRIMARY KEY)
- first_name
- last_name
- email
- state
- city
- signup_date
""",
            "id": "table_customers"
        },
        {
            "doc": """
The 'products' table contains:
- product_id (PRIMARY KEY)
- name
- category
- price
- inventory
""",
            "id": "table_products"
        },
        {
            "doc": """
The 'orders' table contains:
- order_id (PRIMARY KEY)
- customer_id (FOREIGN KEY references customers.customer_id)
- order_date
- total_amount
- status
""",
            "id": "table_orders"
        },
        {
            "doc": """
The 'order_details' table contains:
- id (PRIMARY KEY)
- order_id (FOREIGN KEY references orders.order_id)
- product_id (FOREIGN KEY references products.product_id)
- quantity
- price

This table records which products were included in each order, with what quantity and at what price.
To find top-selling products by quantity, you need to sum the quantity field in this table and group by product_id.
""",
            "id": "table_order_details"
        },
        {
            "doc": """
RELATIONSHIPS:
- orders.customer_id references customers.customer_id
- order_details.order_id references orders.order_id
- order_details.product_id references products.product_id

COMMON QUERY TYPES:
1. For sales analysis, sum quantities in order_details and join with products.
2. For customer purchasing patterns, join customers with orders and order_details.
3. For inventory management, compare products.inventory with sum of order_details.quantity.
""",
            "id": "relationships"
        },
        {
            "doc": "Show me all customers from cityname",
            "id": "SELECT * FROM customers WHERE state = cityname ;"
        },
        {
            "doc": "List customers who signed up in the last 30 days",
            "id": "SELECT * FROM customers WHERE signup_date >= date('now', '-30 day');"
        },
        {
            "doc": "Which are the top-selling products by quantity?",
            "id": """SELECT p.name, SUM(od.quantity) AS total_quantity
                  FROM order_details od
                  JOIN products p ON od.product_id = p.product_id
                  GROUP BY p.product_id, p.name
                  ORDER BY total_quantity DESC LIMIT 10;"""
                  SELECT products.product_id, products.name, SUM(order_details.quantity) as 
                  total_quantity FROM order_details INNER JOIN products ON order_details.product_id =
                   products.product_id INNER JOIN orders ON order_details.order_id = orders.order_id GROUP BY products.product_id ORDER BY total_quantity DESC LIMIT 10
        },
        {
            "doc": "What's the total revenue per product category?",
            "id": """SELECT p.category, SUM(od.price * od.quantity) AS total_revenue
                  FROM order_details od
                  JOIN products p ON od.product_id = p.product_id
                  GROUP BY p.category
                  ORDER BY total_revenue DESC;"""
        },
        SELECT products.category, SUM(order_details.quantity * order_details.price) AS total_revenue 
        FROM order_details JOIN orders ON order_details.order_id = orders.order_id JOIN customers 
        ON orders.customer_id = customers.customer_id JOIN products ON 
        order_details.product_id = products.product_id GROUP BY products.category;
        {
            "doc": "Which customers spent the most?",
            "id": """SELECT c.customer_id, c.first_name || ' ' || c.last_name AS customer_name, 
                  SUM(o.total_amount) AS total_spent
                  FROM customers c
                  JOIN orders o ON c.customer_id = o.customer_id
                  GROUP BY c.customer_id
                  ORDER BY total_spent DESC LIMIT 10;"""
        }
    ]

    docs = [entry["doc"] for entry in schema_docs]
    ids = [entry["id"] for entry in schema_docs]

    vectors = embedder.embed_documents(docs)
    schema_collection.add(documents=docs, embeddings=vectors, ids=ids)

    logger.info(f"✅ Embedded {len(docs)} enriched schema documents into Chroma.")

if __name__ == "__main__":
    init_sample_db()
    init_vector_store()
    app.run(host="0.0.0.0", port=5000, debug=True)
