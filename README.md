# Husets Servicebog

![Husets Servicebog](assets/hus-servicebog-banner.svg)

**Husets Servicebog** er en driftstids-, cyklus- og kalenderbaseret vedligeholdelses-integration til Home Assistant. Den holder automatisk styr på filtre, serviceintervaller og eftersyn i hele hjemmet — fx ventilationsanlæg (HRV), varmepumpefiltre, robotstøvsuger-børster/poser, pool-sandfilter, røgalarm-test, kalkfilter samt bil-service og dækskift.

## Funktioner

- **3 fleksible måletyper pr. opgave:**
  1. **Kalenderdage (`days`):** Fast interval i dage (fx hver 90. eller 180. dag).
  2. **Driftstimer (`runtime_hours`):** Tæller faktiske driftstimer for en valgt `binary_sensor`, `switch`, `climate`, `fan` eller `vacuum` (alle aktive tilstande — ikke `off`, `idle`, `docked`, `standby`, `paused`, `unavailable` eller `unknown`). For `climate` respekteres også `hvac_action`.
  3. **Cyklusser (`cycles`):** Tæller antal gange en valgt entitet starter/gennemfører en ny driftscyklus (fx antal støvsugninger eller vaskecyklusser).
- **Foruddefinerede start-skabeloner** i opsætningen (ventilationsfilter, varmepumpefilter, robotstøvsuger, røgalarm-test).
- **Menubaseret Options Flow** til at tilføje, redigere og slette opgaver direkte i Home Assistants brugerflade uden YAML.
- **Persistent historik** gemt i Home Assistant `Store`: sidst udført dato, antal udførelser, akkumuleret driftstid/cyklusser samt noter for seneste udførelser.
- **Snooze-understøttelse** til midlertidig udskydelse af en opgave i et valgt antal dage.

## Installation via HACS

1. Åbn **HACS → Integrationer → ⋮ → Tilpassede repositories**.
2. Tilføj `https://github.com/MRDonnii/hus_servicebog` som **Integration**.
3. Søg efter **Husets Servicebog**, installér og genstart Home Assistant.
4. Gå til **Indstillinger → Enheder og tjenester → Tilføj integration → Husets Servicebog**.

## Entiteter

### Globale entiteter

| Entitet | Type | Beskrivelse |
| --- | --- | --- |
| `sensor.hus_servicebog_forfaldne` | Sensor | Antal forfaldne opgaver (`due` + `overdue`). Attributten `tasks` indeholder alle opgaver sorteret efter rest-% (mest presserende først). |
| `sensor.hus_servicebog_naeste_opgave` | Sensor | Navnet på den opgave med lavest rest-% samt detaljer i attributterne. |
| `binary_sensor.hus_servicebog_service_paakraevet` | Binær sensor | `on` når mindst én opgave er forfalden (`problem`). |

### Entiteter pr. opgave

For hver opgave (fx `ventilationsfilter`) oprettes:

| Entitet | Type | Beskrivelse |
| --- | --- | --- |
| `sensor.hus_servicebog_<task_id>` | Sensor | Rest-procent (`%`) samt attributterne `status` (`ok`/`soon`/`due`/`overdue`), `remaining`, `used`, `target`, `unit`, `last_completed`, `completed_count`, `snoozed_until`, `last_note` og `history`. |
| `binary_sensor.hus_servicebog_<task_id>_forfalden` | Binær sensor | `on` når opgaven er forfalden (`due` eller `overdue`). |
| `button.hus_servicebog_<task_id>_marker_udfoert` | Knap | Nulstiller tælleren og logger udførelsen i historikken. |

## Services

### `hus_servicebog.complete_task`

Markerer en opgave som udført, nulstiller tælleren og gemmer udførelsen i historikken.

```yaml
action: hus_servicebog.complete_task
data:
  task_id: ventilationsfilter
  note: Skiftet til nyt filtersæt
```

### `hus_servicebog.snooze_task`

Udskyder en opgave i et valgt antal dage (1–365).

```yaml
action: hus_servicebog.snooze_task
data:
  task_id: roegalarm_test
  days: 7
```

## Eksempel på automatisering

Send en notifikation når en vedligeholdelsesopgave bliver forfalden:

```yaml
alias: "Servicebog: Påmindelse om vedligeholdelse"
trigger:
  - trigger: state
    entity_id: binary_sensor.hus_servicebog_service_paakraevet
    to: "on"
action:
  - action: notify.notify
    data:
      title: "Husets Servicebog"
      message: >
        Næste opgave: {{ states('sensor.hus_servicebog_naeste_opgave') }}
        ({{ states('sensor.hus_servicebog_forfaldne') }} forfalden/forfaldne).
```

## Licens

MIT — se [LICENSE](LICENSE).
