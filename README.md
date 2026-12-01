
# Projet-Web
Membres de Groupe :
Abderrahim Toumi
Clément Marzook-Aprohim
Arthur Borges
Stephane Ding 
Ziyan Li

Depot :
https://github.com/toumiab02-wq/Projet-Web

## Installation

```bash
sudo apt install -y build-essential pkg-config libcairo2-dev python3-dev
```

Puis :

```bash
git clone https://github.com/toumiab02-wq/Projet-Web.git
cd Projet-Web
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Lancement

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```
L'application est alors accessible sur http://localhost:8000
et l'interface d'administration sur http://localhost:8000/admin

## Chargement des données
```bash
python manage.py import_public_data
```

Crée les deux collections publiques `pYTK` (96 plasmides) et `pYS` (25 plasmides)
à partir des fichiers GenBank du dossier `data/`.

## Jeu de données

Le dossier `data/` contient les données deja fournies :

- `pYTK/`, `pYS/`, `pMYTK/`, `pMISC/` : séquences de plasmides au format GenBank
- `Simple_assembly/`, `Typed_assembly/` : exemples de campagnes 

## Structure du projet

- `accounts/` : utilisatrices et authentification
- `plasmids/` : plasmides, collections et tables de correspondance
- `campaigns/` : templates de campagne et simulations
- `plasmidforge/` : configuration du projet

