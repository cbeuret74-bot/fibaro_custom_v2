# Fibaro Custom V2

Intégration Fibaro personnalisée pour Home Assistant, basée sur l'intégration
officielle (version core **2026.9.0**) avec les ajouts suivants :

## Personnalisations par rapport à l'officiel

- **Media player** : support des TV pilotées via uiCallbacks du HC3
  (SamsungTV, X96Mini), mapping `deviceRole=TvSet` → media_player
- **Climate** : support de `com.fibaro.hvacSystemHeat` avec les modes
  français du HC3 (Off / Eco / Hors-Gel / Confort)
- **Cover** : lamelles (tilt) uniquement pour `deviceRole=VenetianBlinds`
  (corrige le faux tilt du FGR224 qui expose toujours value2)
- **Sensor** : capteur d'eau `com.fibaro.waterMeter` (litres, total croissant)
- **Batterie** : entité `sensor.<...>_battery` dediee par appareil (classe
  `battery`, categorie diagnostic), y compris quand `batteryLevel` est porte
  par l'appareil maitre sans entite ; attribut `battery_level` repris du parent
- **Classement** : `model` / `model_id` / `serial_number` / `sw_version` renseignes
  sur chaque appareil HA (libelle par type : capteur de mouvement, volet, ...),
  `device_class` etendues pour les capteurs binaires et prise en compte du
  `deviceRole` HC3 ; puissance / energie en categorie diagnostic
- **Diagnostic** (2.3.0) : un capteur par appareil physique (pas par endpoint)
  pour la batterie, le sabotage (`tamper`), la connectivite (`dead`,
  `dead_reason` en attribut) et la disponibilite d'une mise a jour firmware
  (`firmwareUpdate`, versions en attributs) ; attribut `last_breached` (ISO 8601)
  sur les capteurs binaires ; libelles de modele complets pour les roles HC3
- **Derniere communication** (2.4.0) : capteur horodate `sensor.<...>_last_seen` par
  appareil sur pile, mis a jour a chaque message du HC (tous endpoints), initialise
  depuis `lastBreached` / `lastChanged`, conserve au redemarrage ; permet de detecter
  un module muet (pile vide sans alerte) ; attribut `wake_up_interval_s`
- **Typemap étendu** : ~30 types d'appareils supplémentaires reconnus
- **Zones suggérées** : les appareils héritent de la pièce définie dans le HC
- **pyfibaro 0.8.3 vendorisé** avec 2 patchs :
  - déduction du contrôleur caché (comptes sans droits admin)
  - `execute_callAction` / `uiCallbacks` pour le media player

## Installation

Via HACS (dépôt personnalisé) ou copie manuelle du dossier
`custom_components/fibaro_custom_v2` dans `config/custom_components/`.

**Requiert Home Assistant 2026.9.0 ou plus récent.**

## Version

2.4.0 — capteur de derniere communication (detection des modules muets)
2.3.1 — regroupement par parentId meme si le maitre est invisible (compte non admin)
2.3.0 — deduplication batterie, sabotage / connectivite / firmware, last_breached
2.2.0 — capteurs de batterie, classement des appareils par type
2.1.0 — resynchronisé avec le code officiel HA core 2026.9.0
