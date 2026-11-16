#!/usr/bin/env bash
set -e

conda deactivate 2>/dev/null || true

printf 'django~=5.2.18\ninsillyclo\n' > requirements.txt

printf '%s\n' '.venv/' '__pycache__/' '*.py[cod]' 'db.sqlite3' 'media/' '.env' '.idea/' '.vscode/' > .gitignore

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp -r "/mnt/c/Users/Asus/Documents/Cours M2/ProjetWeb/projet-web-bibs-ia-26-27-/data_web" ./data
rm -f data/requirements.txt data/Simple_assembly/plamids.zip data/Typed_assembly/plamids.zip
rm -rf data/all

echo "=== Terminé. Contenu de data/ : ==="
ls data