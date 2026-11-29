# Librairie `botslab360` — source, versions et protocole

## Source

| | |
|---|---|
| PyPI | https://pypi.org/project/botslab360/ |
| Code source (MIT) | https://github.com/placix/python-botslab360 |
| Intégration HA « officielle » du même auteur | https://github.com/placix/home-assistant-botslab360 (v0.6.9-beta.5, `botslab360==0.7.6b3`) |

Versions publiées : 0.5.0, 0.6.0, 0.7.0 → 0.7.5 (stable), 0.7.6b* (préversions).

## Version utilisée par cette intégration : **0.7.0**

Le code d'ici appelle des internes de la librairie (`client._push_port`,
`client._post_robot_request`, `botslab360.rooms._map_from_protocol`,
`botslab360.rooms.COMPOSITE_INFO_TYPE / LOAD_DATA`). Vérifié contre chaque version :

| Version | Compatible | Raison |
|---|---|---|
| 0.6.0 | ? | non testée en détail |
| **0.7.0** | **oui** | `_map_from_protocol(protocol, *, http_client)` et `COMPOSITE_INFO_TYPE` dans `rooms.py` |
| 0.7.1 → 0.7.5 | **non** | `_map_from_protocol` exige `request_timeout` ; déplacé vers `map_info.py` |

D'où `"requirements": ["botslab360==0.7.0"]` dans `manifest.json`. Pour passer à une
version plus récente, il faut adapter `mapdata.py` et `coordinator.py` (import depuis
`botslab360.map_info` et paramètre `request_timeout`).

## Protocole connu (infoType)

Les commandes passent par `POST` « robot request » (`infoType` + `data` JSON),
les réponses arrivent par le canal push.

| infoType | Sens | Contenu |
|---|---|---|
| `20001` | robot → | État (mode, batterie, position `pos` en mm, `phi`, etc.) |
| `20002` | robot → | MapInfo (carte active) |
| `21005` | → robot | Démarrer `{"mode":"smartClean","globalCleanTimes":1}` |
| `21011` | → robot | Demande du trajet `{"startPos":0,"userId":0,"mask":0,"pathId":…}` |
| `21012` | → robot | Retour à la base `{"cmd":"start"}` |
| `21014` | → robot | (inclus dans la demande de carte, rôle non documenté) |
| `21017` | → robot | Pause / reprise `{"cmd":"pause"}` / `{"cmd":"continue"}` |
| `21019` | robot → | Infos réseau |
| `21020` | → robot | Localiser `{"ctrlCode":3010}` |
| `21024` | → robot | Serpillière seule `{"cmd":"setMopSwitch","value":1|2}` |
| `30000` | ↔ | Composite : `{"cmds":[…], "mainCmds":[]}` (sert à demander la carte) |

Nettoyage de pièces : requête HTTP `/clean/record/setAreaAndCleaning` avec le
`smartArea` complet de la carte active.

## Champs du MapInfo reçus (360 S6 / X80-L, nov. 2026)

`mapId`, `pathId`, `cleanId`, `cleanId2`, `width`, `height`, `resolution`,
`isFirstDivision`, `x_min`, `y_min`, `lz4_len`, `globalCleanTimes`, `area` (vide `[]`),
`map` (grille LZ4 + base64), `base64_len`, `chargeHandlePos`, `chargeHandlePhi`,
`smartArea` (pièces : `id`, `name` base64, `vertexs`, `forbidType`, `roomType`,
`windMode`, `waterPump`, `cleanTimes`…), `chargeHandleState`.

Visible dans HA via l'attribut `cles_carte` de l'aspirateur.

## Non pris en charge (ni ici, ni dans la librairie, ni dans l'intégration amont)

- **Liste des cartes sauvegardées / changement de carte** — aucune requête connue.
- **Zones interdites et murs virtuels** — absents du MapInfo (`area` est vide alors
  qu'un mur virtuel existe dans l'app) : l'app les obtient par une autre requête.

Pour les ajouter, il faut capturer le trafic de l'app 360 (HTTP Toolkit / mitmproxy,
ou Frida comme dans `diagnostics/android` de la librairie) en ouvrant
« Liste des cartes » et « Zone interdite », puis noter les `infoType` et `data` envoyés.
