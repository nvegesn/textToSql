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
schema_collection = chroma_client.get_or_create_collection("db_schema_v3")
embedder = OllamaEmbeddings(base_url=OLLAMA_URL, model="nomic-embed-text")
llm = OllamaLLM(base_url=OLLAMA_URL, model="mistral", timeout=300.0)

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
    docs = schema_collection.query(query_embeddings=[embedded_prompt], n_results=3)

    if not docs.get("documents") or not docs["documents"][0]:
        return {"response": "❌ No matching schema found in Chroma DB. Please ensure schema is embedded."}

    related_schema = "\n".join(docs["documents"][0])
    logger.info(f"🔍 Closest schema: {related_schema}")

    # Step 2: Prompt for SQL generation with improved schema guidance
    FULL_SCHEMA_CONTEXT = """
    The database contains four tables:
    
    1. customers:
       - customer_id (PRIMARY KEY)
       - first_name, last_name, email
       - state, city: Use these for location.
       - signup_date
    
    2. products:
       - product_id (PRIMARY KEY)
       - name, category, price
       - inventory: The CURRENT available stock. 0 means out of stock.
    
    3. orders:
       - order_id (PRIMARY KEY)
       - customer_id (FOREIGN KEY -> customers)
       - order_date, total_amount, status
    
    4. order_details:
       - id (PRIMARY KEY)
       - order_id (FOREIGN KEY -> orders)
       - product_id (FOREIGN KEY -> products)
       - quantity: usage for sales counts.
       - price: price at time of purchase.
    
    Join Paths & Relationships:
    - customers <-> orders (on customer_id)
    - orders <-> order_details (on order_id)
    - order_details <-> products (on product_id)
    - To link customers to products, you MUST go through orders AND order_details.
    """

    sql_prompt = f"""
        You are a SQLite query generator.
        
        CONTEXT RULES:
        1. Use the "Schema Definition" below as the ABSOLUTE TRUTH.
        2. Pay attention to "Join Paths". Do NOT skip tables in a relationship chain. 'order_details' does NOT have 'customer_id'.
        3. IGNORE any non-existent tables (like 'address'). Use 'customers' table for state/city.
        4. **EFFICIENCY RULE:** Do NOT join tables unnecessarily. If the answer is in one table (e.g. price is in products), use ONLY that table.
        5. **SEMANTICS:** 'Price' or 'Expensive' refers to `products.price` (Catalog Price) by default. Use `order_details` only for 'Revenue' or 'Sold'.
        6. Answer the "User Question" with a single JSON response.
        
        Schema Definition:
        {FULL_SCHEMA_CONTEXT}
        
        Similar Examples (for logic reference only):
        {related_schema}
        
        User Question: {user_query}
        
        Response Format:
        Return ONLY a single valid JSON object.
        {{
          "query": "SELECT ...",
          "explanation": "Brief explanation"
        }}
        """

    try:
        response_json = llm.invoke(sql_prompt)
        logger.info(f"SQLite LLM Response: {response_json}")
        
        # Robust JSON extraction
        try:
            # Try parsing directly
            parsed = json.loads(response_json)
        except json.JSONDecodeError:
            # Try extracting JSON from text/markdown
            import re
            match = re.search(r'\{.*\}', response_json, re.DOTALL)
            if match:
                try:
                    parsed = json.loads(match.group(0))
                except:
                   return jsonify({"response": "❌ LLM generated invalid JSON."})
            else:
                 return jsonify({"response": "❌ No JSON found in LLM response."})

        val_sql = parsed.get("query")
        explanation = parsed.get("explanation", "")
        return jsonify({
            "sql": val_sql,
            "explanation": explanation
        })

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

@app.route("/execute_sql", methods=["POST"])
def execute_sql():
    """Execute a SQL query and return the results"""
    try:
        data = request.get_json()
        sql_query = data.get("sql", "").strip()
        
        if not sql_query:
            return jsonify({"error": "No SQL query provided"}), 400
        
        logger.info(f"🔄 Executing SQL: {sql_query}")
        
        # Execute the query
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(sql_query)
        
        # Fetch results
        rows = cursor.fetchall()
        
        # Convert rows to list of dictionaries
        columns = [description[0] for description in cursor.description]
        data_list = [dict(zip(columns, row)) for row in rows]
        
        conn.close()
        
        logger.info(f"✅ Query returned {len(data_list)} rows")
        
        return jsonify({
            "data": data_list,
            "row_count": len(data_list)
        })
        
    except Exception as e:
        logger.error(f"❌ Error executing SQL: {str(e)}")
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
        INSERT OR IGNORE INTO customers (customer_id, first_name, last_name, email, state, city, signup_date) VALUES
            (1, 'John', 'Doe', 'john.doe@example.com', 'California', 'Los Angeles', '2023-01-15'),
            (2, 'Jane', 'Smith', 'jane.smith@example.com', 'New York', 'Brooklyn', '2023-02-20'),
            (3, 'Alice', 'Johnson', 'alice.j@example.com', 'Texas', 'Austin', '2023-03-10'),
            (4, 'Bob', 'Brown', 'bob.brown@example.com', 'Florida', 'Miami', '2023-04-05'),
            (5, 'Charlie', 'Davis', 'charlie.d@example.com', 'Illinois', 'Chicago', '2023-05-12');

        INSERT OR IGNORE INTO products (product_id, name, category, price, inventory) VALUES
            (1, 'Laptop', 'Electronics', 1200.00, 30),
            (2, 'Smartphone', 'Electronics', 800.00, 50),
            (3, 'Headphones', 'Electronics', 150.00, 100),
            (4, 'Desk Chair', 'Furniture', 200.00, 20),
            (5, 'Coffee Table', 'Furniture', 120.00, 15);
        """)

    # Insert orders if empty
    cursor.execute("SELECT COUNT(*) FROM orders")
    if cursor.fetchone()[0] == 0:
        logger.info("Adding sample orders...")
        cursor.executescript("""
        INSERT INTO orders (order_id, customer_id, order_date, total_amount, status) VALUES
            (1, 1, '2023-01-20', 2000.00, 'completed'),
            (2, 2, '2023-02-25', 800.00, 'completed'),
            (3, 3, '2023-03-15', 150.00, 'pending'),
            (4, 1, '2023-04-10', 1200.00, 'shipped'),
            (5, 4, '2023-05-01', 320.00, 'completed');

        INSERT INTO order_details (id, order_id, product_id, quantity, price) VALUES
            (1, 1, 1, 1, 1200.00), -- Laptop
            (2, 1, 2, 1, 800.00),  -- Phone
            (3, 2, 2, 1, 800.00),  -- Phone
            (4, 3, 3, 1, 150.00),  -- Headphone
            (5, 4, 1, 1, 1200.00), -- Laptop
            (6, 5, 5, 2, 120.00);  -- Coffee Table x2
        """)
    
    conn.commit()
    conn.close()

# -----------------------------------
# Initialize Chroma Vectorstore
def init_vector_store():
    logger.info("🚀 Initializing Chroma Vectorstore...")

    global chroma_client, schema_collection, embedder

    chroma_client = HttpClient(host=CHROMA_HOST, port=CHROMA_PORT, settings=Settings(anonymized_telemetry=False))
    schema_collection = chroma_client.get_or_create_collection(name="db_schema_v3")

    embedder = OllamaEmbeddings(base_url=OLLAMA_URL, model="nomic-embed-text")

    # If already populated, skip
    if schema_collection.count() > 0:
        logger.info(f"✅ Vector DB already initialized with {schema_collection.count()} entries. Skipping re-initialization.")
        return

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
The 'products' table contains product information:
- product_id (PRIMARY KEY)
- name: The name of the product.
- category: The category the product belongs to (e.g., Electronics, Furniture).
- price: The price of a single unit.
- inventory: The CURRENT quantity in stock. If inventory is 0, the product is out of stock.
""",
            "id": "table_products"
        },
        {
            "doc": """
The 'orders' table contains order headers:
- order_id (PRIMARY KEY)
- customer_id (FOREIGN KEY references customers.customer_id)
- order_date: The date the order was placed (YYYY-MM-DD).
- total_amount: The total cost of the order.
- status: The current status of the order (e.g., 'pending', 'completed', 'shipped').
""",
            "id": "table_orders"
        },
        {
            "doc": """
The 'order_details' table contains line items for each order:
- id (PRIMARY KEY)
- order_id: References orders.order_id
- product_id: References products.product_id
- quantity: The number of units purchased in this line item.
- price: The price per unit at the time of purchase.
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
        },
        {
            "doc": "What's the total revenue per product category?",
            "id": """SELECT p.category, SUM(od.price * od.quantity) AS total_revenue
                  FROM order_details od
                  JOIN products p ON od.product_id = p.product_id
                  GROUP BY p.category
                  ORDER BY total_revenue DESC;"""
        },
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
