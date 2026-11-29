# Robo balayeuse — intégration Home Assistant pour aspirateurs 360 / Botslab

Intégration personnalisée (`custom_components/botslab360`) basée sur la bibliothèque
`botslab360`. Testée avec un 360 S6 (modèle X80-L).

## Fonctions

- Aspirateur : démarrer, pause, retour à la base, localiser
- Nettoyage par pièce (un bouton par pièce, `vacuum.send_command` → `clean_rooms`)
- Carte en direct (entité image + caméra compatible xiaomi-vacuum-map-card), 4 styles
- Position, pièce actuelle, trajet, batterie, surfaces, durées
- Noms de pièces personnalisables (entités texte)
- **v0.3** : nettoyage de plusieurs pièces (interrupteurs « Sélection … », boutons
  « Nettoyer la sélection » / « Effacer la sélection », capteur « Pièces sélectionnées »),
  réglages par pièce (aspiration, passages, niveau d'eau ; « Par défaut » = réglage global),
  capteur « Serpillière installée », infos réseau (signal, SSID, IP, versions)
- **v0.2** : zones interdites et murs virtuels dessinés en rouge sur la carte,
  attributs `zones_interdites`, `carte_id` et `cles_carte` sur l'aspirateur

## Installation

Copier `custom_components/botslab360` dans `/config/custom_components/`, ou ajouter
ce dépôt comme dépôt personnalisé dans HACS (type : Intégration), puis redémarrer.

Configuration : coller le contenu du fichier de jetons (`q`, `t`, `backend`).

## Commandes `vacuum.send_command`

| Commande | Paramètres |
|---|---|
| `clean_rooms` | `{"rooms": [0, 2]}` |
| `clean_selection` | — (pièces cochées) |
| `refresh_map` | — |

## Zones interdites (v0.2)

Le protocole 360 n'est pas documenté. Toute structure du message de carte qui ressemble
à `smartArea` (objets avec `vertexs`) est lue comme zone : 2 sommets = mur virtuel,
3+ = zone. L'attribut `cles_carte` liste les clés reçues pour affiner la détection.

## Librairie et protocole

Dépendance : `botslab360==0.7.0` ([source](https://github.com/placix/python-botslab360)).
Voir [docs/botslab360-librairie.md](docs/botslab360-librairie.md) pour la compatibilité
des versions, les `infoType` connus, les champs de la carte et ce qui manque encore
(cartes sauvegardées, zones interdites).
