# IA Factory

MVP auto-hébergé pour piloter une équipe de 10 agents IA et un superviseur via OpenRouter.

## Fonctionnalités
- Tableau de bord protégé par authentification HTTP Basic.
- START/STOP de l'orchestrateur (un cycle à la fois).
- Dix profils spécialisés + superviseur.
- Conversations individuelles et réunions d'équipe.
- Projets, tâches, journal d'activité et objectifs quotidiens.
- Clé OpenRouter chiffrée côté serveur avec Fernet.
- Persistance SQLite (volume Docker).
- Sauvegardes automatiques horodatées, rétention configurable.
- Mode prudent : les agents proposent et préparent; aucune dépense, transaction, création de compte, publication ou prospection externe automatique.

## Installation sur Lubuntu
1. Installer Docker Engine et Docker Compose.
2. Cloner le dépôt puis entrer dans le dossier :
   ```bash
   git clone https://github.com/LIPMO/ia-factory.git
   cd ia-factory
   ```
3. Créer la configuration :
   ```bash
   cp .env.example .env
   python3 -c "import secrets; print(secrets.token_urlsafe(48))"
   ```
   Renseigner `ADMIN_PASSWORD`, `APP_ENCRYPTION_KEY` (clé Fernet) et `SESSION_SECRET`. Générer la clé Fernet avec :
   ```bash
   docker run --rm python:3.12-slim sh -c "pip install cryptography -q && python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'"
   ```
4. Démarrer :
   ```bash
   docker compose up -d --build
   docker compose logs -f app
   ```
5. Ouvrir `http://127.0.0.1:8080`, utilisateur `admin`, mot de passe = `ADMIN_PASSWORD`.
6. Dans Paramètres, saisir la clé API OpenRouter et le modèle (ex. modèle Nemotron disponible sur ton compte). Les quotas et la disponibilité dépendent d'OpenRouter.

## Sécurité
- Ne commit jamais `.env`, mots de passe ou clés API.
- Conserve une copie sécurisée de `APP_ENCRYPTION_KEY`; sans elle, la clé API chiffrée ne sera plus lisible.
- Ne monte pas le socket Docker et ne donne pas aux agents l'accès à l'hôte.
- Le serveur écoute sur localhost par défaut. Configure ton tunnel Cloudflare vers `127.0.0.1:8080` et garde une authentification supplémentaire.
- Les agents ne peuvent pas exécuter des commandes arbitraires sur le PC. Les décisions financières et actions externes restent sous validation humaine.
- Le suivi des revenus est déclaratif et doit être vérifié par un humain. Aucun revenu n'est garanti.

## Limites du MVP
Ce premier socle fournit l'interface, les échanges LLM, l'orchestration séquentielle, la persistance et les sauvegardes. Ce n'est pas encore une société autonome ni une plateforme de déploiement commercial. Les réunions sont une synthèse séquentielle d'un modèle, pas onze modèles tournant en parallèle.

## Sauvegardes
Le service backup archive la base SQLite et les espaces de travail dans `./backups`. Prévois une copie sur un disque externe/NAS et teste régulièrement une restauration.
