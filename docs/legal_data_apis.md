# Official legal-data APIs for EU and member-state law

Checked live on **2026-11-24** with scripted requests (status code and a sample response for each).
"Works" means an anonymous request returned real data. Re-check before relying on any endpoint for the frozen benchmark.

## Principle: spend tokens only on what the model must read

Downloading is free; **tokens are spent only on text placed in the prompt**. So:

1. **Ask metadata questions with metadata APIs** (SPARQL / JSON, usually < 2 KB):
   in force?, which consolidated version on date X?, which national acts transpose directive Y?, which CJEU
   judgments interpret article Z? Answer these deterministically and pass the *answer* (a few lines) to the model.
2. **Fetch structured text (XML / Akoma Ntoso / Formex / JSON) and cut it locally** to the article, section or
   judgment paragraphs needed. Send only those fragments, with their identifiers (ELI / ECLI / CELEX / article no.).
3. For judgments, send the **operative part** ("On those grounds, the Court hereby rules") plus the specific
   paragraphs that matter, not the whole judgment.
4. Cache every download by content hash and record it in `ingest/sources.yaml` so the corpus snapshot stays reproducible.

## EU level

| Source | Endpoint | Format | Access | Status | Use for |
|---|---|---|---|---|---|
| **CELLAR SPARQL** (Publications Office) | `https://publications.europa.eu/webapi/rdf/sparql` | SPARQL → JSON/CSV | Open, no key | **Works** | In-force status, dates, consolidated versions, **national transposition measures**, **judgments interpreting an article** |
| **CELLAR REST** (content negotiation) | `https://publications.europa.eu/resource/celex/{CELEX}` with `Accept: application/xhtml+xml` (text) or `application/xml;notice=branch` (metadata notice) and `Accept-Language: eng` | XHTML, XML notice, Formex | Open | **Works** (used by `ingest/fetch.py`) | Full text of acts and CJEU judgments, incl. consolidated texts (`0YYYYLNNNN-YYYYMMDD`) |
| EUR-Lex web service | `https://eur-lex.europa.eu/EURLexWebService?wsdl` | SOAP | Free registration (EUR-Lex account + web-service request) | WSDL reachable | Expert-search queries; not needed if SPARQL is enough |
| eur-lex.europa.eu HTML | `https://eur-lex.europa.eu/legal-content/...` | HTML | Bot challenge (HTTP 202, empty) | **Blocked for scripts** | Human-facing links only |
| ELI resolver | `http://data.europa.eu/eli/...` | HTML redirect | Same bot challenge | Blocked for scripts | Citation identifiers only |
| EU Funding & Tenders search | `https://api.tech.ec.europa.eu/search-api/prod/rest/search?apiKey=SEDIA` (POST) | JSON | Public key `SEDIA` | **Works** | EU grant calls (grants/incentives topic) |
| CURIA | — | — | No public API found | — | Use CELLAR: CJEU judgments are sector 6 CELEX (`6YYYYCJNNNN`) |

### Tested SPARQL queries (copy into the connector)

```sparql
# 1. Is an act in force, and its date?   (~470 bytes)
PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT ?date ?force WHERE {
  ?w cdm:resource_legal_id_celex "32019L2121"^^<http://www.w3.org/2001/XMLSchema#string> .
  OPTIONAL { ?w cdm:work_date_document ?date } OPTIONAL { ?w cdm:resource_legal_in-force ?force } }

# 2. Latest consolidated versions   -> 02017L1132-20220812 is the current one (not the 2017 original we fetched)
SELECT DISTINCT ?celex WHERE { ?w cdm:resource_legal_id_celex ?celex .
  FILTER(STRSTARTS(STR(?celex),"02017L1132-")) } ORDER BY DESC(?celex) LIMIT 5

# 3. National transposition measures of a directive in CZ / SK   (CELEX 7 + directive + ISO3)
SELECT ?celex ?title WHERE { ?w cdm:resource_legal_id_celex ?celex .
  FILTER(STRSTARTS(STR(?celex),"72019L2121CZE") || STRSTARTS(STR(?celex),"72019L2121SVK"))
  OPTIONAL { ?e cdm:expression_belongs_to_work ?w . ?e cdm:expression_title ?title } }

# 4. CJEU judgments interpreting an article (Art. 54 TFEU = 12008E054), newest first, with ECLI
SELECT DISTINCT ?celex ?ecli ?date WHERE {
  ?art cdm:resource_legal_id_celex "12008E054"^^<http://www.w3.org/2001/XMLSchema#string> .
  ?j cdm:case-law_interpretes_resource_legal ?art ; cdm:resource_legal_id_celex ?celex ; cdm:work_date_document ?date .
  OPTIONAL { ?j cdm:case-law_ecli ?ecli } FILTER(STRSTARTS(STR(?celex),"6")) } ORDER BY DESC(?date) LIMIT 8
```

Caveat for query 3: member states notify broadly, so the list includes related acts (e.g. the Czech Labour Code
for 2019/2121). It shows which acts were *notified*, not that each provision is transposed correctly.

## Pilot member states

| State | Source | Endpoint | Format | Access | Status |
|---|---|---|---|---|---|
| **CZ** | e-Sbírka REST API (official) | `https://api.e-sbirka.gov.cz` (OpenAPI 3.0 spec on e-sbirka.gov.cz/restful-api) | JSON | **Registration required** (form to the Ministry of the Interior data box, ≤ 10 working days) | Documented; not tested (needs registration) |
| CZ | e-Sbírka open data | `https://opendata.eselpoint.cz/datove-sady-esbirka/` (e.g. `001PravniAktZneni.json.gz`) | JSON / JSON-LD bulk, SPARQL | Open | **Works** (bulk) |
| CZ | e-Sbírka web cache (undocumented) | `https://www.e-sbirka.cz/sbr-cache/dokumenty-sbirky/%2Fsb%2F2012%2F90` | JSON | Open | Works, but undocumented: use only for quick checks |
| CZ | ARES (business register) | `https://ares.gov.cz/ekonomicke-subjekty-v-be/rest/ekonomicke-subjekty/{IČO}` | JSON | Open | **Works** |
| **SK** | Slov-Lex | `https://www.slov-lex.sk/...` | JavaScript app | No API or open-data dump found | **Manual download** |
| SK | RPO (register of legal persons) | `https://api.statistics.sk/rpo/v1/search?identifier={IČO}` | JSON | Open | **Works** |
| **DE** | NeuRIS (Rechtsinformationen des Bundes, test phase) | `https://testphase.rechtsinformationen.bund.de/v1/legislation?searchTerm=...`, docs at `docs.rechtsinformationen.bund.de` | JSON-LD, ELI identifiers, LegalDocML | Open | **Works** (beta; dataset not yet complete) |
| DE | gesetze-im-internet.de | `https://www.gesetze-im-internet.de/gii-toc.xml` (6,150 laws), per law `/{abbr}/xml.zip` (GmbHG: 97 KB) | XML | Open | **Works** |
| DE | rechtsprechung-im-internet.de | `https://www.rechtsprechung-im-internet.de/rii-toc.xml` (85,117 federal court decisions) | XML | Open | **Works** |
| **IE** | Irish Statute Book (eISB) | `https://www.irishstatutebook.ie/eli/{year}/act/{no}/enacted/en/xml`; **section-level** `/eli/2014/act/38/section/17/enacted/en/html` | XML, HTML | Open | **Works** (as enacted) |
| IE | Law Reform Commission revised acts | `https://revisedacts.lawreform.ie/eli/{year}/act/{no}/revised/en/html` | HTML | Open | **Works** (use this for current text) |
| **EE** | Riigi Teataja public API | `https://www.riigiteataja.ee/public-api/api/v1/akt/{id}` (JSON metadata), `.../akt/{id}/blob-html` (text) | JSON, HTML | Open | **Works** |
| EE | Riigi Teataja open data | `https://www.riigiteataja.ee/avaandmed/ERT/` | Bulk files | Open | Works |
| EE | e-Business Register | `avaandmed.ariregister.rik.ee` | XML/JSON | Bulk open; XML services need an agreement | Documented, not tested |
| **NL** | BWB repository (official legislation) | `https://repository.officiele-overheidspublicaties.nl/bwb/BWBR0003045/` | XML manifest + versions | Open | **Works** |
| NL | SRU search (KOOP) | `https://zoekservice.overheid.nl/sru/Search?operation=searchRetrieve&version=2.0&x-connection=BWB&query=...` | SRU XML | Open | **Works** |
| NL | Rechtspraak open data | `https://data.rechtspraak.nl/uitspraken/zoeken?...` and `/uitspraken/content?id={ECLI}` | Atom / XML | Open | **Works** (4,951 company-law decisions) |

## Other member states (for the 27-state architecture)

| State | Source | Endpoint | Access | Status |
|---|---|---|---|---|
| AT | RIS OGD API | `https://data.bka.gv.at/ris/api/v2.6/Bundesrecht?Applikation=BrKons&Suchworte=...` | Open | **Works** |
| ES | BOE open data | `https://www.boe.es/datosabiertos/api/legislacion-consolidada?...` | Open | **Works** |
| PL | Sejm ELI API | `https://api.sejm.gov.pl/eli/acts/DU/{year}/{pos}` | Open | **Works** |
| DK | Retsinformation API | `https://api.retsinformation.dk/v1/Documents?date=YYYY-MM-DD` | Open | **Works** (change feed) |
| LU | Legilux SPARQL | `https://data.legilux.public.lu/sparqlendpoint` | Open | **Works** |
| FI | Finlex open data (Akoma Ntoso) | `https://opendata.finlex.fi/finlex/avoindata/v1` (OpenAPI) | Open, CC BY 4.0 | Reachable; endpoint paths still to confirm |
| FR | Légifrance / Judilibre via PISTE | `https://api.piste.gouv.fr/dila/legifrance/...` | OAuth client registration | Needs registration |
| IT | Normattiva open data | `https://dati.normattiva.it/` | Open portal | Reachable; API not checked |

## Recommended connector plan (smallest token footprint)

1. `eu_sparql.py`: queries 1–4 above, cached → facts like "2019/2121 in force; CZ notified Act 90/2012 and Act 125/2008; Polbud interprets Art. 49/54 TFEU".
2. `eu_cellar.py`: fetch the **current consolidated** XHTML/Formex, split by article locally, send only matching articles.
3. National connectors in priority order: DE (NeuRIS / gii XML), NL (BWB + Rechtspraak), IE (eISB section-level + revised acts), EE (Riigi Teataja API), CZ (e-Sbírka API after registration; open-data bulk meanwhile), SK (manual).
4. Pass the model a short **facts block** (from step 1) plus a few article-level excerpts. Today's RAG prompt was 3,466 tokens; most of it can be replaced with exact fragments.

**Action needed now:** register for the e-Sbírka REST API (up to 10 working days) — form linked from `e-sbirka.gov.cz/restful-api`.
