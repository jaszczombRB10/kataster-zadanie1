#!/bin/bash
cd "$(dirname "$0")"
if [ -d ".venv" ]; then
    source .venv/bin/activate
fi
echo "Uruchamianie aplikacji Streamlit dla zadania z Katastru..."
streamlit run app.py
