import streamlit as st
import os

# Determine the root directory dynamically
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Qualquer página criada deve ser incluida aqui.

def Navbar():
    with st.sidebar:
        st.page_link(os.path.join(ROOT_DIR, "app.py"), label="Bancos", icon='🏦')
        st.page_link(os.path.join(ROOT_DIR, "pages", "installments.py"), label="Parcelas", icon='💳')
        st.page_link(os.path.join(ROOT_DIR, "pages", "ecommerce.py"), label="Ecommerce", icon='🛒')
        st.markdown("---")
        st.markdown("### 💼 Backoffice")
        st.page_link(os.path.join(ROOT_DIR, "pages", "regras.py"), label="Regras do Usuário", icon='📋')
        st.page_link(os.path.join(ROOT_DIR, "pages", "etl.py"), label="ETL", icon='⚙️')
        st.page_link(os.path.join(ROOT_DIR, "pages", "price_tracker.py"), label="Monitor de Preços", icon='🏷️')
        st.page_link(os.path.join(ROOT_DIR, "pages", "data_analysis.py"), label="Histórico Financeiro", icon='📊')
        # Main Script
    return
