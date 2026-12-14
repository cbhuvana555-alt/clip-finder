@echo off
cd /d C:\Users\Lenovo\clipfinder
call venv\Scripts\activate
streamlit run app.py --server.headless true
