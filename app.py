import streamlit as st
import pandas as pd
import os
from io import StringIO
from sqlalchemy import create_engine, text
from langchain_helper import run_query_with_cache, parse_admin_command

st.set_page_config(page_title="AtliQ T-Shirts Q&A", page_icon="👕", layout="wide")

BRAND_COLORS = {
    "Nike": "#FF6B35",
    "Adidas": "#1A1A2E",
    "Levi": "#C41E3A",
    "Van Heusen": "#2E8B57",
    "Puma": "#E30022"
}

COLOR_HEX = {
    "White": "#FFFFFF",
    "Black": "#1A1A1A",
    "Red": "#DC143C",
    "Blue": "#4169E1",
    "Green": "#228B22",
    "Yellow": "#FFD700",
    "Orange": "#FF8C00",
    "Purple": "#8B008B",
    "Pink": "#FF69B4",
    "Gray": "#808080",
    "Grey": "#808080",
    "Navy": "#000080",
    "Brown": "#8B4513"
}

def get_product_image_url(brand: str, color: str) -> str:
    """Generate a placeholder image URL for a t-shirt based on brand and color."""
    color_hex = COLOR_HEX.get(color.title(), "#808080").replace("#", "")
    brand_color = BRAND_COLORS.get(brand.title(), "#333333").replace("#", "")
    return f"https://placehold.co/200x200/{color_hex}/{brand_color}?text={brand}+{color}"

def get_size_badge_color(size: str) -> str:
    """Return a color for size badges."""
    size_colors = {
        "XS": "#9B59B6",
        "S": "#3498DB", 
        "M": "#27AE60",
        "L": "#F39C12",
        "XL": "#E74C3C"
    }
    return size_colors.get(size.upper(), "#95A5A6")

st.title("AtliQ T Shirts: Database Q&A 👕")

if "query_history" not in st.session_state:
    st.session_state.query_history = []

if "admin_authenticated" not in st.session_state:
    st.session_state.admin_authenticated = False

def check_admin_password(password: str) -> bool:
    """Verify admin password against stored secret."""
    admin_password = os.environ.get("ADMIN_PASSWORD", "")
    if not admin_password:
        return False
    return password == admin_password

def admin_logout():
    """Log out from admin panel."""
    st.session_state.admin_authenticated = False

def get_db_engine():
    return create_engine(os.environ.get("DATABASE_URL"))

@st.cache_data(ttl=300)
def get_inventory_data():
    """Fetch inventory data for visualizations."""
    engine = get_db_engine()
    with engine.connect() as conn:
        t_shirts_df = pd.read_sql("SELECT * FROM t_shirts", conn)
        discounts_df = pd.read_sql("SELECT * FROM discounts", conn)
    return t_shirts_df, discounts_df

def update_stock(t_shirt_id: int, new_quantity: int):
    """Update stock quantity for a t-shirt."""
    engine = get_db_engine()
    with engine.connect() as conn:
        conn.execute(text("UPDATE t_shirts SET stock_quantity = :qty WHERE t_shirt_id = :id"),
                     {"qty": new_quantity, "id": t_shirt_id})
        conn.commit()
    get_inventory_data.clear()

def add_discount(t_shirt_id: int, pct_discount: int):
    """Add or update discount for a t-shirt."""
    engine = get_db_engine()
    with engine.connect() as conn:
        existing = conn.execute(text("SELECT discount_id FROM discounts WHERE t_shirt_id = :id"),
                                {"id": t_shirt_id}).fetchone()
        if existing:
            conn.execute(text("UPDATE discounts SET pct_discount = :pct WHERE t_shirt_id = :id"),
                         {"pct": pct_discount, "id": t_shirt_id})
        else:
            conn.execute(text("INSERT INTO discounts (t_shirt_id, pct_discount) VALUES (:id, :pct)"),
                         {"id": t_shirt_id, "pct": pct_discount})
        conn.commit()
    get_inventory_data.clear()

def validate_import_csv(df: pd.DataFrame) -> tuple[bool, str, pd.DataFrame]:
    """Validate CSV data for import. Returns (is_valid, message, cleaned_df)."""
    required_columns = ['brand', 'color', 'size', 'price', 'stock_quantity']
    
    missing_cols = [col for col in required_columns if col not in df.columns]
    if missing_cols:
        return False, f"Missing required columns: {', '.join(missing_cols)}", df
    
    cleaned_df = df[required_columns].copy()
    
    cleaned_df['brand'] = cleaned_df['brand'].astype(str).str.strip()
    cleaned_df['color'] = cleaned_df['color'].astype(str).str.strip()
    cleaned_df['size'] = cleaned_df['size'].astype(str).str.strip()
    
    if cleaned_df['brand'].isna().any() or (cleaned_df['brand'] == '').any():
        return False, "Brand column contains empty values", cleaned_df
    if cleaned_df['color'].isna().any() or (cleaned_df['color'] == '').any():
        return False, "Color column contains empty values", cleaned_df
    if cleaned_df['size'].isna().any() or (cleaned_df['size'] == '').any():
        return False, "Size column contains empty values", cleaned_df
    
    try:
        cleaned_df['price'] = pd.to_numeric(cleaned_df['price'])
        if (cleaned_df['price'] <= 0).any():
            return False, "Price must be greater than 0", cleaned_df
    except ValueError:
        return False, "Price column contains invalid numeric values", cleaned_df
    
    try:
        stock_values = pd.to_numeric(cleaned_df['stock_quantity'])
        non_integers = stock_values != stock_values.astype(int)
        if non_integers.any():
            return False, "Stock quantity must be whole numbers (no decimals allowed)", cleaned_df
        cleaned_df['stock_quantity'] = stock_values.astype(int)
        if (cleaned_df['stock_quantity'] < 0).any():
            return False, "Stock quantity cannot be negative", cleaned_df
    except ValueError:
        return False, "Stock quantity column contains invalid integer values", cleaned_df
    
    valid_sizes = ['XS', 'S', 'M', 'L', 'XL']
    cleaned_df['size'] = cleaned_df['size'].str.upper()
    invalid_sizes = cleaned_df[~cleaned_df['size'].isin(valid_sizes)]['size'].unique()
    if len(invalid_sizes) > 0:
        return False, f"Invalid sizes found: {', '.join(invalid_sizes)}. Valid sizes: {', '.join(valid_sizes)}", cleaned_df
    
    return True, f"Validated {len(cleaned_df)} records ready for import", cleaned_df

def bulk_import_inventory(df: pd.DataFrame, update_existing: bool = False) -> tuple[int, int, str]:
    """Import inventory from DataFrame. Returns (added_count, updated_count, message)."""
    engine = get_db_engine()
    added = 0
    updated = 0
    
    with engine.connect() as conn:
        for _, row in df.iterrows():
            existing = conn.execute(
                text("""SELECT t_shirt_id FROM t_shirts 
                        WHERE LOWER(brand) = LOWER(:brand) 
                        AND LOWER(color) = LOWER(:color) 
                        AND UPPER(size) = UPPER(:size)"""),
                {"brand": row['brand'], "color": row['color'], "size": row['size']}
            ).fetchone()
            
            if existing:
                if update_existing:
                    conn.execute(
                        text("""UPDATE t_shirts SET price = :price, stock_quantity = :stock 
                                WHERE t_shirt_id = :id"""),
                        {"price": row['price'], "stock": row['stock_quantity'], "id": existing[0]}
                    )
                    updated += 1
            else:
                conn.execute(
                    text("""INSERT INTO t_shirts (brand, color, size, price, stock_quantity) 
                            VALUES (:brand, :color, :size, :price, :stock)"""),
                    {"brand": row['brand'], "color": row['color'], "size": row['size'],
                     "price": row['price'], "stock": row['stock_quantity']}
                )
                added += 1
        conn.commit()
    
    get_inventory_data.clear()
    return added, updated, f"Import complete: {added} added, {updated} updated"

tab1, tab2, tab3 = st.tabs(["Ask Questions", "Inventory Insights", "Admin Panel"])

with tab1:
    col1, col2 = st.columns([2, 1])

    with col1:
        question = st.text_input("Question:", placeholder="Ask about t-shirt inventory, prices, discounts...")

        if question:
            with st.spinner("Thinking..."):
                response, from_cache = run_query_with_cache(question)
            
            st.header("Answer")
            st.write(response)
            
            if from_cache:
                st.caption("Retrieved from cache")
            else:
                st.caption("Fresh query result")
                st.session_state.query_history.append({
                    "question": question,
                    "answer": response
                })

    with col2:
        st.subheader("Query History")
        
        if st.session_state.query_history:
            for i, item in enumerate(reversed(st.session_state.query_history[-10:])):
                with st.expander(f"Q: {item['question'][:50]}...", expanded=False):
                    st.write(f"**Question:** {item['question']}")
                    st.write(f"**Answer:** {item['answer']}")
            
            history_df = pd.DataFrame(st.session_state.query_history)
            csv = history_df.to_csv(index=False)
            st.download_button(
                label="Export History to CSV",
                data=csv,
                file_name="query_history.csv",
                mime="text/csv"
            )
            
            if st.button("Clear History"):
                st.session_state.query_history = []
                st.session_state.query_cache = {}
                st.rerun()
        else:
            st.info("No queries yet. Ask a question to get started!")

with tab2:
    st.subheader("Inventory Dashboard")
    
    try:
        t_shirts_df, discounts_df = get_inventory_data()
        
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("Total Stock", f"{t_shirts_df['stock_quantity'].sum():,}")
        with col2:
            st.metric("Unique Products", len(t_shirts_df))
        with col3:
            total_value = (t_shirts_df['price'] * t_shirts_df['stock_quantity']).sum()
            st.metric("Inventory Value", f"${total_value:,.0f}")
        with col4:
            st.metric("Active Discounts", len(discounts_df))
        
        csv_inventory = t_shirts_df.to_csv(index=False)
        st.download_button(
            label="Export Inventory to CSV",
            data=csv_inventory,
            file_name="inventory.csv",
            mime="text/csv"
        )
        
        st.divider()
        
        chart_col1, chart_col2 = st.columns(2)
        
        with chart_col1:
            st.subheader("Stock by Brand")
            brand_stock = t_shirts_df.groupby('brand')['stock_quantity'].sum().reset_index()
            st.bar_chart(brand_stock.set_index('brand'))
        
        with chart_col2:
            st.subheader("Stock by Color")
            color_stock = t_shirts_df.groupby('color')['stock_quantity'].sum().reset_index()
            st.bar_chart(color_stock.set_index('color'))
        
        chart_col3, chart_col4 = st.columns(2)
        
        with chart_col3:
            st.subheader("Stock by Size")
            size_order = ['XS', 'S', 'M', 'L', 'XL']
            size_stock = t_shirts_df.groupby('size')['stock_quantity'].sum().reset_index()
            size_stock['size'] = pd.Categorical(size_stock['size'], categories=size_order, ordered=True)
            size_stock = size_stock.sort_values('size')
            st.bar_chart(size_stock.set_index('size'))
        
        with chart_col4:
            st.subheader("Inventory Value by Brand")
            t_shirts_df['total_value'] = t_shirts_df['price'] * t_shirts_df['stock_quantity']
            brand_value = t_shirts_df.groupby('brand')['total_value'].sum().reset_index()
            st.bar_chart(brand_value.set_index('brand'))
        
        st.divider()
        st.subheader("Product Catalog")
        
        filter_col1, filter_col2, filter_col3 = st.columns(3)
        with filter_col1:
            brand_filter = st.multiselect("Filter by Brand", options=sorted(t_shirts_df['brand'].unique()), key="brand_filter")
        with filter_col2:
            color_filter = st.multiselect("Filter by Color", options=sorted(t_shirts_df['color'].unique()), key="color_filter")
        with filter_col3:
            size_filter = st.multiselect("Filter by Size", options=['XS', 'S', 'M', 'L', 'XL'], key="size_filter")
        
        filtered_df = t_shirts_df.copy()
        if brand_filter:
            filtered_df = filtered_df[filtered_df['brand'].isin(brand_filter)]
        if color_filter:
            filtered_df = filtered_df[filtered_df['color'].isin(color_filter)]
        if size_filter:
            filtered_df = filtered_df[filtered_df['size'].isin(size_filter)]
        
        merged_df = filtered_df.merge(discounts_df[['t_shirt_id', 'pct_discount']], on='t_shirt_id', how='left')
        merged_df['pct_discount'] = merged_df['pct_discount'].fillna(0).infer_objects(copy=False).astype(int)
        merged_df['discounted_price'] = merged_df['price'] * (1 - merged_df['pct_discount']/100)
        
        st.caption(f"Showing {len(merged_df)} products")
        
        num_cols = 4
        rows = [merged_df.iloc[i:i+num_cols] for i in range(0, len(merged_df), num_cols)]
        
        for row_data in rows:
            cols = st.columns(num_cols)
            for idx, (_, product) in enumerate(row_data.iterrows()):
                with cols[idx]:
                    image_url = get_product_image_url(product['brand'], product['color'])
                    st.image(image_url, use_container_width=True)
                    
                    st.markdown(f"**{product['brand']}**")
                    st.markdown(f"{product['color']} - Size {product['size']}")
                    
                    if product['pct_discount'] > 0:
                        st.markdown(f"~~${product['price']:.2f}~~ **${product['discounted_price']:.2f}** ({product['pct_discount']}% off)")
                    else:
                        st.markdown(f"**${product['price']:.2f}**")
                    
                    stock = product['stock_quantity']
                    if stock == 0:
                        st.error("Out of Stock")
                    elif stock < 20:
                        st.warning(f"Low Stock: {stock} left")
                    else:
                        st.success(f"In Stock: {stock}")
                    
                    with st.expander("View Details"):
                        st.markdown(f"""
                        **Product ID:** {product['t_shirt_id']}
                        
                        **Brand:** {product['brand']}
                        
                        **Color:** {product['color']}
                        
                        **Size:** {product['size']}
                        
                        **Original Price:** ${product['price']:.2f}
                        
                        **Discount:** {product['pct_discount']}%
                        
                        **Final Price:** ${product['discounted_price']:.2f}
                        
                        **Stock Available:** {product['stock_quantity']} units
                        
                        **Inventory Value:** ${product['price'] * product['stock_quantity']:.2f}
                        """)
        
        st.divider()
        st.subheader("Inventory Table View")
        st.dataframe(
            merged_df[['t_shirt_id', 'brand', 'color', 'size', 'price', 'pct_discount', 'discounted_price', 'stock_quantity']],
            hide_index=True,
            column_config={
                "t_shirt_id": "ID",
                "brand": "Brand",
                "color": "Color", 
                "size": "Size",
                "price": st.column_config.NumberColumn("Price", format="$%.2f"),
                "pct_discount": st.column_config.NumberColumn("Discount %", format="%d%%"),
                "discounted_price": st.column_config.NumberColumn("Sale Price", format="$%.2f"),
                "stock_quantity": "Stock"
            }
        )
        
    except Exception as e:
        st.error(f"Unable to load inventory data: {str(e)}")

with tab3:
    st.subheader("Admin Panel")
    
    admin_password_configured = bool(os.environ.get("ADMIN_PASSWORD", ""))
    
    if not admin_password_configured:
        st.warning("Admin access is not configured. Please set up an ADMIN_PASSWORD secret to enable admin features.")
        st.stop()
    
    if not st.session_state.admin_authenticated:
        st.info("Please enter the admin password to access inventory management features.")
        
        with st.form("admin_login_form"):
            password_input = st.text_input("Admin Password:", type="password")
            submit_button = st.form_submit_button("Login")
            
            if submit_button:
                if check_admin_password(password_input):
                    st.session_state.admin_authenticated = True
                    st.success("Login successful!")
                    st.rerun()
                else:
                    st.error("Incorrect password. Please try again.")
        st.stop()
    
    col_header1, col_header2 = st.columns([4, 1])
    with col_header1:
        st.info("Manage inventory using natural language commands or manual controls")
    with col_header2:
        if st.button("Logout", key="admin_logout"):
            admin_logout()
            st.rerun()
    
    try:
        t_shirts_df, discounts_df = get_inventory_data()
        
        st.subheader("Natural Language Admin")
        admin_command = st.text_input(
            "Enter command:",
            placeholder="e.g., 'Set Nike white XL stock to 100' or 'Add 15% discount to Levi black M'",
            key="admin_command"
        )
        
        if admin_command:
            inventory_context = t_shirts_df[['t_shirt_id', 'brand', 'color', 'size', 'stock_quantity']].to_string()
            
            with st.spinner("Processing command..."):
                result = parse_admin_command(admin_command, inventory_context)
            
            if result.get("action") == "unknown":
                st.warning(result.get("message", "Could not understand command"))
            else:
                st.info(f"Parsed action: {result.get('message')}")
                
                def find_shirt_id(result, df):
                    if result.get("t_shirt_id"):
                        return int(result["t_shirt_id"])
                    mask = df['brand'].str.lower() == result['brand'].lower()
                    mask &= df['color'].str.lower() == result['color'].lower()
                    mask &= df['size'].str.upper() == result['size'].upper()
                    matching = df[mask]
                    if len(matching) == 0:
                        return None
                    return int(matching.iloc[0]['t_shirt_id'])
                
                shirt_id = find_shirt_id(result, t_shirts_df)
                if shirt_id:
                    current_stock = int(t_shirts_df[t_shirts_df['t_shirt_id'] == shirt_id]['stock_quantity'].values[0])
                    current_discount_vals = discounts_df[discounts_df['t_shirt_id'] == shirt_id]['pct_discount'].values
                    current_discount = int(current_discount_vals[0]) if len(current_discount_vals) > 0 else 0
                    operation = result.get("operation", "set")
                    value = int(result["value"])
                    
                    if result["action"] == "update_stock":
                        if operation == "set":
                            new_stock = value
                        elif operation == "increase":
                            new_stock = current_stock + value
                        elif operation == "decrease":
                            new_stock = max(0, current_stock - value)
                        else:
                            new_stock = value
                        
                        st.write(f"**Preview:** Current stock: {current_stock} -> New stock: {new_stock}")
                    
                    elif result["action"] == "update_discount":
                        if operation == "set":
                            new_discount = value
                        elif operation == "increase":
                            new_discount = min(100, current_discount + value)
                        elif operation == "decrease":
                            new_discount = max(0, current_discount - value)
                        else:
                            new_discount = value
                        
                        st.write(f"**Preview:** Current discount: {current_discount}% -> New discount: {new_discount}%")
                
                if st.button("Confirm and Execute", key="confirm_admin"):
                    try:
                        shirt_id = find_shirt_id(result, t_shirts_df)
                        if not shirt_id:
                            st.error("No matching t-shirt found")
                            st.stop()
                        
                        if result["action"] == "update_stock":
                            current_stock = int(t_shirts_df[t_shirts_df['t_shirt_id'] == shirt_id]['stock_quantity'].values[0])
                            operation = result.get("operation", "set")
                            value = int(result["value"])
                            
                            if operation == "set":
                                new_stock = value
                            elif operation == "increase":
                                new_stock = current_stock + value
                            elif operation == "decrease":
                                new_stock = max(0, current_stock - value)
                            else:
                                new_stock = value
                            
                            update_stock(shirt_id, new_stock)
                            st.success(f"Stock updated: {current_stock} -> {new_stock}")
                            st.rerun()
                            
                        elif result["action"] == "update_discount":
                            current_discount_vals = discounts_df[discounts_df['t_shirt_id'] == shirt_id]['pct_discount'].values
                            current_discount = int(current_discount_vals[0]) if len(current_discount_vals) > 0 else 0
                            operation = result.get("operation", "set")
                            value = int(result["value"])
                            
                            if operation == "set":
                                new_discount = value
                            elif operation == "increase":
                                new_discount = min(100, current_discount + value)
                            elif operation == "decrease":
                                new_discount = max(0, current_discount - value)
                            else:
                                new_discount = value
                            
                            add_discount(shirt_id, new_discount)
                            st.success(f"Discount updated: {current_discount}% -> {new_discount}%")
                            st.rerun()
                    except Exception as e:
                        st.error(f"Failed to execute: {str(e)}")
        
        st.divider()
        st.subheader("Manual Controls")
        
        admin_col1, admin_col2 = st.columns(2)
        
        with admin_col1:
            st.subheader("Update Stock")
            
            t_shirt_options = {
                f"{row['brand']} - {row['color']} - {row['size']} (ID: {row['t_shirt_id']})": row['t_shirt_id']
                for _, row in t_shirts_df.iterrows()
            }
            
            selected_shirt = st.selectbox("Select T-Shirt:", list(t_shirt_options.keys()), key="stock_select")
            
            if selected_shirt:
                shirt_id = t_shirt_options[selected_shirt]
                current_stock = t_shirts_df[t_shirts_df['t_shirt_id'] == shirt_id]['stock_quantity'].values[0]
                st.write(f"Current stock: **{current_stock}**")
                
                new_stock = st.number_input("New Stock Quantity:", min_value=0, value=int(current_stock), key="new_stock")
                
                if st.button("Update Stock"):
                    update_stock(shirt_id, new_stock)
                    st.success(f"Stock updated to {new_stock}")
                    st.rerun()
        
        with admin_col2:
            st.subheader("Manage Discounts")
            
            selected_shirt_discount = st.selectbox("Select T-Shirt:", list(t_shirt_options.keys()), key="discount_select")
            
            if selected_shirt_discount:
                shirt_id = t_shirt_options[selected_shirt_discount]
                
                current_discount = discounts_df[discounts_df['t_shirt_id'] == shirt_id]['pct_discount'].values
                current_pct = int(current_discount[0]) if len(current_discount) > 0 else 0
                st.write(f"Current discount: **{current_pct}%**")
                
                new_discount = st.slider("New Discount Percentage:", min_value=0, max_value=50, value=current_pct, key="new_discount")
                
                if st.button("Update Discount"):
                    add_discount(shirt_id, new_discount)
                    st.success(f"Discount updated to {new_discount}%")
                    st.rerun()
        
        st.divider()
        st.subheader("Current Inventory with Discounts")
        
        merged_df = t_shirts_df.merge(discounts_df[['t_shirt_id', 'pct_discount']], on='t_shirt_id', how='left')
        merged_df['pct_discount'] = merged_df['pct_discount'].fillna(0).infer_objects(copy=False).astype(int)
        merged_df['discounted_price'] = merged_df['price'] * (1 - merged_df['pct_discount']/100)
        
        st.dataframe(
            merged_df[['t_shirt_id', 'brand', 'color', 'size', 'price', 'pct_discount', 'discounted_price', 'stock_quantity']],
            hide_index=True
        )
        
        csv_full = merged_df.to_csv(index=False)
        st.download_button(
            label="Export Full Inventory Report to CSV",
            data=csv_full,
            file_name="full_inventory_report.csv",
            mime="text/csv"
        )
        
        st.divider()
        st.subheader("Bulk Import Inventory")
        st.caption("Upload a CSV file to add or update inventory items in bulk")
        
        with st.expander("CSV Format Requirements", expanded=False):
            st.markdown("""
            **Required columns:** `brand`, `color`, `size`, `price`, `stock_quantity`
            
            **Valid sizes:** XS, S, M, L, XL
            
            **Example CSV content:**
            ```
            brand,color,size,price,stock_quantity
            Nike,White,M,29.99,100
            Adidas,Black,L,34.99,50
            ```
            """)
            
            sample_data = "brand,color,size,price,stock_quantity\nNike,White,M,29.99,100\nAdidas,Black,L,34.99,50"
            st.download_button(
                label="Download Sample CSV Template",
                data=sample_data,
                file_name="inventory_template.csv",
                mime="text/csv",
                key="sample_csv"
            )
        
        uploaded_file = st.file_uploader("Choose a CSV file", type=['csv'], key="csv_import")
        
        if uploaded_file is not None:
            try:
                csv_content = StringIO(uploaded_file.getvalue().decode("utf-8"))
                import_df = pd.read_csv(csv_content)
                
                is_valid, validation_message, cleaned_df = validate_import_csv(import_df)
                
                if is_valid:
                    st.success(validation_message)
                    
                    st.write("**Preview of data to import:**")
                    st.dataframe(cleaned_df, hide_index=True)
                    
                    update_existing = st.checkbox(
                        "Update existing items (matching brand, color, size)", 
                        value=False,
                        key="update_existing"
                    )
                    
                    if update_existing:
                        st.info("Existing items will have their price and stock quantity updated.")
                    else:
                        st.info("Only new items will be added. Existing items will be skipped.")
                    
                    if st.button("Confirm Import", key="confirm_import", type="primary"):
                        with st.spinner("Importing data..."):
                            added, updated, result_message = bulk_import_inventory(cleaned_df, update_existing)
                        
                        if added > 0 or updated > 0:
                            st.success(result_message)
                            st.rerun()
                        else:
                            st.warning("No changes made. All items already exist in the database.")
                else:
                    st.error(f"Validation failed: {validation_message}")
                    st.write("**Uploaded data preview:**")
                    st.dataframe(import_df.head(10), hide_index=True)
                    
            except Exception as e:
                st.error(f"Error reading CSV file: {str(e)}")
        
    except Exception as e:
        st.error(f"Unable to load admin data: {str(e)}")

st.sidebar.header("About")
st.sidebar.info("""
This app lets you query the AtliQ T-Shirts inventory database using natural language.

**Features:**
- Natural language to SQL conversion
- Query result caching for faster responses  
- Query history tracking
- Inventory visualizations
- Admin panel for stock management
- Bulk CSV import/export functionality

**Sample Questions:**
- How many Nike t-shirts do we have?
- What's the total value of inventory?
- Which brand has the most stock?
""")

if st.sidebar.button("Clear Cache"):
    st.session_state.query_cache = {}
    get_inventory_data.clear()
    st.success("Cache cleared!")
