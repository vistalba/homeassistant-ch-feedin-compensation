# FSD – Home-Assistant-Integration «Swiss Feed-in Compensation» (`ch_feedin_compensation`)

| Feld | Wert |
|---|---|
| Dokument | Functional Specification Document (FSD) |
| Version | 0.7 (freigegeben, an Umsetzung angeglichen) |
| Datum | 2026-12-07 |
| Status | Wartet auf Freigabe – keine Umsetzung vor Sign-off (Kapitel 7) |
| Name / Domain | Swiss Feed-in Compensation / `ch_feedin_compensation` (entschieden, Anhang C) |

---

## 1. Einleitung (Introduction)

### 1.1 Zweck (Purpose)

Dieses Dokument spezifiziert das funktionale und nicht-funktionale Verhalten einer Home-Assistant-Integration (HA), die für private Produzenten in der Schweiz die gesetzliche Vergütung für ins Netz eingespeiste Elektrizität berechnet, dem Energy Dashboard als Vergütungsstatistik in CHF bereitstellt und vergangene Zeiträume nach Publikation des Referenz-Marktpreises (RMP) automatisch rückwirkend korrigiert.

Zielgruppe: Entwickler, Reviewer und Tester der Integration und der zugehörigen Client-Library.

### 1.2 Umfang (Scope)

Im Umfang:
- Konfiguration per UI (Config Flow, Options Flow, Reconfigure Flow).
- Zeitlich versionierte Rechtsregeln 2026, 2027 (Spot plus Differenzbetrag) und Übergangsregel nach Art. 80c EnV.
- Automatischer Bezug der RMP-Werte (BFE), Day-Ahead-Spotpreise CH (ENTSO-E, Fallback Energy-Charts) und EUR/CHF-Tageskurse (SNB).
- Vergütungsstatistik für das Energy Dashboard inkl. automatischem und manuellem Backfill.
- Repair Issues, Diagnostics, Übersetzungen (de, fr, it, en).
- Trennung in eine eigenständige Python-Client-Library (Datenquellen, Rechtsregeln, Rechenkern) und die HA-Integration (Vorbild hamsclientfork / homeassistant-meteoswiss).

Nicht im Umfang:
- Vergütung von Herkunftsnachweisen (HKN) als eigener Markt; nur als optionaler fixer Zuschlag (FR-3.2.7).
- Einspeisevergütungssystem (KEV/EVS) nach Art. 19 EnG, Betriebskostenbeiträge (Art. 33a EnG), Wärme-Kraft-Kopplung, erneuerbares Gas.
- Jährliche Pauschale nach Art. 12 Abs. 3 EnV (Fassung 2027) bzw. Abs. 2 (Fassung 2026) – abbildbar über Modus «eigener Tarif».
- Abrechnung oder Rechnungsstellung gegenüber dem Netzbetreiber; die Integration ist ein Schätz- und Visualisierungswerkzeug, keine verbindliche Abrechnung.
- API-Spezifikation der Client-Library und Datenbankschema (gehören in separate Dokumente, siehe 1.4).

### 1.3 Begriffe (Definitions)

| Begriff | Bedeutung |
|---|---|
| EnG | Energiegesetz, SR 730.0 |
| EnV | Energieverordnung, SR 730.01 |
| EnFV | Energieförderungsverordnung, SR 730.03 |
| RMP | Referenz-Marktpreis nach Art. 23 EnG / Art. 15 EnFV, vom BFE quartalsweise pro Technologie publiziert |
| Minimalvergütung (Min) | Gesetzliche Untergrenze für Anlagen < 150 kW (Art. 12 Abs. 1bis EnV 2026, Art. 12a EnV 2027) |
| Differenzbetrag | Ab 2027: max(0, Min − RMP_Quartal) pro kWh, zusätzlich zum Spotpreis (Art. 15 Abs. 1bis EnG, Fassung 2027) |
| Spotpreis | Day-Ahead-Preis Marktgebiet Schweiz in EUR/MWh, umgerechnet zum SNB-Tageskurs (Art. 12 Abs. 1 EnV 2027) |
| iMS | Intelligentes Messsystem nach Art. 8a bzw. 8adecies StromVV |
| Quartal | Kalenderquartal in Lokalzeit Europe/Zurich (z. B. 2026-Q2 = 1.4.2026 00:00 bis 1.7.2026 00:00) |
| Provisorisch | Preis/Vergütung für ein Quartal, dessen RMP noch nicht publiziert ist |
| Final | Preis/Vergütung mit publiziertem RMP |
| Backfill | Neuberechnung der Vergütungsstatistik für einen vergangenen Zeitraum |
| Langzeitstatistik | Stündliche Statistik im HA-Recorder (Spalten state und sum) |
| Externe Statistik | Statistik mit ID «domain:objekt», die eine Integration selbst schreibt (nicht vom Recorder kompiliert) |
| Regel-ID | Kennung einer zeitlich gültigen Rechtsregel (z. B. R2026, R2027-SPOT, R2027-TRANS) |
| HKN | Herkunftsnachweis |
| MoSCoW | Priorisierung Must / Should / Could / Won't |

### 1.4 Referenzen (References)

| Dokument | Version / Stand | Ort |
|---|---|---|
| EnG Art. 15, 23, 75e | Fassungen 1.1.2026 (Fedlex) und 1.1.2027 (swiss-law, Commit 377c536694) | fedlex.data.admin.ch, github.com/benjamin-arfa/swiss-law |
| EnV Art. 11–13, 12a, 80c | Fassungen 1.1.2026 (Fedlex) und 1.1.2027 (swiss-law ch/730/de/730.01.md) | wie oben |
| EnFV Art. 15 | Fassung seit 1.7.2023, Stand 1.1.2026 (swiss-law ch/de/730/730.03.md) | wie oben |
| HA Core Energy | Branch dev, Stand 2026-12 | homeassistant/components/energy/sensor.py, validate.py |
| HA Core Recorder | Branch dev, Stand 2026-12 | homeassistant/components/recorder/statistics.py |
| HA Quality Scale | Stand 2026-12 | contributors.home-assistant.io/core/quality-scale, script/hassfest/quality_scale.py |
| FSD-Skill | main | github.com/rahmat1929/skill-functional-specification-document |
| HA-Dev-Skill | main | github.com/tonylofgren/aurora-smart-home/ha-integration-dev |
| Vorbild Spotpreis | main | github.com/mampfes/ha_epex_spot |
| Vorbild Architektur | main | github.com/vistalba/hamsclientfork, github.com/vistalba/homeassistant-meteoswiss |
| Datensatz RMP | BFE-DS-0020, Stand 2026-Q3 | CKAN ckan.opendata.swiss package referenz-marktpreise-gemass-art-15-enfv; Ressource BFE-B-0071 www.bfe-ogd.ch/ogd60_rmp_quartalspreise.csv (Nutzungsbedingung «terms_by», Quelle EPEX SPOT) |
| API-Spezifikation Client-Library | folgt nach Freigabe | docs/API-Spec-ch_feedin_compensation.md |
| Persistenz-Design | folgt nach Freigabe | docs/Storage-Design-ch_feedin_compensation.md |

### 1.5 Konventionen (Conventions)

- **SHALL / MUSS**: zwingend. **SHOULD / SOLL**: erwartet, Abweichung begründen. **MAY / KANN**: optional. **WON'T**: in diesem Release ausgeschlossen.
- Priorität nach MoSCoW (Must / Should / Could / Won't).
- IDs: FR-x.y.z (funktional), NFR-x.y.z (nicht-funktional), UC-x.y.z (Use Case), BR-x.y.z[a] (Geschäftsregel), UI-x.y.z (Oberfläche), OQ-n (offene Frage), ABW-n (Abweichung zum Auftrag).
- Akzeptanzkriterien in der Form GIVEN / WHEN / THEN.
- Preise intern in CHF/kWh; Anzeige der Rechtswerte zusätzlich in Rp./kWh.
- Alle Diagramme in Mermaid.

---

## 2. Produktübersicht (Product Overview)

### 2.1 Produktkontext (Product Perspective)

Die Integration ist eine eigenständige Custom Integration (HACS), die Daten aus der Energie-Statistik von HA liest, externe Preisquellen abfragt und eine Vergütungsstatistik in CHF in den Recorder schreibt. Das Energy Dashboard verwendet diese Statistik über die Option «Entität/Statistik, die die Gesamtvergütung verfolgt» (intern `stat_compensation`).

```mermaid
graph TB
    User([PV-Betreiber])
    subgraph HA[Home Assistant]
        Integ[Integration ch_feedin_compensation]
        Rec[(Recorder: Langzeitstatistik)]
        ED[Energy Dashboard]
        Meter[Einspeise-Energie-Entität]
    end
    Lib[Client-Library: Quellen, Regeln, Rechenkern]
    BFE[BFE / opendata.swiss: RMP]
    ENTSOE[ENTSO-E Transparency: Day-Ahead CH]
    EC[Energy-Charts: Day-Ahead CH Fallback]
    SNB[SNB Datenportal: EUR/CHF]

    User -->|konfiguriert, ruft Backfill auf| Integ
    Meter -->|Zustände| Rec
    Rec -->|stündliche Einspeisung| Integ
    Integ -->|nutzt| Lib
    Lib -->|RMP quartalsweise| BFE
    Lib -->|Spotpreise, Token| ENTSOE
    Lib -->|Spotpreise ohne Token| EC
    Lib -->|Tageskurse| SNB
    Integ -->|Vergütungsstatistik CHF| Rec
    Rec -->|Vergütung| ED
```

### 2.2 Hauptfunktionen (Product Functions)

- Berechnung der Minimalvergütung aus Technologie, Leistung und Eigenverbrauch; manuell überschreibbar.
- Drei Abrechnungsmodi: gesetzlich (automatische Regelwahl: Quartals-RMP mit Minimum bzw. Spot mit Differenzbetrag), eigener Tarif fix, eigener Tarif per Preis-Entität.
- Zeitlich versionierte Rechtsregeln und zeitlich versionierte Anlagendaten.
- Automatische Erkennung neu publizierter oder korrigierter RMP-Quartale und automatische rückwirkende Korrektur.
- Manueller Backfill über eine Action mit Dry-Run und Ergebnisrückgabe.
- Preis-Sensor mit Status (provisorisch/final), Quartal und angewandter Regel; Vergütungs-Sensor; Info-Sensoren.

### 2.3 Benutzerklassen (User Classes)

| Benutzerklasse | Beschreibung | Zugriff | Technisches Niveau |
|---|---|---|---|
| Betreiber | Privatperson mit PV-Anlage, nutzt das Energy Dashboard | HA-Admin (Konfiguration, Actions) | Mittel |
| Power-User | Nutzt Actions in Automationen, Dry-Runs, Diagnose | HA-Admin | Hoch |
| Betrachter | Sieht Dashboard und Sensoren | HA-Benutzer ohne Admin | Niedrig |

### 2.4 Betriebsumgebung (Operating Environment)

- Home Assistant Core ab Version 2026.7 (Vorgabe Auftraggeber), Python gemäss HA.
- Recorder aktiv; Einspeise-Energie-Entität mit Langzeitstatistik (state_class total oder total_increasing, Einheit Wh/kWh/MWh).
- Zeitzone der HA-Instanz beliebig; alle Quartals- und Tagesgrenzen werden in Europe/Zurich bestimmt.
- Netzwerkzugriff auf BFE/opendata.swiss, SNB, optional ENTSO-E, Energy-Charts.
- Verteilung über HACS; Client-Library über PyPI.

### 2.5 Einschränkungen (Constraints)

- Regulatorisch: Die Integration bildet ausschliesslich den harmonisierten Preis nach Art. 15 Abs. 1 EnG ab. Hat der Betreiber mit dem Netzbetreiber einen anderen Preis vereinbart, ist der Modus «eigener Tarif» zu verwenden.
- HA-Recorder: Langzeitstatistiken sind stündlich; 5-Minuten-Statistiken werden standardmässig nur 10 Tage aufbewahrt. Backfills älter als diese Frist rechnen stündlich (siehe BR-3.2.4b).
- Das Energy Dashboard berechnet bei «Entität mit aktuellem Preis» die Vergütung fortlaufend; rückwirkende Korrektur ist nur über eine eigene Vergütungsstatistik möglich (Kapitel 2.8).
- Datenquellen ohne SLA; Energy-Charts mit Lizenz CC BY 4.0 (Quellenangabe in Attributen und Doku).

### 2.6 Annahmen und Abhängigkeiten (Assumptions)

Annahmen:
- A-1: Die Einspeise-Energie-Entität misst die Überschussproduktion (Eigenverbrauch) bzw. Nettoproduktion (Volleinspeisung) nach Art. 11 EnV.
- A-2: Verifiziert: Das BFE publiziert den RMP als CSV (auch XML) mit den Spalten Year, Period (Q1–Q4), Days sowie je Technologie Volume_…_MWh und Price_…_CHF_MWh für pv, wasserkraft, windenergie, biomasse. Einheit CHF/MWh, Daten ab 2023-Q3. Publikation bis zum 10. Arbeitstag nach Quartalsende, 12:00 Uhr. Der Server liefert ETag und Last-Modified.
- A-3: Verifiziert: Laut Datensatzbeschreibung des BFE verstehen sich die Preise exklusive MWST (der Verordnungstext äussert sich nicht dazu, ABW-6).
- A-4: Day-Ahead-Preise CH liegen in EUR/MWh vor, in 15- oder 60-Minuten-Auflösung.

Abhängigkeiten:
- D-1: Erreichbarkeit www.bfe-ogd.ch (CSV, verifiziert). Die CKAN-API dient nur zur Auflösung der Ressourcen-URL (Identifier BFE-B-0071) und ist optional; sie verweigerte automatisierte Abrufe aus der Entwicklungsumgebung (HTTP 403). Fallback: fest hinterlegte CSV-URL.
- D-2: SNB-RSS-Feed der Devisenkurse (11-Uhr-Kurse, letzte 7 Werktage; werden lokal persistiert). Für ältere Lücken EZB-Referenzkurs als gekennzeichneter Ersatz (Warnung «fx_substitute»).
- D-3: ENTSO-E-Token (optional, vom Benutzer).
- D-4: HA-Recorder-Funktionen für Import und Anpassung externer Statistiken.

### 2.7 Rechtliche Verifikation und Abweichungen zum Auftrag

Geprüft gegen den Wortlaut im swiss-law-Repository (EnV Fassung 1.1.2027, EnG Fassung 1.1.2027 aus der Git-Historie, EnFV Fassung 1.1.2026) sowie Fedlex (EnG und EnV Fassung 1.1.2026, da im Repository nicht vorhanden). Die EnG-Fassung 1.1.2028 ist im Repository nur als Platzhalter ohne Text vorhanden.

Bestätigt:
- Art. 15 Abs. 1 EnG: Abnahme- und Vergütungspflicht; ohne Einigung schweizweit harmonisierter Preis.
- Art. 15 Abs. 1bis EnG (2026): Vergütung nach dem «vierteljährlich gemittelten Marktpreis zum Zeitpunkt der Einspeisung»; Bundesrat legt Minimalvergütungen für Anlagen < 150 kW fest.
- Art. 12 Abs. 1 EnV (2026): der vierteljährlich gemittelte Marktpreis entspricht dem RMP nach Art. 15 Abs. 1 und 3 EnFV.
- Minimalvergütungen identisch in Art. 12 Abs. 1bis EnV (2026) und Art. 12a EnV (2027): PV < 30 kW 6 Rp./kWh; PV mit Eigenverbrauch ab 30 kW anteilsmässig (Leistungsanteil < 30 kW: 6 Rp., Anteil ab 30 kW: 0 Rp.), das ergibt 6 × 30 / P = 180 / P Rp./kWh; PV ohne Eigenverbrauch ab 30 kW 6,2 Rp./kWh; Geltung nur für Anlagen < 150 kW.
- Art. 15 Abs. 1bis EnG (2027): Marktpreis zum Zeitpunkt der Einspeisung; liegt der RMP nach Art. 23 EnG unter der Minimalvergütung, Anspruch auf den Differenzbetrag.
- Art. 12 Abs. 2 EnV (2027): massgebend für den Differenzbetrag ist der vierteljährlich gemittelte RMP nach Art. 15 Abs. 1 EnFV.
- Art. 15 EnFV: RMP = Durchschnitt der Day-Ahead-Preise CH, gewichtet nach der viertelstündlichen Einspeisung lastganggemessener Anlagen der jeweiligen Technologie; vierteljährlicher Durchschnitt (Abs. 3); BFE berechnet und veröffentlicht vierteljährlich (Abs. 4).

Abweichungen und Präzisierungen (ausdrücklich markiert):

| ID | Auftrag | Gesetzeswortlaut | Konsequenz für das FSD |
|---|---|---|---|
| ABW-1 | «Art. 12 EnV (2026)» | Die Minimalvergütung steht in Art. 12 **Abs. 1bis** EnV (Fassung 2026); Abs. 1 regelt den RMP-Bezug. | Zitate präzisiert. |
| ABW-2 | Spot «zur Einspeisezeit» | Art. 12 Abs. 1 EnV (2027): Spotpreis Day-Ahead CH **zum Tageswechselkurs der SNB**; an Wochenenden und Feiertagen gilt der Kurs des letzten Werktags. | Zusätzliche Datenquelle SNB (FR-3.3.4). |
| ABW-3 | «bis 31.12.2027 ohne iMS: Modell 2026» | Art. 80c EnV gilt nur für **bestehende** Anlagen, die **noch nicht** mit einem iMS nach Art. 8adecies StromVV ausgestattet sind, und verweist auf Art. 12 Abs. 1 und 1bis in der Fassung vom 1.1.2026, «längstens» bis 31.12.2027. | Neue Anlagen ab 1.1.2027 fallen nicht unter die Übergangsregel. Wird ein iMS während 2027 installiert, endet die Übergangsregel ab Installationsdatum (Auslegung, OQ-4). Konfiguration benötigt Inbetriebnahme- und iMS-Datum. |
| ABW-4 | Minimalvergütung «≥ 150 kW keine» | Korrekt; zusätzlich Wasserkraft < 150 kW: 12 Rp./kWh. Für Wind, Biomasse, Geothermie keine Minimalvergütung. | Technologieauswahl inkl. Wasserkraft. |
| ABW-5 | Negative Spotpreise | Art. 15 Abs. 1bis EnG (2027) erlaubt dem Bundesrat abweichende Regelungen für negative Preise; die EnV (Fassung 2027) enthält **keine** solche Regelung. | Default: Spotpreis wird unverändert übernommen, auch negativ; Option «negative Preise auf 0 begrenzen» (OQ-3). |
| ABW-6 | RMP «exkl. MwSt.» | Art. 15 EnFV erwähnt die MWST nicht; die BFE-Datensatzbeschreibung bestätigt «exklusive Mehrwertsteuer». | Optionaler MWST-Aufschlag für MWST-pflichtige Betreiber (FR-3.2.8). |
| ABW-7 | RMP «pro Technologie» | Bestätigt; der RMP ist nach Einspeiseprofil der Technologie gewichtet. 2026 verweist Art. 12 EnV auf Abs. 1 **und 3** EnFV (vierteljährlich). | Keine Änderung. |
| ABW-8 | – | Art. 12 Abs. 2 EnV (2026) bzw. Abs. 3 (2027): Netzbetreiber kann für Kleinanlagen ohne Bewilligungspflicht und ohne iMS eine jährliche Pauschale vorsehen. | Nicht abgebildet; Hinweis in Doku, Modus «eigener Tarif». |
| ABW-9 | – | Art. 15 Abs. 2 EnG: Abnahmepflicht nur bis 3 MW bzw. 5000 MWh/Jahr. | Validierung der Leistung im Config Flow (max. 3000 kWp). |
| ABW-10 | – | Art. 75e EnG erlaubt dem Bundesrat befristet weitere RMP-basierte Vergütungen. | Regeltabelle ist erweiterbar (FR-3.2.1). |
| ABW-11 | – | Nach 31.12.2027 ohne iMS regelt das Recht keine Fortsetzung des Modells 2026. | Integration wendet R2027-SPOT an und erzeugt ein Repair Issue (OQ-5). |

### 2.8 Verifikation der Energy-Mechanik im HA-Core-Code

Befund aus homeassistant/components/energy/sensor.py und validate.py (Stand dev, 2026-12):
- Ist für die Einspeisung eine Vergütungsstatistik (`stat_compensation`) konfiguriert, erzeugt HA **keinen** eigenen Kostensensor; der Ertrag wird direkt aus dieser Statistik gelesen.
- Ohne `stat_compensation` erzeugt HA einen Kostensensor, der bei jeder Zustandsänderung der Energie-Entität die Energiedifferenz mit dem **aktuellen** Preis multipliziert und aufaddiert. Ein späterer Import der Preishistorie ändert diesen Wert nicht. Die Aussage im Auftrag ist damit bestätigt.
- Die Validierung akzeptiert für `stat_compensation` sowohl Entitäts-Statistiken als auch externe Statistiken (Prüfung auf Entität nur, falls die ID eine Entitäts-ID ist).
- Der Recorder bietet einen Import stündlicher Statistiken für externe Quellen (ID «domain:objekt», Quelle = Domain) mit Upsert-Semantik (Zeilen gleicher Startstunde werden ersetzt).

Designentscheid (zur Freigabe, OQ-2): Die Dashboard-relevante Vergütung wird als **externe Statistik** `ch_feedin_compensation:compensation_<eintrag>` geschrieben. Begründung: Die Integration besitzt diese Statistik allein; der Recorder kompiliert sie nicht parallel aus Zuständen, daher sind rückwirkende Korrekturen konfliktfrei und reproduzierbar (gleiches Muster wie Kosten-Backfills in Core-Integrationen, z. B. Opower, Tibber). Zusätzlich existiert ein Vergütungs-Sensor (Entität) für Anzeige und Automationen, der nicht ins Dashboard eingebunden wird.

### 2.9 Architektur

```mermaid
graph LR
    subgraph Library[Client-Library PyPI]
        Src[Quellen: RMP, Spot ENTSO-E, Spot Energy-Charts, FX SNB]
        Rules[Regelwerk: zeitlich versionierte Rechtsregeln]
        Calc[Rechenkern: Vergütung pro Intervall]
    end
    subgraph Integration[HA-Integration custom_components]
        CF[Config, Options, Reconfigure Flow]
        Coord[Koordinatoren: Referenzpreise, Spot]
        Stat[Statistik-Schreiber und Backfill-Engine]
        Ent[Entitäten und Gerät]
        Act[Actions]
        Rep[Repairs und Diagnostics]
        Store[(Persistenter Speicher)]
    end
    Src --> Coord
    Rules --> Calc
    Calc --> Stat
    Coord --> Ent
    Coord --> Stat
    Act --> Stat
    Stat --> Store
    Coord --> Store
    Rep --> Store
```

Die Library ist ohne HA lauffähig und testbar (keine HA-Imports), asynchron, mit injizierbarer HTTP-Session.

---

## 3. Funktionale Anforderungen (Functional Requirements)

### 3.1 Feature-Aufschlüsselung

#### FR-3.1: Konfiguration

##### FR-3.1.1: Einrichtung per Config Flow

| Field | Value |
|---|---|
| **ID** | FR-3.1.1 |
| **Title** | Einrichtung per UI |
| **Description** | Das System SHALL die Einrichtung über einen mehrstufigen Config Flow ermöglichen: Anlage (Name, Technologie, Leistung kWp, Eigenverbrauch ja/nein, Inbetriebnahmedatum, iMS vorhanden seit Datum oder nein), Datenbasis (Einspeise-Energie-Entität), Abrechnungsmodus, Preisquellen (optional ENTSO-E-Token). |
| **Priority** | Must |
| **Source** | Auftrag §6 Konfiguration |
| **Dependencies** | FR-3.1.2, FR-3.1.3, FR-3.3.1 |

**Acceptance Criteria:**
- GIVEN eine leere HA-Instanz, WHEN der Benutzer die Integration hinzufügt und gültige Werte erfasst, THEN wird ein Config Entry mit einem Gerät (Typ Dienst) und den Entitäten aus FR-3.4 angelegt.
- GIVEN die Auswahl der Energie-Entität, WHEN die Entität keine Langzeitstatistik oder eine ungültige Einheit hat, THEN zeigt der Flow den Fehler «Entität liefert keine Energie-Statistik in Wh/kWh/MWh» und lässt nicht fortfahren.
- GIVEN ein ENTSO-E-Token, WHEN der Testabruf fehlschlägt (401/403), THEN zeigt der Flow «Token ungültig» und bietet an, ohne Token (Energy-Charts) fortzufahren.
- GIVEN die gleiche Energie-Entität ist bereits konfiguriert, WHEN ein zweiter Eintrag damit erstellt wird, THEN bricht der Flow mit «bereits konfiguriert» ab.

**Business Rules:**
- BR-3.1.1a: Leistung 0.1 bis 3000 kWp (Art. 15 Abs. 2 EnG).
- BR-3.1.1b: Technologie: Photovoltaik (Default), Wasserkraft, Windenergie, Biomasse. Geothermie entfällt, da das BFE dafür keinen RMP publiziert.
- BR-3.1.1c: Eindeutigkeit pro Einspeise-Energie-Entität.
- BR-3.1.1d: Inbetriebnahmedatum dient nur der Übergangsregel (ABW-3) und als frühestmöglicher Backfill-Beginn.

##### FR-3.1.2: Abrechnungsmodus

| Field | Value |
|---|---|
| **ID** | FR-3.1.2 |
| **Title** | Wahl des Abrechnungsmodus |
| **Description** | Das System SHALL die Modi «Gesetzlich» (automatische Regelwahl nach FR-3.2.1: Quartals-RMP mit Minimum oder Spot mit Differenzbetrag), «Eigener Tarif fix» (CHF/kWh) und «Eigener Tarif per Preis-Entität» anbieten. |
| **Priority** | Must |
| **Source** | Auftrag §6 |
| **Dependencies** | FR-3.2.1 |

**Acceptance Criteria:**
- GIVEN Modus «Gesetzlich», WHEN ein Zeitpunkt in 2026 berechnet wird, THEN gilt Regel R2026; WHEN ein Zeitpunkt ab 1.1.2027 mit iMS berechnet wird, THEN gilt R2027-SPOT.
- GIVEN Modus «Eigener Tarif fix» mit 0.10 CHF/kWh, WHEN 5 kWh eingespeist werden, THEN steigt die Vergütung um 0.50 CHF und das Attribut «Regel» lautet CUSTOM-FIXED.
- GIVEN Modus «Eigener Tarif per Preis-Entität», WHEN die Preis-Entität eine Einheit ungleich CHF/kWh, CHF/MWh oder CHF/Wh hat, THEN weist der Flow die Auswahl zurück.

**Business Rules:**
- BR-3.1.2a: Der Auftrag nennt «Quartals-RMP mit Minimum» und «Spot mit Differenzbetrag» als getrennte Modi. Da das Recht den Wechsel zeitlich und nach iMS bestimmt, werden beide unter «Gesetzlich» zusammengefasst; eine manuelle Erzwingung einer der beiden Regeln ist als Expertenoption möglich (Präzisierung, OQ-6).
- BR-3.1.2b: Im Modus Preis-Entität wird für Backfills die Langzeitstatistik der Preis-Entität (Stundenmittel) verwendet; fehlt sie, wird der Backfill für die betroffenen Stunden mit Hinweis übersprungen.

##### FR-3.1.3: Minimalvergütung automatisch, überschreibbar

| Field | Value |
|---|---|
| **ID** | FR-3.1.3 |
| **Title** | Minimalvergütung |
| **Description** | Das System SHALL die Minimalvergütung aus Technologie, Leistung und Eigenverbrauch nach der zum Zeitpunkt gültigen Regel berechnen und anzeigen; der Benutzer MAY einen manuellen Wert in Rp./kWh setzen, der ab einem Gültigkeitsdatum gilt. |
| **Priority** | Must |
| **Source** | Auftrag §4, §6; Art. 12 Abs. 1bis EnV 2026, Art. 12a EnV 2027 |
| **Dependencies** | FR-3.2.2 |

**Acceptance Criteria:**
- GIVEN PV 10 kWp, WHEN die Minimalvergütung berechnet wird, THEN beträgt sie 6.00 Rp./kWh.
- GIVEN PV 60 kWp mit Eigenverbrauch, WHEN berechnet, THEN beträgt sie 3.00 Rp./kWh (180/60).
- GIVEN PV 60 kWp ohne Eigenverbrauch, WHEN berechnet, THEN beträgt sie 6.20 Rp./kWh.
- GIVEN PV 150 kWp, WHEN berechnet, THEN gibt es keine Minimalvergütung (0) und der Preis-Sensor zeigt Regel-Detail «keine Minimalvergütung ≥ 150 kW».
- GIVEN ein manueller Override 7.0 Rp./kWh ab 1.7.2026, WHEN Q2/2026 berechnet wird, THEN gilt weiterhin der berechnete Wert; für Q3/2026 gilt 7.0.

**Business Rules:**
- BR-3.1.3a: PV < 30 kW: 6.00; PV ≥ 30 kW mit Eigenverbrauch: 180/P; PV ≥ 30 kW ohne Eigenverbrauch: 6.20; Wasserkraft < 150 kW: 12.00; alle Technologien ≥ 150 kW sowie Wind, Biomasse, Geothermie: keine.
- BR-3.1.3b: Keine Rundung des Werts 180/P in der Berechnung; Anzeige auf 4 Nachkommastellen Rp./kWh.
- BR-3.1.3c: Die Leistung ist die DC-Spitzenleistung der Vorderseite des Generators (Art. 13 Abs. 1 EnV); Hinweistext im Flow.

##### FR-3.1.4: Optionen und Rekonfiguration

| Field | Value |
|---|---|
| **ID** | FR-3.1.4 |
| **Title** | Änderung der Anlagendaten mit Gültigkeitsdatum |
| **Description** | Das System SHALL Änderungen von Anlagendaten (Leistung, Eigenverbrauch, iMS-Datum, Modus, Tarif, Minimal-Override, provisorischer Preis) über Options/Reconfigure Flow mit einem Gültigkeitsdatum erfassen und eine versionierte Historie der Anlagendaten führen. |
| **Priority** | Must |
| **Source** | Auftrag §6, §7 (Änderung der Anlagendaten innerhalb eines Zeitraums) |
| **Dependencies** | FR-3.7.1 |

**Acceptance Criteria:**
- GIVEN Leistung 25 kWp, WHEN der Benutzer ab 15.5.2026 auf 40 kWp mit Eigenverbrauch erweitert, THEN gilt für Stunden vor dem 15.5.2026 6.00 Rp. und ab dem 15.5.2026 4.50 Rp. Minimum.
- GIVEN eine gespeicherte Änderung, WHEN das Gültigkeitsdatum in der Vergangenheit liegt, THEN bietet das System die Neuberechnung ab diesem Datum an (FR-3.7.1).

**Business Rules:**
- BR-3.1.4a: Gültigkeitsdatum ist ein Kalendertag in Europe/Zurich, wirksam ab 00:00.
- BR-3.1.4b: Ein Wechsel der Energie-Entität ist eine Rekonfiguration und SHALL eine vollständige Neuberechnung anbieten.

#### FR-3.2: Rechtsregeln und Preisberechnung

##### FR-3.2.1: Zeitlich versionierte Regeln

| Field | Value |
|---|---|
| **ID** | FR-3.2.1 |
| **Title** | Regelauswahl je Zeitpunkt |
| **Description** | Das System SHALL für jedes Abrechnungsintervall die zu diesem Zeitpunkt gültige Regel auf Basis Datum, Inbetriebnahme- und iMS-Datum auswählen. Die Regeltabelle SHALL erweiterbar sein, ohne den Rechenkern zu ändern. |
| **Priority** | Must |
| **Source** | Auftrag §4, §6 |
| **Dependencies** | FR-3.1.1 |

**Acceptance Criteria:**
- GIVEN eine Anlage mit iMS, WHEN ein Backfill 1.12.2026 bis 31.1.2027 läuft, THEN werden Dezember-Stunden mit R2026 und Januar-Stunden mit R2027-SPOT berechnet, Grenze 1.1.2027 00:00 Europe/Zurich.
- GIVEN eine vor 2027 in Betrieb genommene Anlage ohne iMS, WHEN Stunden in 2027 berechnet werden, THEN gilt R2027-TRANS.
- GIVEN eine ab 1.1.2027 in Betrieb genommene Anlage ohne iMS, WHEN Stunden in 2027 berechnet werden, THEN gilt R2027-SPOT und ein Repair Issue weist auf ABW-3 hin.
- GIVEN ein Zeitpunkt vor 1.1.2026 im Modus «Gesetzlich», WHEN berechnet wird, THEN wird die Stunde als «keine Regel» übersprungen und im Ergebnis ausgewiesen.

**Business Rules:**
- BR-3.2.1a: R2026 (1.1.2026–31.12.2026): Preis = max(RMP_Q, Min).
- BR-3.2.1b: R2027-SPOT (ab 1.1.2027, iMS vorhanden): Vergütung je Intervall = Energie × Spot_CHF + Energie × max(0, Min − RMP_Q).
- BR-3.2.1c: R2027-TRANS (1.1.2027–31.12.2027, Inbetriebnahme vor 1.1.2027, kein iMS bzw. vor iMS-Datum): wie R2026, mit den Werten nach Art. 12 Abs. 1 und 1bis EnV Fassung 2026.
- BR-3.2.1d: Ab 1.1.2028 ohne iMS: R2027-SPOT mit Repair Issue (ABW-11).
- BR-3.2.1e: Jede Regel trägt Rechtsgrundlage, Gültigkeitsbeginn und -ende; diese werden im Preis-Sensor und im Backfill-Ergebnis ausgewiesen.

##### FR-3.2.2: Quartalspreis RMP mit Minimum

| Field | Value |
|---|---|
| **ID** | FR-3.2.2 |
| **Title** | Preis nach R2026 / R2027-TRANS |
| **Description** | Das System SHALL je Quartal den Preis max(RMP_Q der gewählten Technologie, Min) bilden; ist der RMP noch nicht publiziert, gilt der provisorische Preis (FR-3.2.5). |
| **Priority** | Must |
| **Source** | Art. 15 Abs. 1bis EnG 2026, Art. 12 EnV 2026 |
| **Dependencies** | FR-3.3.1, FR-3.1.3 |

**Acceptance Criteria:**
- GIVEN RMP_Q2/2026 = 4.50 Rp. und Min = 6.00 Rp., WHEN Q2 final berechnet wird, THEN gilt 0.0600 CHF/kWh, Status final, Regel-Detail «Minimum».
- GIVEN RMP_Q3/2026 = 8.20 Rp. und Min = 6.00 Rp., WHEN Q3 final berechnet wird, THEN gilt 0.0820 CHF/kWh, Regel-Detail «RMP».

**Business Rules:**
- BR-3.2.2a: Der RMP gilt für alle Stunden des Quartals einheitlich (keine Gewichtung mit dem eigenen Profil).

##### FR-3.2.3: Spot mit Differenzbetrag

| Field | Value |
|---|---|
| **ID** | FR-3.2.3 |
| **Title** | Vergütung nach R2027-SPOT |
| **Description** | Das System SHALL je Intervall den Day-Ahead-Spotpreis CH in EUR/MWh mit dem SNB-Tageskurs des Liefertags in CHF/kWh umrechnen und mit der eingespeisten Energie multiplizieren. Zusätzlich SHALL es je Quartal den Differenzbetrag max(0, Min − RMP_Q) pro kWh auf alle Stunden des Quartals anteilig nach Energie verbuchen. |
| **Priority** | Must |
| **Source** | Art. 15 Abs. 1bis EnG 2027, Art. 12 Abs. 1–2, 12a EnV 2027 |
| **Dependencies** | FR-3.3.2, FR-3.3.3, FR-3.3.4 |

**Acceptance Criteria:**
- GIVEN Spot 80 EUR/MWh und Kurs 0.94 CHF/EUR, WHEN 2 kWh in dieser Stunde eingespeist werden, THEN beträgt der Spotanteil 0.1504 CHF.
- GIVEN ein Samstag, WHEN der Kurs ermittelt wird, THEN gilt der Kurs des letzten SNB-Werktags davor.
- GIVEN Min 6.00 Rp. und RMP_Q1/2027 = 4.00 Rp., WHEN Q1 final wird, THEN wird je Stunde Energie × 0.02 CHF zusätzlich verbucht und die Summe für Q1 entspricht E_Q1 × 0.02 CHF ± 0.01 CHF.
- GIVEN RMP_Q ≥ Min, WHEN Q final wird, THEN ist der Differenzbetrag 0.

**Business Rules:**
- BR-3.2.3a: Verteilung des Differenzbetrags auf Stunden proportional zur Energie, damit das Dashboard Tages- und Monatsansichten korrekt zeigt (Summe gesetzeskonform, zeitliche Verteilung ist Darstellungskonvention).
- BR-3.2.3b: Provisorischer Differenzbetrag im laufenden Quartal (OQ-7 entschieden): Default Schätzung. Geschätzter RMP = Durchschnitt der bisherigen Spotpreise des Quartals in CHF, gewichtet mit der eigenen stündlichen Einspeisung; daraus max(0, Min − RMP_geschätzt). Neue Stunden werden stündlich mit der zuletzt berechneten Schätzung verbucht; einmal täglich wird das laufende Quartal mit aktualisierter Schätzung neu geschrieben. Option: provisorisch 0. Status «provisorisch (geschätzt)» im Preis-Sensor.

##### FR-3.2.4: Auflösung der Spotpreise

| Field | Value |
|---|---|
| **ID** | FR-3.2.4 |
| **Title** | 15-Minuten- und Stunden-Auflösung |
| **Description** | Das System SHALL 15- und 60-Minuten-Spotpreise verarbeiten. Liegen 5-Minuten-Statistiken der Energie vor, SHALL es je Viertelstunde exakt rechnen; sonst SHALL es pro Stunde mit dem arithmetischen Mittel der Viertelstundenpreise rechnen. |
| **Priority** | Must |
| **Source** | Abgeleitet aus Recorder-Constraint 2.5 |
| **Dependencies** | FR-3.2.3 |

**Acceptance Criteria:**
- GIVEN 15-Minuten-Preise und vorhandene 5-Minuten-Energie, WHEN eine Stunde verbucht wird, THEN entspricht der Betrag Σ(E_15min × Preis_15min).
- GIVEN 15-Minuten-Preise und nur Stundenenergie, WHEN ein Backfill läuft, THEN wird das Stundenmittel verwendet und im Ergebnis als «Stundenapproximation» markiert.

**Business Rules:**
- BR-3.2.4a: Die exakte Viertelstundenrechnung ist nur innerhalb der Aufbewahrungsfrist der Kurzzeitstatistik möglich.
- BR-3.2.4b: Für ältere Zeiträume ist die Stundenapproximation eine bekannte Ungenauigkeit (Doku: Known Limitations).

##### FR-3.2.5: Provisorischer Preis

| Field | Value |
|---|---|
| **ID** | FR-3.2.5 |
| **Title** | Provisorischer Preis im laufenden Quartal |
| **Description** | Das System SHALL für Quartale ohne publizierten RMP einen provisorischen Preis verwenden: Default die Minimalvergütung, alternativ der letzte publizierte RMP oder ein fixer Wert. Der Status SHALL als «provisorisch» erkennbar sein. |
| **Priority** | Must |
| **Source** | Auftrag §6 Verhalten |
| **Dependencies** | FR-3.2.2 |

**Acceptance Criteria:**
- GIVEN Q4/2026 nicht publiziert und Default-Einstellung, WHEN der Preis-Sensor gelesen wird, THEN zeigt er Min in CHF/kWh, Attribut Status «provisorisch», Quartal «2026-Q4».
- GIVEN Provisorium «letzter RMP» und kein RMP verfügbar, WHEN berechnet wird, THEN fällt das System auf die Minimalvergütung zurück und vermerkt dies im Attribut.

##### FR-3.2.6: Eigener Tarif

| Field | Value |
|---|---|
| **ID** | FR-3.2.6 |
| **Title** | Fixer Tarif oder Preis-Entität |
| **Description** | Das System SHALL in den Modi «Eigener Tarif» den Preis aus dem fixen Wert bzw. der Preis-Entität übernehmen, ohne Minimum oder RMP anzuwenden. |
| **Priority** | Must |
| **Source** | Auftrag §6 |
| **Dependencies** | FR-3.1.2 |

**Acceptance Criteria:**
- GIVEN Preis-Entität mit 0.12 CHF/kWh, WHEN 1 kWh eingespeist wird, THEN steigt die Vergütung um 0.12 CHF.
- GIVEN die Preis-Entität ist unavailable, WHEN eine Stunde verbucht wird, THEN wird der letzte gültige Preis verwendet und das Attribut «Preisquelle veraltet» gesetzt.

##### FR-3.2.7: HKN-Zuschlag

| Field | Value |
|---|---|
| **ID** | FR-3.2.7 |
| **Title** | Optionaler fixer Zuschlag |
| **Description** | Das System MAY einen fixen Zuschlag in Rp./kWh (z. B. Herkunftsnachweis) zusätzlich zur gesetzlichen Vergütung verbuchen. |
| **Priority** | Could |
| **Source** | Praxis Netzbetreiber |
| **Dependencies** | FR-3.2.1 |

**Acceptance Criteria:**
- GIVEN Zuschlag 1.0 Rp./kWh, WHEN 10 kWh in Q2/2026 final berechnet werden, THEN beträgt die Vergütung 10 × (max(RMP, Min) + 0.01) CHF.

##### FR-3.2.8: MWST-Aufschlag

| Field | Value |
|---|---|
| **ID** | FR-3.2.8 |
| **Title** | Optionaler MWST-Aufschlag |
| **Description** | Das System MAY für MWST-pflichtige Betreiber einen konfigurierbaren MWST-Satz (Default 8.1 %) auf die Vergütung aufschlagen. |
| **Priority** | Could |
| **Source** | ABW-6 |
| **Dependencies** | FR-3.2.1 |

**Acceptance Criteria:**
- GIVEN MWST aktiv mit 8.1 %, WHEN 1.00 CHF Vergütung netto entsteht, THEN verbucht das System 1.081 CHF und weist netto und brutto im Backfill-Ergebnis aus.

#### FR-3.3: Datenquellen

##### FR-3.3.1: RMP-Bezug und Erkennung neuer Quartale

| Field | Value |
|---|---|
| **ID** | FR-3.3.1 |
| **Title** | RMP automatisch beziehen |
| **Description** | Das System SHALL die RMP-Werte pro Technologie und Quartal automatisch von der BFE-Publikation beziehen, lokal cachen, neu publizierte Quartale erkennen und nachträgliche Wertänderungen (Korrekturen) feststellen. |
| **Priority** | Must |
| **Source** | Auftrag §6, §7 |
| **Dependencies** | OQ-1 |

**Acceptance Criteria:**
- GIVEN Q3/2026 ist im Cache nicht vorhanden, WHEN der nächste Abruf Q3/2026 enthält, THEN wird das Quartal als «neu publiziert» markiert und FR-3.5.2 ausgelöst.
- GIVEN Q2/2026 = 4.50 im Cache, WHEN die Quelle 4.60 liefert, THEN wird eine Korrektur protokolliert (alter Wert, neuer Wert, Zeitpunkt) und FR-3.5.2 für Q2 ausgelöst.
- GIVEN die Quelle liefert ein nicht interpretierbares Format, WHEN geparst wird, THEN bleibt der Cache unverändert und ein Repair Issue «Format der RMP-Quelle geändert» wird erstellt.

**Business Rules:**
- BR-3.3.1a: Abruf mit bedingtem Request (ETag/Last-Modified): normal täglich; in den ersten 21 Kalendertagen nach Quartalsende stündlich, solange der Vorquartalswert fehlt.
- BR-3.3.1d: Primär wird die Quartals-CSV verwendet; die Monats-CSV wird zur Information (Attribut) gelesen, aber nicht abgerechnet, da Art. 12 EnV den vierteljährlichen RMP vorschreibt.
- BR-3.3.1e: Umrechnung CHF/MWh in CHF/kWh durch Division durch 1000.
- BR-3.3.1b: Plausibilitätsprüfung: Werte zwischen −50 und 100 Rp./kWh, Quartal nicht in der Zukunft; sonst verwerfen und loggen.
- BR-3.3.1c: Manuelle Erfassung eines RMP-Werts per Action ist als Notfallweg möglich (FR-3.6.3) und wird von später publizierten offiziellen Werten überschrieben.

##### FR-3.3.2: Spotpreise ENTSO-E

| Field | Value |
|---|---|
| **ID** | FR-3.3.2 |
| **Title** | Day-Ahead CH über ENTSO-E |
| **Description** | Das System SHOULD mit Token Day-Ahead-Preise der Gebotszone CH von ENTSO-E beziehen und historisch für Backfills nachladen. |
| **Priority** | Should |
| **Source** | Auftrag §6 |
| **Dependencies** | FR-3.1.1 |

**Acceptance Criteria:**
- GIVEN gültiges Token, WHEN Spotpreise für einen Tag abgefragt werden, THEN liegen 24 Stunden- oder 96 Viertelstundenwerte (bzw. 23/25 bzw. 92/100 an Umstellungstagen) vor.
- GIVEN Token wird ungültig, WHEN ein Abruf 401 liefert, THEN startet ein Reauth Flow und bis dahin wird Energy-Charts verwendet.

##### FR-3.3.3: Spotpreise Energy-Charts (Fallback)

| Field | Value |
|---|---|
| **ID** | FR-3.3.3 |
| **Title** | Fallback ohne Token |
| **Description** | Das System SHALL ohne Token oder bei ENTSO-E-Ausfall Day-Ahead-Preise CH von Energy-Charts beziehen und die Quelle im Attribut ausweisen. |
| **Priority** | Must |
| **Source** | Auftrag §6 |
| **Dependencies** | None |

**Acceptance Criteria:**
- GIVEN kein Token, WHEN Spotpreise benötigt werden, THEN stammen sie von Energy-Charts und das Attribut «Quelle» lautet entsprechend inkl. Lizenzhinweis.
- GIVEN beide Quellen nicht erreichbar, WHEN eine Stunde verbucht werden muss, THEN wird die Stunde als «ausstehend» vorgemerkt und später nachgerechnet (FR-3.5.1).

##### FR-3.3.4: EUR/CHF-Tageskurs SNB

| Field | Value |
|---|---|
| **ID** | FR-3.3.4 |
| **Title** | Wechselkurs nach Art. 12 Abs. 1 EnV 2027 |
| **Description** | Das System SHALL für R2027-SPOT den EUR/CHF-Tageskurs der SNB des Liefertags verwenden, an Wochenenden und Feiertagen den Kurs des letzten Werktags. |
| **Priority** | Must |
| **Source** | ABW-2 |
| **Dependencies** | D-2 |

**Acceptance Criteria:**
- GIVEN Liefertag Montag nach Ostern, WHEN der Kurs ermittelt wird, THEN gilt der Kurs vom Gründonnerstag.
- GIVEN der Kurs des Liefertags ist noch nicht publiziert, WHEN eine Stunde verbucht wird, THEN wird der letzte verfügbare Kurs provisorisch verwendet und nach Publikation korrigiert.
- GIVEN für den Liefertag und die 10 Tage davor ist kein SNB-Kurs gespeichert, WHEN eine Stunde verbucht wird, THEN wird der EZB-Referenzkurs verwendet und die Stunde mit «fx_substitute» markiert.

**Business Rules:**
- BR-3.3.4a: Primärquelle ist der SNB-RSS-Feed (11-Uhr-Kurse, nur die letzten 7 Werktage). Jeder empfangene Kurs wird dauerhaft gespeichert; ein SNB-Kurs ersetzt einen gespeicherten EZB-Kurs desselben Tages.
- BR-3.3.4b: An Wochenenden und Bankfeiertagen publiziert die SNB keinen Kurs; das ist keine Lücke, es gilt der Kurs des letzten Werktags.
- BR-3.3.4c: Der EZB-Referenzkurs (14:15 Uhr) wird nur als gekennzeichneter Ersatz verwendet: wenn HA länger als ca. 9 Tage offline war oder Zeiträume vor der Installation berechnet werden.
- BR-3.3.4d: Grössenordnung der Abweichung SNB ↔ EZB (Stichprobe 26.11.–4.12.2026): im Mittel 0.07 %, maximal 0.34 %; bei 8 Rp./kWh Spotpreis höchstens ca. 0.03 Rp./kWh.

#### FR-3.4: Entitäten

##### FR-3.4.1: Preis-Sensor

| Field | Value |
|---|---|
| **ID** | FR-3.4.1 |
| **Title** | Aktueller Vergütungspreis |
| **Description** | Das System SHALL einen Sensor mit dem aktuell geltenden Vergütungspreis in CHF/kWh bereitstellen, mit Attributen Status (provisorisch/final), Quartal, Regel-ID, Regel-Detail (RMP/Minimum/Spot+Differenz/eigener Tarif), RMP, Minimalvergütung, Spotpreis, Kurs, Quelle. |
| **Priority** | Must |
| **Source** | Auftrag §6 Entitäten |
| **Dependencies** | FR-3.2.1 |

**Acceptance Criteria:**
- GIVEN R2026 und Q4/2026 provisorisch, WHEN der Sensor gelesen wird, THEN zeigt er den provisorischen Preis und Status «provisorisch».
- GIVEN R2027-SPOT, WHEN die Stunde wechselt, THEN aktualisiert sich der Wert auf Spot_CHF + provisorischer Differenzbetrag.
- GIVEN der Sensor kann wegen fehlender Daten keinen Preis bestimmen, WHEN er gelesen wird, THEN ist er unavailable und es wird einmalig geloggt.

##### FR-3.4.2: Vergütungs-Sensor und Dashboard-Statistik

| Field | Value |
|---|---|
| **ID** | FR-3.4.2 |
| **Title** | Kumulierte Vergütung in CHF |
| **Description** | Das System SHALL eine kumulierte Vergütung in CHF als externe Langzeitstatistik für das Energy Dashboard schreiben und zusätzlich einen Vergütungs-Sensor (device_class monetary, ohne state_class, damit keine zweite, unkorrigierte Statistik entsteht) bereitstellen, dessen Wert der letzten Summe der Statistik entspricht. |
| **Priority** | Must |
| **Source** | Auftrag §5, §6; Kapitel 2.8 |
| **Dependencies** | FR-3.5.1 |

**Acceptance Criteria:**
- GIVEN die Statistik ist im Energy Dashboard als Vergütung der Rückspeisung ausgewählt, WHEN ein Backfill den Wert von Q2 ändert, THEN zeigt das Dashboard für Q2 den neuen Ertrag ohne Neustart.
- GIVEN die Energie-Validierung des Dashboards, WHEN sie läuft, THEN meldet sie für die Statistik keine Fehler.

**Business Rules:**
- BR-3.4.2a: Die Dashboard-Statistik wird stündlich geschrieben, sobald die Energie-Statistik der Stunde vom Recorder kompiliert ist; die laufende Stunde erscheint daher mit rund einer Stunde Verzögerung.

##### FR-3.4.3: Info-Sensoren

| Field | Value |
|---|---|
| **ID** | FR-3.4.3 |
| **Title** | Publikations- und Backfill-Info |
| **Description** | Das System SHALL Diagnose-Sensoren bereitstellen: «Zuletzt publiziertes Quartal» (mit RMP-Wert und Publikationszeitpunkt), «Letzter Backfill» (Zeitstempel; Attribute Zeitraum, Auslöser, alte/neue Summe, Differenz), «Minimalvergütung» (Rp./kWh). Optional (standardmässig deaktiviert): «Spotpreis aktuell», «Datenquellen-Status». |
| **Priority** | Must |
| **Source** | Auftrag §6 |
| **Dependencies** | FR-3.3.1, FR-3.5.2 |

**Acceptance Criteria:**
- GIVEN Q3/2026 wurde publiziert und nachgerechnet, WHEN die Sensoren gelesen werden, THEN zeigt «Zuletzt publiziertes Quartal» 2026-Q3 und «Letzter Backfill» den Zeitpunkt der automatischen Korrektur mit Auslöser «RMP publiziert».

#### FR-3.5: Statistik-Fortschreibung und automatische Korrektur

##### FR-3.5.1: Laufende Fortschreibung

| Field | Value |
|---|---|
| **ID** | FR-3.5.1 |
| **Title** | Stündliche Fortschreibung |
| **Description** | Das System SHALL nach jeder vollen Stunde die Vergütung der abgeschlossenen Stunde(n) aus der Energie-Statistik berechnen und die externe Statistik fortschreiben; ausgefallene Stunden (Neustart, Quellenausfall) SHALL es automatisch nachholen. |
| **Priority** | Must |
| **Source** | Auftrag §3 |
| **Dependencies** | FR-3.2.1 |

**Acceptance Criteria:**
- GIVEN HA war 5 Stunden ausgeschaltet, WHEN HA startet, THEN werden die fehlenden Stunden nachgerechnet und die Summe ist lückenlos.
- GIVEN die Energie-Statistik hat für eine Stunde keinen Wert, WHEN gerechnet wird, THEN wird 0 kWh angenommen und die Stunde als Lücke im Diagnose-Speicher vermerkt.

##### FR-3.5.2: Automatische Korrektur nach Publikation

| Field | Value |
|---|---|
| **ID** | FR-3.5.2 |
| **Title** | Rückwirkende Korrektur ohne Benutzereingriff |
| **Description** | Das System SHALL nach Erkennung eines neu publizierten oder korrigierten RMP den betroffenen Quartalszeitraum automatisch neu berechnen, die Stundenwerte der Statistik ersetzen und alle nachfolgenden Summen fortlaufend neu bilden (Anhang E). |
| **Priority** | Must |
| **Source** | Auftrag §3, §8 |
| **Dependencies** | FR-3.3.1, FR-3.5.3 |

**Acceptance Criteria:**
- GIVEN Q2/2026 provisorisch mit Min 6.00 verbucht, WHEN RMP_Q2 = 7.10 publiziert wird, THEN zeigt das Dashboard für 1.4.–30.6.2026 Σ(E_h × 0.071) CHF mit max. 0.01 CHF Abweichung, und Juli-Werte bleiben in ihrer Stundenhöhe unverändert.
- GIVEN eine laufende automatische Korrektur, WHEN ein zweites Quartal publiziert wird, THEN wird es nach Abschluss der ersten Korrektur in die Warteschlange eingereiht.

##### FR-3.5.3: Robuster Backfill-Job

| Field | Value |
|---|---|
| **ID** | FR-3.5.3 |
| **Title** | Fortsetzbarkeit und Idempotenz |
| **Description** | Das System SHALL jeden Backfill als persistierten Job mit Zeitraum, Auslöser und Fortschritt führen; nach Neustart SHALL ein unvollständiger Job fortgesetzt bzw. idempotent neu ausgeführt werden. |
| **Priority** | Must |
| **Source** | Auftrag §7 (Neustart während eines Backfills) |
| **Dependencies** | None |

**Acceptance Criteria:**
- GIVEN ein Backfill für Q2 ist zu 50 % fertig, WHEN HA neu startet, THEN wird der Job nach dem Start abgeschlossen und das Ergebnis ist identisch mit einem ununterbrochenen Lauf.
- GIVEN ein Backfill wird zweimal mit gleichen Eingaben ausgeführt, WHEN beide fertig sind, THEN ist die Statistik identisch (Idempotenz).

**Business Rules:**
- BR-3.5.3a: Die Neuberechnung schreibt alle Stunden ab Zeitraumbeginn bis zur Gegenwart mit absoluten Werten in einer Transaktion neu (Anhang E).
- BR-3.5.3b: Gleichzeitig läuft höchstens ein Backfill pro Config Entry; die stündliche Fortschreibung pausiert währenddessen.
- BR-3.5.3c: Verfahren, Invariante und Selbstheilung siehe Anhang E.

##### FR-3.5.4: Demo-Modus, Startdatum und bisherige Statistik

| Field | Value |
|---|---|
| **ID** | FR-3.5.4 |
| **Title** | Schutz bestehender Energy-Dashboard-Daten |
| **Description** | Das System SHALL nie die Energy-Dashboard-Konfiguration oder Statistiken anderer Quellen ändern. Im Demo-Modus SHALL es keine Statistik schreiben. Vor dem Startdatum SHALL seine Statistik eine Kopie der bisherigen Vergütungsstatistik sein; ab dem Startdatum rechnet es selbst. |
| **Priority** | Must |
| **Source** | Benutzeranforderung 2026-12-07 |
| **Dependencies** | FR-3.5.1, FR-3.5.2 |

**Acceptance Criteria:**
- GIVEN Demo-Modus aktiv, WHEN Fortschreibung, Korrektur, Backfill oder Repair-Bestätigung laufen, THEN wird keine Statistik erstellt oder geändert; die Sensoren zeigen die berechneten Werte.
- GIVEN Startdatum 1.4.2026 und bisherige Statistik gesetzt, WHEN die Statistik geschrieben wird, THEN sind alle Stunden vor dem 1.4.2026 identisch mit der bisherigen Statistik und ab dem 1.4.2026 berechnet.
- GIVEN Startdatum in der Zukunft, WHEN die Statistik geschrieben wird, THEN ist sie vollständig identisch mit der bisherigen Statistik.
- GIVEN das Dashboard wurde vor dem Startdatum umgestellt (bisherige Statistik endet), WHEN weitere Stunden vor dem Startdatum anfallen, THEN werden sie berechnet statt mit 0 verbucht.

**Business Rules:**
- BR-3.5.4a: Demo-Modus ist bei neuen Anlagen standardmässig aktiv.
- BR-3.5.4b: Die bisherige Statistik wird aus der Energy-Konfiguration vorgeschlagen (`stat_compensation` bzw. `<sensor>_compensation` bei fixem Tarif oder Preis-Entität).
- BR-3.5.4c: Stunden, die in der bisherigen Statistik fehlen, behalten den bereits geschriebenen Wert, sonst 0. Ohne bisherige Statistik sind Stunden vor dem Startdatum 0.
- BR-3.5.4d: Eine Änderung von Startdatum, bisheriger Statistik oder Energie-Sensor schreibt die Statistik ab dem frühesten betroffenen Zeitpunkt neu. Die letzten 48 Stunden vor dem Startdatum werden täglich erneut kopiert (verspätete Zeilen).
- BR-3.5.4e: Die Umstellung des Energy Dashboards erfolgt ausschliesslich durch den Benutzer (Anleitung `docs/user-guide.md`).

#### FR-3.6: Manueller Backfill und Actions

##### FR-3.6.1: Action Backfill

| Field | Value |
|---|---|
| **ID** | FR-3.6.1 |
| **Title** | Manueller Backfill mit Dry-Run |
| **Description** | Das System SHALL eine Action bereitstellen, die für einen Config Entry und einen beliebigen Zeitraum (Start, Ende) die Vergütung neu berechnet; mit Dry-Run ohne Schreiben. Das Ergebnis SHALL als Action-Response zurückgegeben werden: alte Summe, neue Summe, Differenz in CHF, Energie kWh, Aufschlüsselung je Quartal und Regel, Warnungen (Lücken, provisorische Quartale, Stundenapproximation). |
| **Priority** | Must |
| **Source** | Auftrag §6 |
| **Dependencies** | FR-3.5.3 |

**Acceptance Criteria:**
- GIVEN Dry-Run für Q2/2026, WHEN die Action läuft, THEN liefert sie alte Summe, neue Summe und Differenz und die Statistik bleibt unverändert.
- GIVEN Start nach Ende oder Ende in der Zukunft, WHEN die Action aufgerufen wird, THEN schlägt sie mit übersetzter Fehlermeldung fehl.
- GIVEN der Zeitraum liegt teilweise vor dem ersten Energie-Statistikwert, WHEN die Action läuft, THEN wird der Zeitraum auf vorhandene Daten gekürzt und eine Warnung ausgegeben.

**Business Rules:**
- BR-3.6.1a: Zeitangaben werden auf volle Stunden in Europe/Zurich abgerundet (Start) bzw. aufgerundet (Ende).
- BR-3.6.1b: Ein Zeitraum von bis zu 5 Jahren ist zulässig.

##### FR-3.6.2: Action RMP-Aktualisierung

| Field | Value |
|---|---|
| **ID** | FR-3.6.2 |
| **Title** | Referenzpreise sofort abrufen |
| **Description** | Das System SHOULD eine Action anbieten, die den RMP-Abruf sofort auslöst und die gefundenen Änderungen zurückgibt. |
| **Priority** | Should |
| **Source** | Abgeleitet |
| **Dependencies** | FR-3.3.1 |

**Acceptance Criteria:**
- GIVEN ein neues Quartal ist publiziert, WHEN die Action läuft, THEN gibt sie das Quartal als neu zurück und die automatische Korrektur startet.

##### FR-3.6.3: Action manueller RMP

| Field | Value |
|---|---|
| **ID** | FR-3.6.3 |
| **Title** | RMP manuell setzen |
| **Description** | Das System SHOULD eine Action anbieten, mit der ein RMP für Quartal und Technologie manuell gesetzt wird (Notfall bei Quellenausfall), gekennzeichnet als «manuell». |
| **Priority** | Should |
| **Source** | Auftrag §7 (Quelle nicht erreichbar, Format geändert) |
| **Dependencies** | FR-3.3.1 |

**Acceptance Criteria:**
- GIVEN Quelle nicht erreichbar und manueller RMP für Q3/2026 gesetzt, WHEN die automatische Korrektur läuft, THEN wird Q3 mit Status «final (manuell)» berechnet; WHEN später der offizielle Wert abweicht, THEN wird erneut korrigiert.

#### FR-3.7: Konfigurationsänderung

##### FR-3.7.1: Neuberechnung anbieten

| Field | Value |
|---|---|
| **ID** | FR-3.7.1 |
| **Title** | Neuberechnung nach Änderung |
| **Description** | Das System SHALL nach einer Änderung mit Wirkung in der Vergangenheit ein behebbares Repair Issue erstellen, das die Neuberechnung ab dem Gültigkeitsdatum mit Vorschau (Dry-Run-Ergebnis) anbietet. |
| **Priority** | Must |
| **Source** | Auftrag §6 |
| **Dependencies** | FR-3.1.4, FR-3.6.1 |

**Acceptance Criteria:**
- GIVEN Leistung rückwirkend ab 1.1.2026 geändert, WHEN der Options Flow gespeichert wird, THEN erscheint ein Repair Issue mit Vorschau «Differenz +X.XX CHF»; WHEN der Benutzer bestätigt, THEN läuft der Backfill; WHEN er ablehnt, THEN bleibt die Historie unverändert und die Änderung gilt nur für neue Stunden.

#### FR-3.8: Diagnose und Betrieb

##### FR-3.8.1: Diagnostics und Repairs

| Field | Value |
|---|---|
| **ID** | FR-3.8.1 |
| **Title** | Diagnose |
| **Description** | Das System SHALL Diagnostics mit Konfiguration (Token geschwärzt), Anlagendaten-Historie, RMP-Cache, Regelzuordnung, Backfill-Journal und Lücken liefern und Repair Issues für die Fehler in Kapitel 6.2 erzeugen. |
| **Priority** | Must |
| **Source** | Quality Scale Gold (diagnostics, repair-issues) |
| **Dependencies** | None |

**Acceptance Criteria:**
- GIVEN ein konfiguriertes ENTSO-E-Token, WHEN Diagnostics heruntergeladen wird, THEN ist das Token geschwärzt.

### 3.2 Use Cases

#### UC-3.2.1: Ersteinrichtung mit historischem Backfill

| Field | Value |
|---|---|
| **ID** | UC-3.2.1 |
| **Title** | Einrichtung und Erstberechnung |
| **Actor(s)** | Betreiber |
| **Preconditions** | Einspeise-Energie-Entität mit Statistik ab 1.1.2026 |
| **Postconditions** | Dashboard-Statistik vorhanden ab Inbetriebnahme bzw. 1.1.2026 |
| **Priority** | Must |
| **Related Requirements** | FR-3.1.1, FR-3.1.2, FR-3.1.3, FR-3.5.1, FR-3.6.1 |

**Main Flow:**
1. Betreiber fügt die Integration hinzu und erfasst Anlage, Energie-Entität, Modus.
2. System prüft Energie-Statistik und Datenquellen, zeigt berechnete Minimalvergütung.
3. Betreiber wählt «Historie ab Datum berechnen» (Default: frühester Statistikwert, frühestens 1.1.2026).
4. System legt Gerät und Entitäten an und startet einen Backfill-Job.
5. Betreiber wählt im Energy Dashboard die Statistik als Vergütung der Rückspeisung.

**Alternative Flows:**
- **3a.** Betreiber verzichtet auf Historie: Statistik beginnt mit der aktuellen Stunde.

**Exception Flows:**
- **E1.** RMP-Quelle nicht erreichbar: Backfill rechnet mit provisorischen Preisen; Korrektur folgt automatisch nach erfolgreichem Abruf.

```mermaid
sequenceDiagram
    actor B as Betreiber
    participant CF as Config Flow
    participant I as Integration
    participant L as Library
    participant R as Recorder
    B->>CF: Anlage, Entität, Modus
    CF->>R: Energie-Statistik prüfen
    CF->>L: Quellen testen
    L-->>CF: OK
    CF-->>B: Minimalvergütung anzeigen
    B->>CF: Historie ab 1.1.2026
    CF->>I: Eintrag erstellen
    I->>L: RMP und Spot laden
    I->>R: Stündliche Energie lesen
    I->>R: Externe Vergütungsstatistik schreiben
    I-->>B: Sensor Letzter Backfill aktualisiert
```

#### UC-3.2.2: Automatische Korrektur nach RMP-Publikation

| Field | Value |
|---|---|
| **ID** | UC-3.2.2 |
| **Title** | Publikation Q2/2026 und Nachrechnung |
| **Actor(s)** | System (zeitgesteuert) |
| **Preconditions** | Q2/2026 provisorisch verbucht |
| **Postconditions** | Q2/2026 final; Folgesummen neu gebildet |
| **Priority** | Must |
| **Related Requirements** | FR-3.3.1, FR-3.5.2, FR-3.5.3, FR-3.4.3 |

**Main Flow:**
1. Abruf erkennt RMP_Q2/2026 als neu.
2. System erstellt Backfill-Job 1.4.2026 00:00 bis 1.7.2026 00:00 Europe/Zurich.
3. System liest stündliche Energie und berechnet je Stunde mit max(RMP, Min).
4. System bildet die Summen ab 1.4.2026 bis zur Gegenwart neu (Stundenwerte ab 1.7. unverändert) und schreibt sie in einem Aufruf.
5. System aktualisiert Info-Sensoren und schreibt einen Logbuch-Eintrag.

**Alternative Flows:**
- **1a.** RMP-Korrektur eines bereits finalen Quartals: gleicher Ablauf, Auslöser «RMP korrigiert».

**Exception Flows:**
- **E1.** Neustart in Schritt 3 oder 4: Fortsetzung nach FR-3.5.3.
- **E2.** Energie-Statistik für Teile von Q2 gelöscht (Purge): betroffene Stunden bleiben unverändert, Warnung im Ergebnis.

```mermaid
sequenceDiagram
    participant T as Zeitplan
    participant C as Referenzpreis-Koordinator
    participant J as Backfill-Engine
    participant S as Speicher
    participant R as Recorder
    T->>C: Abruf
    C->>C: Vergleich mit Cache
    C->>S: Q2 neu, Job anlegen
    C->>J: Job starten
    J->>R: Energie Q2 lesen
    J->>S: Differenz und Status speichern
    J->>R: Zeilen ab 1.4. bis jetzt neu schreiben
    J->>S: Job abgeschlossen
```

#### UC-3.2.3: Manueller Backfill mit Dry-Run

| Field | Value |
|---|---|
| **ID** | UC-3.2.3 |
| **Title** | Prüfen und Anwenden einer Neuberechnung |
| **Actor(s)** | Power-User |
| **Preconditions** | Integration eingerichtet |
| **Postconditions** | Ergebnis geliefert; bei Anwendung Statistik korrigiert |
| **Priority** | Must |
| **Related Requirements** | FR-3.6.1, FR-3.5.3 |

**Main Flow:**
1. Benutzer ruft die Backfill-Action mit Zeitraum und Dry-Run auf.
2. System liefert alte Summe, neue Summe, Differenz und Aufschlüsselung.
3. Benutzer ruft die Action ohne Dry-Run auf.
4. System führt den Backfill aus und liefert das Ergebnis.

**Alternative Flows:**
- **3a.** Benutzer bricht ab; keine Änderung.

**Exception Flows:**
- **E1.** Bereits laufender Job: Action schlägt mit «Backfill läuft bereits» fehl.

#### UC-3.2.4: Jahreswechsel 2026/2027

| Field | Value |
|---|---|
| **ID** | UC-3.2.4 |
| **Title** | Regelwechsel |
| **Actor(s)** | System |
| **Preconditions** | Modus «Gesetzlich» |
| **Postconditions** | Ab 1.1.2027 passende Regel aktiv |
| **Priority** | Must |
| **Related Requirements** | FR-3.2.1, FR-3.2.3, FR-3.3.4 |

**Main Flow:**
1. Um 1.1.2027 00:00 Europe/Zurich wählt das System anhand iMS- und Inbetriebnahmedatum R2027-SPOT oder R2027-TRANS.
2. Preis-Sensor zeigt neue Regel-ID.

**Alternative Flows:**
- **1a.** iMS-Datum in 2027 erfasst: Wechsel von R2027-TRANS zu R2027-SPOT ab diesem Datum.

**Exception Flows:**
- **E1.** Keine Spotpreise verfügbar: Stunden werden als ausstehend markiert und nachgeholt.

### 3.3 Feature-Interaktion

```mermaid
graph LR
    Cfg[Konfiguration FR-3.1] --> Rules[Regeln FR-3.2]
    Src[Datenquellen FR-3.3] --> Rules
    Rules --> Live[Fortschreibung FR-3.5.1]
    Src --> Auto[Auto-Korrektur FR-3.5.2]
    Auto --> Job[Backfill-Job FR-3.5.3]
    Act[Actions FR-3.6] --> Job
    Cfg --> Chg[Neuberechnung anbieten FR-3.7]
    Chg --> Job
    Live --> Ent[Entitäten FR-3.4]
    Job --> Ent
    Job --> Diag[Diagnose FR-3.8]
```

---

## 4. Benutzeroberfläche (User Interface)

### 4.1 Masken

| Maske | Zweck | Zugriff | Einstieg |
|---|---|---|---|
| Config Flow «Anlage» | Technologie, kWp, Eigenverbrauch, Inbetriebnahme, iMS | Admin | Integration hinzufügen |
| Config Flow «Datenbasis» | Energie-Entität, Historie ab | Admin | Schritt 2 |
| Config Flow «Abrechnung» | Modus, Tarif/Preis-Entität, provisorischer Preis, Override Min, Zuschlag, MWST | Admin | Schritt 3 |
| Config Flow «Preisquellen» | ENTSO-E-Token optional | Admin | Schritt 4 (nur Gesetzlich) |
| Options Flow | Änderungen mit Gültigkeitsdatum | Admin | Konfigurieren |
| Reconfigure Flow | Energie-Entität, Technologie | Admin | Neu konfigurieren |
| Reauth Flow | Neues ENTSO-E-Token | Admin | Benachrichtigung |
| Repair Flow | Neuberechnung bestätigen | Admin | Reparaturen |
| Gerät | Entitäten, Diagnose | Alle | Geräteseite |

### 4.2 Navigationsfluss

```mermaid
graph TD
    Add[Integration hinzufügen] --> A[Anlage]
    A --> D[Datenbasis]
    D --> M[Abrechnung]
    M -->|Gesetzlich| Q[Preisquellen]
    M -->|Eigener Tarif| Done[Eintrag erstellt]
    Q --> Done
    Done --> Opt[Options Flow]
    Opt -->|Wirkung in Vergangenheit| Rep[Repair: Neuberechnung]
    Rep -->|bestätigt| BF[Backfill]
    Done --> Reauth[Reauth bei Token-Fehler]
```

### 4.3 Maskenbeschreibung

| ID | Anforderung | Priorität |
|---|---|---|
| UI-4.3.1 | Alle Felder mit Übersetzungen (de, fr, it, en) und Beschreibungstexten; Rechtsbezug als Hilfetext (z. B. Art. 13 EnV zur Leistung). | Must |
| UI-4.3.2 | Schritt «Abrechnung» zeigt die berechnete Minimalvergütung als Hinweistext vor dem Override-Feld. | Must |
| UI-4.3.3 | Validierung beim Absenden mit feldbezogenen Fehlern. | Must |
| UI-4.3.4 | Gültigkeitsdatum im Options Flow mit Default «heute». | Must |
| UI-4.3.5 | Entitäten mit Übersetzungen, Icons über icon-translations, Diagnose-Entitäten mit entity_category diagnostic. | Must |

### 4.4 Barrierefreiheit

| ID | Anforderung | Priorität |
|---|---|---|
| UI-4.4.1 | Ausschliesslich Standard-Selektoren von HA; keine eigenen Frontend-Komponenten. | Must |

---

## 5. Nicht-funktionale Anforderungen (Non-Functional Requirements)

### 5.1 Performance

| ID | Requirement | Target | Measurement Method |
|---|---|---|---|
| NFR-5.1.1 | Backfill eines Quartals | ≤ 30 s auf Raspberry Pi 4 | Benchmark-Test |
| NFR-5.1.2 | Backfill eines Jahres | ≤ 2 min, Event Loop nie > 100 ms blockiert | Benchmark, HA-Loop-Debug |
| NFR-5.1.3 | Netzlast | ≤ 10 Abrufe pro Tag pro Quelle im Normalbetrieb | Zähler in Diagnostics |
| NFR-5.1.4 | Speicher | ≤ 5 MB persistenter Cache für 5 Jahre | Messung |

### 5.2 Sicherheit (Security)

| ID | Requirement | Priority |
|---|---|---|
| NFR-5.2.1 | ENTSO-E-Token nie loggen; in Diagnostics schwärzen. | Must |
| NFR-5.2.2 | Nur HTTPS; Session von HA (inject-websession). | Must |
| NFR-5.2.3 | Eingaben aus Quellen werden validiert (Plausibilität, Typen) bevor sie persistiert werden. | Must |

### 5.3 Zuverlässigkeit und Genauigkeit (Reliability)

| ID | Requirement | Target |
|---|---|---|
| NFR-5.3.1 | Rechengenauigkeit Backfill Q2/2026 gegen Referenzformel Σ(E_h × max(RMP_Q2, Min)) | Abweichung ≤ 0.01 CHF |
| NFR-5.3.2 | Interne Rechnung mit Dezimalarithmetik, Rundung nur bei Anzeige | 0 Rundungsfehler über 1 Jahr > 0.001 CHF |
| NFR-5.3.3 | Retry mit exponentiellem Backoff bei Quellenfehlern | 5 min bis 6 h |
| NFR-5.3.4 | Kein halb geschriebener oder doppelt angewendeter Backfill nach Neustart | 0 Fälle in Unterbrechungstests |

### 5.4 Skalierbarkeit (Scalability)

- Mehrere Config Entries (mehrere Anlagen) parallel; RMP- und Spotdaten werden zwischen Einträgen geteilt.

### 5.5 Wartbarkeit und Qualität

- Quality Scale Gold (Mapping in Anhang B); Ziel zusätzlich Platinum-Regeln async-dependency, inject-websession, strict-typing.
- Testabdeckung ≥ 95 % Integration, ≥ 95 % Library; Tests für Config Flow 100 %.
- Rechtsregeln als datengetriebene Tabelle mit Rechtsgrundlage; Unit-Tests je Regel und je Grenzfall.
- Library ohne HA-Abhängigkeit, eigene Versionierung, PyPI.
- CI: hassfest, HACS-Action, pytest, mypy strict, ruff.

---

## 6. Systemverhalten und Fehlerbehandlung (System Behavior & Error Handling)

### 6.1 Zustandsdiagramme

Preisstatus je Quartal:

```mermaid
stateDiagram-v2
    [*] --> Provisorisch : Quartal beginnt
    Provisorisch --> Final : RMP publiziert
    Provisorisch --> FinalManuell : RMP manuell gesetzt
    FinalManuell --> Final : offizieller Wert publiziert
    Final --> Korrigiert : RMP-Wert geändert
    Korrigiert --> Final : Nachrechnung abgeschlossen
```

Backfill-Job:

```mermaid
stateDiagram-v2
    [*] --> Wartend
    Wartend --> Berechnet : Daten gelesen, Summen neu gebildet
    Berechnet --> Geschrieben : Import in einer Transaktion
    Geschrieben --> Abgeschlossen : Prüfung erfolgreich
    Berechnet --> Wartend : Neustart
    Geschrieben --> Abgeschlossen : Neustart, Prüfung zeigt neuen Stand
    Geschrieben --> Wartend : Prüfung zeigt alten Stand
    Berechnet --> Fehlgeschlagen : Daten- oder Recorderfehler
    Fehlgeschlagen --> Wartend : Retry
```

### 6.2 Fehlermatrix

| Code | Bedingung | Meldung an Benutzer | Systemreaktion | Schwere |
|---|---|---|---|---|
| SRC_001 | RMP-Quelle nicht erreichbar | Keine (Log einmalig); nach 7 Tagen Repair Issue «RMP-Quelle seit 7 Tagen nicht erreichbar» | Cache weiterverwenden, Backoff | Warning |
| SRC_002 | RMP-Format geändert | Repair Issue «Format der RMP-Quelle geändert – Update der Integration nötig» | Cache unverändert, Parser-Rohdaten in Diagnostics | Error |
| SRC_003 | RMP-Wert korrigiert | Logbuch «RMP Q geändert von X auf Y» | Auto-Korrektur | Info |
| SRC_004 | ENTSO-E 401/403 | Reauth-Benachrichtigung | Fallback Energy-Charts | Warning |
| SRC_005 | Keine Spotpreise aus beiden Quellen | Sensor unavailable | Stunden ausstehend, Nachholung | Warning |
| SRC_006 | SNB-Kurs fehlt | Keine | Letzter Kurs provisorisch, später korrigiert | Info |
| DAT_001 | Energie-Entität fehlt oder Einheit ungültig | Repair Issue | Fortschreibung pausiert | Error |
| DAT_002 | Lücken in Energie-Statistik | Warnung im Backfill-Ergebnis | 0 kWh, Lücke protokolliert | Info |
| DAT_003 | Negativer Energie-Stundenwert (Zählertausch nicht erkannt) | Warnung im Ergebnis | Stunde mit 0 kWh, protokolliert | Warning |
| JOB_001 | Backfill läuft bereits | «Backfill läuft bereits» (Action-Fehler) | Ablehnung | Warning |
| JOB_002 | Ungültiger Zeitraum | «Zeitraum ungültig» | Ablehnung | Warning |
| JOB_003 | Recorder nicht bereit | «Recorder nicht bereit» | Retry nach 60 s | Warning |
| LAW_001 | Neue Anlage ab 2027 ohne iMS | Repair Issue mit Hinweis ABW-3 | R2027-SPOT | Info |
| LAW_002 | Nach 2027 ohne iMS | Repair Issue ABW-11 | R2027-SPOT | Info |

### 6.3 Grenzfälle

| Szenario | Erwartetes Verhalten |
|---|---|
| Quartal noch nicht publiziert | Provisorischer Preis, Status provisorisch (FR-3.2.5). |
| Quelle nicht erreichbar | SRC_001; keine Datenverluste, Nachrechnung nach Wiederherstellung. |
| Format geändert | SRC_002; manueller RMP als Notweg (FR-3.6.3). |
| Nachträgliche RMP-Korrektur | SRC_003; Nachrechnung des Quartals (FR-3.5.2). |
| Negative Spotpreise | Default: Vergütung der Stunde negativ (Spotanteil); Option Begrenzung auf 0 (ABW-5). Differenzbetrag unberührt. |
| Zeitraum über Quartalsgrenzen | Je Stunde Zuordnung zum Quartal in Europe/Zurich; Ergebnis je Quartal aufgeschlüsselt. |
| Zeitraum über Jahresgrenze 2026/27 | Regelwechsel 1.1.2027 00:00 lokal (UC-3.2.4). |
| Sommerzeit Ende März | Tag mit 23 Stunden; Q1 hat 2159 Stunden; keine fehlende oder doppelte Stunde, da intern in UTC gerechnet. |
| Winterzeit Ende Oktober | Tag mit 25 Stunden; beide Stunden 02:00–03:00 lokal werden getrennt verbucht; SNB-Kurs nach lokalem Kalendertag. |
| Lücken in der Energie-Statistik | DAT_002. |
| Zählertausch | Recorder führt die Summe über Resets hinweg; die Integration verwendet die Differenz der Summen je Stunde, daher kein Sprung. Negative Differenzen: DAT_003. |
| Änderung der Anlagendaten innerhalb eines Zeitraums | Anlagendaten-Historie; Minimum je Stunde nach dem dann gültigen Stand (FR-3.1.4). |
| Neustart während Backfill | FR-3.5.3. |
| Recorder-Purge der Energie-Statistik | Langzeitstatistik wird standardmässig nicht gelöscht; falls doch, Stunden ohne Daten bleiben unverändert und werden gemeldet. |
| Benutzer löscht die Vergütungsstatistik | Nächste Fortschreibung erkennt fehlende Statistik und bietet vollständigen Backfill an. |
| Entfernen des Config Entry | Statistik bleibt erhalten, wenn das Energy Dashboard sie verwendet (Historie sichtbar, keine neuen Stunden); sonst wird sie gelöscht. Cache wird immer gelöscht. |
| Mehrere Einträge auf dieselbe Energie-Entität | Abgelehnt (BR-3.1.1c). |

### 6.4 Kritischer Ablauf: Berechnung einer Stunde

```mermaid
flowchart TD
    A[Stunde h abgeschlossen] --> B{Modus}
    B -->|Eigener Tarif| C[Preis aus Wert oder Preis-Entität]
    B -->|Gesetzlich| D{Regel für h}
    D -->|R2026 oder R2027-TRANS| E{RMP Quartal publiziert?}
    E -->|Ja| F[max RMP, Min - final]
    E -->|Nein| G[Provisorischer Preis]
    D -->|R2027-SPOT| H{Spot und Kurs vorhanden?}
    H -->|Nein| I[Stunde ausstehend]
    H -->|Ja| J[Spot x Kurs]
    J --> K{RMP Quartal publiziert?}
    K -->|Ja| L[plus max 0, Min - RMP]
    K -->|Nein| M[plus provisorischer Differenzbetrag]
    C --> N[Energie h x Preis]
    F --> N
    G --> N
    L --> N
    M --> N
    N --> O[Zuschlag und MWST optional]
    O --> P[Statistik schreiben]
```

---

## 7. Freigabe (Approval & Sign-Off)

### 7.1 Offene Fragen zur Freigabe

| ID | Frage | Vorschlag |
|---|---|---|
| OQ-1 | RMP-Datenquelle. | Erledigt: Quartals-CSV des BFE verifiziert (A-2, A-3). |
| OQ-2 | Dashboard-Vergütung als externe Statistik statt als Entität (Kapitel 2.8). | Entschieden: externe Statistik plus Anzeige-Sensor. |
| OQ-3 | Negative Spotpreise. | Entschieden: Default unverändert (Gesetzeswortlaut), Option «auf 0 begrenzen». |
| OQ-4 | Ende der Übergangsregel Art. 80c EnV bei iMS-Installation 2027. | Entschieden: taggenau ab Installationsdatum (im Options Flow änderbar). |
| OQ-5 | Ab 2028 ohne iMS. | Entschieden: R2027-SPOT plus Repair Issue. |
| OQ-6 | Gesetzliche Modi. | Entschieden: ein Modus «Gesetzlich» mit automatischer Regelwahl plus Expertenoption zur Erzwingung. |
| OQ-7 | Provisorischer Differenzbetrag im Spot-Modell. | Entschieden: Schätzung als Default, abschaltbar (BR-3.2.3b). |
| OQ-8 | Veröffentlichung. | Entschieden: MIT, zwei Repositories (Library PyPI, Integration HACS); Name/Domain `ch_feedin_compensation` für beide. Offen: GitHub-Konto (für codeowners und URLs). |
| OQ-9 | Minimale HA-Version. | Entschieden: 2026.7. |

### 7.2 Sign-Off

| Name | Rolle | Datum | Status |
|---|---|---|---|
| Auftraggeber | Product Owner | offen | Pending |
| Claude | Autor / Umsetzung | 2026-12-07 | Pending |

### 7.3 Revisionshistorie

| Version | Datum | Autor | Änderungen |
|---|---|---|---|
| 0.1 | 2026-12-07 | Claude | Erstentwurf inkl. Rechtsverifikation und Core-Code-Verifikation |
| 0.2 | 2026-12-07 | Claude | Mindestversion HA 2026.7; Backfill-Verfahren (Anhang E); OQ-1 präzisiert |
| 0.4 | 2026-12-07 | Claude | Entscheide OQ-2 bis OQ-8 und Name eingearbeitet |
| 0.5 | 2026-12-07 | Claude | An Umsetzung angeglichen: FX-Quelle SNB-RSS + EZB-Fallback, Schätzung täglich, RMP-Abruffenster, Vergütungs-Sensor ohne state_class |
| 0.6 | 2026-12-07 | Claude | Wechselkurse: Quellen, Lücken und Abweichung SNB/EZB dokumentiert (BR-3.3.4a–d) |
| 0.7 | 2026-12-07 | Claude | Demo-Modus, Startdatum und bisherige Statistik (FR-3.5.4); Statistik bleibt beim Entfernen erhalten, wenn das Energy Dashboard sie verwendet |
| 0.3 | 2026-12-07 | Claude | RMP-Quelle verifiziert; Backfill auf Neuschreiben bis zur Gegenwart umgestellt (nur Import-Funktion des Recorders); reale Werte in Anhang D |

---

## 8. Anhänge (Appendices)

### Anhang A: Regeltabelle

| Regel-ID | Gültig | Bedingung | Vergütung pro kWh | Rechtsgrundlage |
|---|---|---|---|---|
| R2026 | 1.1.2026–31.12.2026 | alle | max(RMP_Q, Min) | Art. 15 Abs. 1bis EnG (2026); Art. 12 Abs. 1, 1bis EnV (2026); Art. 15 Abs. 1, 3 EnFV |
| R2027-TRANS | 1.1.2027–31.12.2027 | Inbetriebnahme vor 1.1.2027 und (kein iMS oder vor iMS-Datum) | max(RMP_Q, Min) | Art. 80c EnV (2027) |
| R2027-SPOT | ab 1.1.2027 | sonst | Spot_CHF + max(0, Min − RMP_Q) | Art. 15 Abs. 1bis EnG (2027); Art. 12 Abs. 1, 2, Art. 12a EnV (2027) |
| CUSTOM-FIXED | immer | Modus fix | Tarif | Art. 15 Abs. 1 EnG (Einigung) |
| CUSTOM-ENTITY | immer | Modus Entität | Preis der Entität | Art. 15 Abs. 1 EnG (Einigung) |

### Anhang B: Quality Scale Gold – Abbildung

| Stufe | Regel | Umsetzung / Begründung |
|---|---|---|
| Bronze | config-flow, test-before-configure, test-before-setup, unique-config-entry | FR-3.1.1 |
| Bronze | runtime-data, entity-unique-id, has-entity-name, entity-event-setup, appropriate-polling, common-modules, dependency-transparency | Architektur 2.9 |
| Bronze | action-setup, docs-actions | Actions in async_setup registriert, FR-3.6 |
| Bronze | brands, docs-high-level-description, docs-installation-instructions, docs-removal-instructions | README/Doku |
| Bronze | docs-conditions, docs-triggers | exempt: keine Conditions/Trigger |
| Silver | action-exceptions, config-entry-unloading, entity-unavailable, log-when-unavailable, parallel-updates, test-coverage, integration-owner | FR-3.6, FR-3.4.1, NFR-5.5 |
| Silver | reauthentication-flow | ENTSO-E-Token (FR-3.3.2) |
| Silver | docs-configuration-parameters, docs-installation-parameters | Doku |
| Gold | devices | ein Dienst-Gerät pro Eintrag |
| Gold | diagnostics, repair-issues | FR-3.8.1 |
| Gold | entity-category, entity-device-class, entity-disabled-by-default, entity-translations, icon-translations, exception-translations | FR-3.4, UI-4.3.5 |
| Gold | reconfiguration-flow | 4.1 |
| Gold | docs-data-update, docs-examples, docs-known-limitations, docs-supported-devices, docs-supported-functions, docs-troubleshooting, docs-use-cases | Doku |
| Gold | discovery, discovery-update-info | exempt: Dienst ohne auffindbares Gerät |
| Gold | dynamic-devices, stale-devices | exempt: genau ein statisches Dienst-Gerät pro Eintrag |
| Platinum | async-dependency, inject-websession, strict-typing | angestrebt |

### Anhang C: Namensvorschläge

| Name | Domain | Bewertung |
|---|---|---|
| Swiss Feed-in Compensation | `ch_feedin_compensation` | Deckt sich mit dem HA-Begriff «Compensation» im Energy Dashboard und dem Gesetzesbegriff «Vergütung»; neutral gegenüber RMP- und Spotmodell. |
| Schweizer Einspeisevergütung | `ch_feedin_tariff` | Arbeitstitel; «tariff» suggeriert einen fixen Tarif, was ab 2027 (Spot) nicht mehr zutrifft. |
| Swiss Reference Market Price | `ch_reference_market_price` | Präzise für 2026, aber zu eng: ab 2027 ist der RMP nur noch Basis des Differenzbetrags. |

Entscheid: **Swiss Feed-in Compensation / `ch_feedin_compensation`** (Integration und Library). Begründung: Der Name beschreibt das Ergebnis (Vergütung in CHF) statt des Preismodells, bleibt bei Rechtsänderungen gültig, entspricht dem Feld, in das die Statistik im Energy Dashboard eingetragen wird, und ist international verständlich (HACS). Client-Library: PyPI-Paket `ch-feedin-compensation`, Python-Modul `ch_feedin_compensation`; Integration unter `custom_components/ch_feedin_compensation`.

### Anhang D: Rechenbeispiel zum Erfolgskriterium (reale RMP, hypothetische Energie)

Anlage PV 10 kWp, Min 6.00 Rp./kWh. RMP PV laut BFE: 2026-Q2 38.96 CHF/MWh (3.896 Rp./kWh), 2026-Q3 85.40 CHF/MWh (8.540 Rp./kWh).

- Q2/2026, 1500 kWh: max(3.896, 6.00) = 6.00 Rp. → 90.00 CHF. Der provisorische Wert (Minimum) war bereits korrekt; Korrektur 0.00 CHF.
- Q3/2026, 1400 kWh: provisorisch 1400 × 0.06 = 84.00 CHF; final max(8.54, 6.00) = 8.54 Rp. → 119.56 CHF; Korrektur +35.56 CHF.

Erfolgskriterium: Das Dashboard zeigt für jedes Quartal Σ(E_h × max(RMP_Q, Min)) mit höchstens 0.01 CHF Abweichung.

### Anhang E: Backfill-Verfahren

**Grundlage im HA-Core (verifiziert, Stand 2026-12)**
- Externe Statistiken («domain:objekt») werden mit der öffentlichen Recorder-Funktion für externe Statistiken geschrieben. Ein Aufruf ist ein Auftrag in der Recorder-Warteschlange und läuft in einer Datenbank-Transaktion. Zeilen mit gleicher Startstunde werden ersetzt, fehlende eingefügt (Upsert).
- Dasselbe Muster nutzen Core-Integrationen, die Verbrauch und Kosten nachträglich liefern: Opower (inkl. eigener Vergütungsstatistik «energy_compensation»), Tibber, Elvia, Mill, Suez Water, ista EcoTrend, Kitchen Sink (Demo). Sie schreiben jeweils ab einem Zeitpunkt in der Vergangenheit bis zur Gegenwart neu und führen die Summe ab der letzten unveränderten Zeile fort.
- Die Recorder-Funktion zur Summenverschiebung («adjust») existiert, wird aber von keiner Core-Integration verwendet (nur vom Entwicklerwerkzeug). Sie wird deshalb **nicht** verwendet.

**Datenmodell der Vergütungsstatistik**
- Eine Zeile pro Stunde (UTC, volle Stunde), Einheit CHF, nur Summe (kein Mittelwert).
- state = Vergütung genau dieser Stunde (c_h); sum = kumulierte Vergütung (S_h).
- Invariante: S_h = S_(h−1) + c_h. Das Energy Dashboard verwendet die Differenzen von sum.
- Zusätzlich führt die Integration einen eigenen Speicher je Stunde mit Energie, Regel-ID, Preisstatus (provisorisch/final) und Preis. Er dient als Prüfspur und zur Erkennung betroffener Stunden.

**Verfahren: Neuschreiben ab a bis zur Gegenwart**
Ein Backfill für [a, b) schreibt alle Zeilen ab a bis zur letzten geschriebenen Stunde neu:
1. Sperre: Fortschreibung und andere Jobs dieses Eintrags pausieren.
2. Ankerwert lesen: S_(a−1) aus der Zeile vor a (fehlt sie: 0).
3. Für Stunden in [a, b): c_h aus Energie-Statistik der Einspeise-Entität (Summen-Differenz, robust gegen Zählertausch) und den Preisdaten nach der damals gültigen Regel neu berechnen.
4. Für Stunden ab b: c_h unverändert aus der Spalte state übernehmen.
5. Summen fortlaufend ab S_(a−1) neu bilden.
6. Ergebnis: alte Summe im Zeitraum = S_(b−1) − S_(a−1) alt, neue Summe = Σ c_h neu in [a, b), Differenz. Bei Dry-Run endet der Ablauf hier.
7. Alle Zeilen ab a in **einem** Aufruf schreiben (eine Transaktion: alles oder nichts).
8. Prüfen: letzte Zeile zurücklesen und mit der erwarteten Endsumme vergleichen; Info-Sensoren, Logbuch, Speicher aktualisieren; Sperre lösen.

Datenmenge: ein Jahr sind rund 8760 Zeilen; ein Neuschreiben von zwei Jahren liegt im Bereich, den Opower und Tibber regelmässig schreiben.

**Warum zuverlässig**
- Nur eine Recorder-Operation (Upsert) mit absoluten Werten: Wiederholen ergibt dasselbe Ergebnis (idempotent).
- Eine Transaktion pro Backfill: Ein Absturz hinterlässt entweder den alten oder den neuen Stand, nie einen halben.
- Neustart vor dem Schreiben: Job wird aus dem Journal neu gestartet. Neustart nach dem Schreiben: die Prüfung in Schritt 8 stellt fest, dass der neue Stand bereits gilt.
- Selbstheilung: Beim Start und täglich prüft die Integration die Invariante über die letzten 400 Tage. Eine Verletzung (z. B. manuelle Änderung im Entwicklerwerkzeug) löst ein Neuschreiben ab der ersten fehlerhaften Stunde aus.
- Gelöschte Statistik (z. B. über «Statistik reparieren»): wird erkannt und vollständig neu aufgebaut, soweit Energie-Statistik vorhanden.

**Bekannte Grenzen**
- Der Import ist asynchron; die Prüfung in Schritt 8 erfolgt nach Abarbeitung der Recorder-Warteschlange.
- Ist die Langzeitstatistik der Einspeise-Entität für alte Zeiträume gelöscht oder geändert, kann nur der Teil mit vorhandenen Daten neu berechnet werden; übrige Stunden behalten ihren Wert (Warnung im Ergebnis).
- Stunden ohne Recorder-Statistik der Energie (HA ausgeschaltet über die Stundengrenze) zählen mit 0 kWh in der betroffenen Stunde; die Energie erscheint in der nächsten kompilierten Stunde, die Summe bleibt korrekt.

**Laufende Fortschreibung**
Ist ein Backfill ab der letzten geschriebenen Stunde bis zur letzten kompilierten Stunde; Schritt 4 entfällt.

**Auslöser und Zeiträume**

| Auslöser | Neu berechneter Zeitraum [a, b) |
|---|---|
| RMP-Quartal neu publiziert oder korrigiert | ganzes Quartal (Europe/Zurich) |
| SNB-Kurs oder Spotpreis verspätet bzw. korrigiert | betroffene Stunden bzw. Tage |
| Konfigurationsänderung mit Wirkung in der Vergangenheit | ab Gültigkeitsdatum bis jetzt, nach Bestätigung im Repair Flow |
| Manuelle Action | vom Benutzer gewählt |
| Ersteinrichtung | ab gewähltem Datum bis jetzt |

```mermaid
sequenceDiagram
    participant J as Backfill-Engine
    participant S as Journal
    participant Q as Recorder-Warteschlange
    participant DB as Statistik-DB
    J->>DB: Anker S(a-1), Energie a bis b, state ab b lesen
    J->>J: c_h neu in a bis b, Summen ab a neu bilden
    J->>S: Job berechnet, alte und neue Summe
    J->>Q: Alle Zeilen ab a importieren (eine Transaktion)
    Q->>DB: Upsert
    J->>DB: Letzte Zeile prüfen
    J->>S: Job abgeschlossen
```

**Zahlenbeispiel (Q3/2026, reale RMP, hypothetische Energie)**
Vorher: S am 30.6. 23:00 = 130.00 CHF, S am 30.9. 23:00 = 214.00 CHF (Q3 provisorisch 84.00 CHF bei 1400 kWh), S am 6.12. 23:00 = 260.00 CHF. Nach Publikation (8.54 Rp.): Q3 neu 119.56 CHF, Differenz +35.56 CHF. Neu: S am 30.9. 23:00 = 249.56 CHF, S am 6.12. 23:00 = 295.56 CHF; die Stundenwerte ab 1.10. sind unverändert.
