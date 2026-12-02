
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
python manage.py import_public_data
python manage.py runserver
```
ou bien
```bash
python3 manage.py migrate
python3 manage.py createsuperuser
python3 manage.py import_public_data
python3 manage.py runserver
```
L'application est alors accessible sur http://localhost:8000
et l'interface d'administration sur http://localhost:8000/admin

## Chargement des données

Les commandes se lancent depuis la racine du projet, avec l'environnement
virtuel activé.

1. Créer les tables :

```bash
python manage.py migrate
```

2. Importer les collections publiques (pYTK, pYS), leurs annotations et un
template de campagne public. Cette commande est idempotente : on peut la
relancer sans créer de doublons.

```bash
python manage.py import_public_data
```

3. Générer les données de test de montée en charge : 1000 collections et
300 templates publics. Les plasmides et le fichier du template sont
réutilisés (aucune séquence n'est copiée). À lancer après l'import.

```bash
python manage.py generate_bulk_data
# options : --collections 1000 --templates 300 --reset
```

`--reset` supprime les données de test précédentes avant de régénérer.

## Jeu de données

Le dossier `data/` contient les données deja fournies :

- `pYTK/`, `pYS/`, `pMYTK/`, `pMISC/` : séquences de plasmides au format GenBank
- `Simple_assembly/`, `Typed_assembly/` : exemples de campagnes 

## Structure du projet

- `accounts/` : utilisatrices et authentification
- `plasmids/` : plasmides, collections et tables de correspondance
- `campaigns/` : templates de campagne et simulations
- `plasmidforge/` : configuration du projet

## OPTIONS/ISSUES
- Création de templates de campagnes 
Créer un template de campagne dans l’application via formulaires, pouvoir le modifier et le télécharger. En cours, création du formulaire et des views.
Téléverser un xlsx modifié et mettre à jour la modélisation en base à partir de lui. (Pas de décision, a voir avec limite de temps)

### Avantage à être une utilisatrice connectée, et possibilité de ne pas l'être

Pouvoir se servir de l’application sans être connectée. 
Pour l'instant, les invitées peuvent réaliser des simulations et consulter les informations publiques. Ils ne peuvent pas déposer de fichiers.

### Gestion des utilisatrices

Interface administratrice : liste des utilisatrices, promotion au rang d’administratrice, date et heure de dernière connexion. 

Rôle de lectrice : consulter la base via un formulaire de requêtes. Non commencé mais prévu par l'ajout d'un nouveau model. 

### Avoir des collections de plasmids

Téléverser une archive pour constituer une collection privée réutilisable. Fait

Choisir une ou plusieurs collections (siennes ou publiques) au lancement d’une simulation. Fait

Conserver les correspondances identifiant / nom / type. Fait

Duplication de plasmide. En cours, pas de warning car condition non ajoutée.

Problème de correspondace. En cours, pas de vérification si un gène correspond à plusieurs ID.

Le reste des options a été discuté mais avec la limite de temps, nous nous fixons d'abord ces options comme objectif avant d'en rajouter d'autres.





