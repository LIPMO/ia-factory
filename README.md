# IA Factory

IA Factory est un socle auto-hébergé pour superviser une équipe de 11 agents IA (CEO + 10 spécialistes), avec cycle stratégique, journal persistant, réunions et audit QA.

## Démarrage sur Lubuntu

```bash
git clone https://github.com/LIPMO/ia-factory.git
cd ia-factory
cp .env.example .env
```

Génère une clé Fernet et un mot de passe solide :

```bash
docker run --rm python:3.12-slim sh -c "pip install cryptography -q && python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'"
openssl rand -base64 36
```

Renseigne `ADMIN_PASSWORD`, `APP_ENCRYPTION_KEY` et `SESSION_SECRET` dans `.env`. Ne partage jamais ce fichier et ne le commit pas.

```bash
docker compose up -d --build
docker compose logs -f ia-factory
```

Ouvre http://127.0.0.1:8080 et connecte-toi avec l'utilisateur `admin` et le mot de passe défini dans `.env`. Ajoute ensuite ta clé OpenRouter dans Paramètres.

## Ce que contient cette première version

- Dashboard sombre avec START, PAUSE et STOP.
- 11 profils spécialisés persistants.
- Appels OpenRouter côté serveur, clé chiffrée avec Fernet.
- Cycle séquentiel avec plafond d'appels et de tokens configurables.
- Réunion, compte rendu CEO et audit QA stockés en SQLite.
- Journal d'activité et mémoires par agent.
- Docker Compose avec volume persistant, healthcheck et limites de ressources.

## Limites explicites

C'est une première version fonctionnelle du socle, pas encore l'ensemble des modules du cahier des charges. Les agents sont appelés séquentiellement dans un cycle borné; les recherches web sourcées, projets/tâches complets, authentification par sessions, sauvegardes testées, exports et vraie diffusion WebSocket authentifiée restent à développer. Le bouton START nécessite une clé OpenRouter. Les ventes et revenus ne sont jamais simulés ou garantis.

Aucune dépense, publication, création de compte, prospection ou autre action externe n'est exécutée automatiquement. Les agents ne reçoivent aucun accès au shell de l'hôte ni au socket Docker.

## Sécurité

- Écoute sur `127.0.0.1` par défaut. Ne l'expose pas directement sur Internet.
- Utilise un mot de passe long et unique.
- Garde `APP_ENCRYPTION_KEY` dans un coffre sécurisé : sans cette clé, les secrets chiffrés sont irrécupérables.
- Les appels OpenRouter peuvent être payants selon le modèle et le compte. Configure les limites et surveille l'usage.
- Le cycle est limité par `MAX_CYCLE_CALLS` et `MAX_OUTPUT_TOKENS`.

## Dépannage

```bash
docker compose ps
docker compose logs --tail=150 ia-factory
docker compose restart ia-factory
```
