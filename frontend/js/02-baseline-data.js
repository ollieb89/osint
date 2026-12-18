    // 2. VERIFIED BASELINE DATA (CHECK #2 — 17 DEC 2026)
    // =========================================================================
    const BASELINE_FEED = [
      {
        title: 'Min. Van Weel verwerpt Adebayor-ruilvoorstel als "gelegenheidsexcuus" en bevestigt serieuze tips (€ 2 mln)',
        source: 'NOS / Omroep Brabant (17 dec 2026)',
        admiralty: 'A1',
        pillar: 'Justitie & Sancties',
        summary: 'Minister Van Weel wees het ruilvoorstel van president Bio af omdat Adebayor politiek vluchteling is en niet veroordeeld. Meerdere tips uit NL en Sierra Leone worden actief onderzocht.'
      },
      {
        title: 'Criminal Court "C" (Monrovia) wijst severance motion Jewel Howard-Taylor af in $317m Duazon-zaak',
        source: 'Liberian Investigator / Court "C" (16 dec 2026)',
        admiralty: 'B2',
        pillar: 'Justitie / Liberia',
        summary: 'Rechter Ousman F. Feika oordeelde dat het gezamenlijke proces tegen alle 20 verdachten (o.a. Howard-Taylor en Nikola Ivancic) doorgaat.'
      },
      {
        title: 'Tema Port (Ghana): 2,75 ton cocaïne in gari-zakken onderschept; 4 Nederlanders & 1 Sierra Leoner aangehouden',
        source: 'GhanaCrimes / NACOC (28 nov / 1 dec 2026)',
        admiralty: 'B2',
        pillar: 'Regionale Hub Ghana',
        summary: 'NACOC en BNI onderschepten 2,75 ton ($412,5 mln) bestemd voor het VK na 1 week observatie. Totaal 6 aanhoudingen (4 NL, 1 SL, 1 GH expediteur).'
      },
      {
        title: 'Pres. Bio bij 70e ECOWAS-top Abuja (13 dec) & verkiezingsuitstel Guinee-Bissau (gen. Horta Inta-A)',
        source: 'ECOWAS Communiqué / State House SL (13 dec 2026)',
        admiralty: 'A1',
        pillar: 'Diplomatiek & Regio',
        summary: 'Geen nieuwe reis- of beeldsporen rond Agnes Bio of Leijdekkers buiten SL. ECOWAS verlengde stabilisatiemissie ESSMGB in Guinee-Bissau tot 22 mei 2027.'
      }
    ];

    const TEMA_CASES = [
      {
        id: 'ZAAK1',
        group: 'ZAAK1',
        caseTitle: 'Zaak 1 — Tema "Gari-zakken" #1 (6 aug 2026)',
        volume: 'Cocaïne t.w.v. $6,928 mln in zakken gari',
        destination: 'Export via Tema Port',
        admiralty: 'B2',
        entities: [
          {
            name: 'Gilano Owin (31, NL)',
            role: 'Nederlandse verdachte',
            court: 'Tema Regional Police Command',
            details: 'Aangehouden op 6 augustus 2026 met cocaïne verstopt in exportzakken gari.',
            dork: '"Gilano Owin" Ghana cocaine'
          }
        ]
      },
      {
        id: 'HIGHCOURT',
        group: 'HIGHCOURT',
        caseTitle: 'Zaak 2 — Tema / Duinkerke / Overasselt (3.857 kg) • High Court Accra (16 sep 2026)',
        volume: '3.857 kg (~3,9 ton) in 4 containers PET-flakes (Tema → Duinkerke → Friesland)',
        destination: 'Antwerpen / Friesland (onderschept Duinkerke 6 sep 2026)',
        admiralty: 'A2/B1',
        entities: [
          {
            name: 'Desmond Koranteng Curiel',
            role: 'Alias "Paul Kweku Yeboah" / "Biggs" • Centrale lokale schakel (aanklacht)',
            court: 'High Court Accra (op aanklacht met "Jos Leijdejjer")',
            details: 'Aangehouden 12 sep 2026 in Ashale Botwe, Accra. Verloofde van Jessica Hartog. Pleitte onschuldig.',
            dork: '"Desmond Koranteng Curiel" NACOC Accra'
          },
          {
            name: 'Jessica Hartog (34)',
            role: 'Eigenaresse Euro Spa and Beauty Lounge (Shiashie, Accra)',
            court: 'High Court Accra',
            details: 'Aangehouden 12 sep 2026 samen met Curiel in Ashale Botwe. Ontkent betrokkenheid. Verdient openbare bedrijfs- en netwerkcheck.',
            dork: '"Jessica Hartog" "Euro Spa" Accra'
          },
          {
            name: 'Kweku Otchere (32)',
            role: 'Zakenman (East Legon, Accra)',
            court: 'High Court Accra',
            details: 'Vertegenwoordigd door advocaat Martin Kpebu (bekritiseerde NACOC over uitblijven disclosure; NACOC wees dit 23 nov af).',
            dork: '"Kweku Otchere" "Martin Kpebu" NACOC'
          },
          {
            name: 'Musah Attah (47)',
            role: 'Alias "Kromo" • Omschreef zichzelf als boer',
            court: 'High Court Accra',
            details: 'Aangehouden 14 sep 2026. NACOC ontkende op 26 sep 2026 elk bewijs voor een beweerde band met presidentiële beveiliging.',
            dork: '"Musah Attah" Kromo NACOC'
          }
        ]
      },
      {
        id: 'KWABENYA',
        group: 'KWABENYA',
        caseTitle: 'Zaak 2 — Tema / Duinkerke (3.857 kg) • Kwabenya Circuit Court (17 sep 2026)',
        volume: 'Containers: SELU4549480, FFAU2242304, MSDU5642699, SELU4809801',
        destination: 'Gelinkt aan Jan G. ("Maestro", EBI Vught) & videogesprek Leijdekkers (1 sep)',
        admiralty: 'B2',
        entities: [
          {
            name: 'Francis Narh Amanor',
            role: 'Expediteur & Managing Director van Fresna Commodities Limited',
            court: 'Kwabenya Circuit Court (borgtocht geweigerd)',
            details: 'ICUMS identificeerde Fresna Commodities Ltd als exporteur (telefoonnummer ook gekoppeld aan F&F Logistics). Kreeg beroerte in hechtenis.',
            dork: '"Francis Narh Amanor" "Fresna Commodities"'
          },
          {
            name: 'Frank Adu-Boahen',
            role: 'Vermeend eigenaar 4 containers (geladen Community 12, Tema)',
            court: 'Kwabenya Circuit Court',
            details: 'Zou volgens aanklacht inloggegevens voor scananalyse hebben gedeeld en containers met Amanor hebben verscheept.',
            dork: '"Frank Adu-Boahen" Tema cocaine'
          },
          {
            name: 'Togbe Agbeti, Andrews Tetteh Amponsah, Daniel Laryea & Helena Akua Denkyi',
            role: 'Vier GRA Customs-douaniers (Tema Port scanning)',
            court: 'Kwabenya Circuit Court',
            details: 'Verdacht van medeplichtigheid (abetment) wegens onjuist afhandelen van afwijkende container-scans.',
            dork: '"Togbe Agbeti" OR "Helena Akua Denkyi" GRA Tema'
          }
        ]
      },
      {
        id: 'BRIEFFACTS',
        group: 'BRIEFFACTS',
        caseTitle: 'Zaak 2 — Aanvullende Namen in NACOC Brief Facts (GhanaWeb, 24 nov 2026)',
        volume: 'Wijziging verzendgegevens naar Fresna Commodities Limited',
        destination: 'ICD 203 Nuance: vermelding in feitenrelaas is GEEN bewijs van schuld',
        admiralty: 'B2',
        entities: [
          {
            name: 'Prosper Peasah (34)',
            role: 'Eigenaar Gouderak Rod Limited (oorspronkelijke shipper op sea waybill)',
            court: 'Genoemd in NACOC brief facts (24 nov 2026)',
            details: 'Legde verklaring af over de zending en de tussentijdse wijziging van verzendgegevens naar Fresna Commodities Ltd.',
            dork: '"Prosper Peasah" "Gouderak Rod"'
          },
          {
            name: 'Mohamad Bilal (45)',
            role: 'Libanees staatsburger & werktuigbouwkundig ingenieur',
            court: 'Genoemd in NACOC brief facts (24 nov 2026)',
            details: 'Genoemd in de eerste set brief facts rond de operatie in Tema (samen met Reginald Kwesi Smith, Stephen Boateng en Kingsley Ekow Boah).',
            dork: '"Mohamad Bilal" NACOC Tema'
          }
        ]
      },
      {
        id: 'ZAAK3',
        group: 'ZAAK3',
        caseTitle: 'Zaak 3 — Tema "Gari-zakken" #2 (28 nov / 1 dec 2026)',
        volume: '2,75 ton cocaïne ($412,5 mln / €378 mln) in zakken gari',
        destination: 'Verenigd Koninkrijk (VK)',
        admiralty: 'B2',
        entities: [
          {
            name: '4 Nederlanders (waarvan 1 GH-NL) + 1 Sierra Leoner + 1 Ghanese expediteur',
            role: '6 aangehouden door NACOC & BNI na 1 week observatie op exportwerf',
            court: 'Namen & zittingsdatum per 17 dec 2026 nog niet openbaar',
            details: 'De vier Nederlanders reisden speciaal voor de operatie naar Ghana. Zie Inlichtingengat #8 voor directe opvolging.',
            dork: 'site:ghanacrimes.com "2.75 tonnes" OR "Four Dutch" Tema'
          }
        ]
      }
    ];

    const DEFAULT_GAPS = [
      { id: 1, priority: 'KRITIEK', title: 'Actuele reisdata & grenspassages buiten Sierra Leone', why: 'Directe voorwaarde voor de € 2 mln beloning (aanhouding buiten SL).', status: 'Open', notes: 'Focus op SOCMINT-beeldlekken, diplomatieke vluchtcorrelatie en regionale hubs.', pivots: [{ label: 'Google Dork: Leijdekkers travel', url: 'https://www.google.com/search?q=%22Jos+Leijdekkers%22+OR+%22Bolle+Jos%22+airport+OR+border+OR+arrested+2026' }] },
      { id: 2, priority: 'HOOG', title: 'Tail number $3,845 mln vliegtuig Liberia (Afri-Connect / Zentro / Infinite)', why: 'Maakt directe ADS-B-tracking van het schijn-chartertoestel mogelijk.', status: 'In Onderzoek', notes: 'Anker: landing 25 aug 2025 vóór 12:44 lokale tijd op MLW (Spriggs Payne), Liberty Hangar, onderhoudslink Malawi (7Q- / ZS-).', pivots: [{ label: 'ADS-B MLW', url: 'https://globe.adsbexchange.com/?lat=6.289&lon=-10.758&zoom=11' }, { label: 'Dork: Zentro / Afri-Connect', url: 'https://www.google.com/search?q=%22Zentro+Solutions%22+OR+%22Afri-Connect+Airlines%22+Liberia+aircraft' }] },
      { id: 3, priority: 'HOOG', title: 'Identiteit & eigendom overige 6–8 "broader dossier"-schepen', why: 'GI-TOC noemt 6–8 extra schepen en een logistieke sleepboot op de Freetown–Libië-route.', status: 'In Onderzoek', notes: 'Kruischeck resterende schepen van Tunaryan, Nisa ISM (5769918) en Toprak (Marshall Islands).', pivots: [{ label: 'Equasis', url: 'https://www.equasis.org/' }, { label: 'VesselFinder', url: 'https://www.vesselfinder.com/' }] },
      { id: 4, priority: 'GEMIDDELD', title: 'Financiële/juridische UBO-brug Dubai-rederijen (DSO-IFZA) naar Freetown', why: 'York Shipping (RAPTOR) en Den Haag Shipping (SERVAL) delen adres Dubai Silicon Oasis.', status: 'Open', notes: 'Wachten op lekken, gerichte EU/NL sanctielijsten of Spaanse/Liberiaanse processtukken.', pivots: [{ label: 'OpenCorporates: York Shipping', url: 'https://opencorporates.com/companies?q=York+Shipping' }, { label: 'OpenCorporates: Den Haag Shipping', url: 'https://opencorporates.com/companies?q=Den+Haag+Shipping' }] },
      { id: 5, priority: 'KRITIEK', title: 'Vaste vlieg- en ontmoetingspatronen Agnes Bio (VN-missie NY) & familie Bio', why: 'Ontmoetingen in derde landen (VAE/Turkije/Afrika) vormen het hoogste OPSEC-risico.', status: 'Open', notes: 'Monitor VN-delegatie-evenementen, State House SL en publieke livestreams (GEOINT).', pivots: [{ label: 'Dork: Agnes Bio UN / travel', url: 'https://www.google.com/search?q=%22Agnes+Bio%22+Sierra+Leone+UN+OR+New+York+2026' }] },
      { id: 6, priority: 'HOOG', title: 'Exit-scenario locaties bij zwaardere EU-sancties (€352 mln / Bissau 22 mei 2027)', why: 'Bij toenemende druk kan hij uitwijken naar Guinee-Bissau, Libië, VAE of elders.', status: 'In Onderzoek', notes: 'Monitor EU-sanctiebesluiten, ECOWAS ESSMGB-deadline (22 mei 2027) en lokale pers.', pivots: [{ label: 'Dork: EU sanctions Sierra Leone', url: 'https://www.google.com/search?q=EU+sanctions+%22Sierra+Leone%22+Leijdekkers+2026' }] },
      { id: 7, priority: 'GEMIDDELD', title: 'Ongeïdentificeerde veldactoren ("Sekou" & Filipijnse zee-coördinator)', why: 'Tussenpersonen in Liberia/Freetown vormen de logistieke schakel naar nieuwe transporten.', status: 'Open', notes: 'Volg Criminal Court "C" (Monrovia), Audiencia Nacional (0000035/2026) en Rechtbank Rotterdam.', pivots: [{ label: 'Liberian Investigator', url: 'https://www.google.com/search?q=site:liberianinvestigator.com+Duazon+cocaine' }] },
      { id: 8, priority: 'KRITIEK', title: '[NIEUW — Tema] Namen & rechtbankdossier 2,75-ton gari-zaak (4 NL + 1 SL + 1 GH)', why: 'Directe kruischeck mogelijk met Overasselt-dossier en Sierra Leoonse contacten zodra namen vrijkomen.', status: 'Open', notes: 'Aanhoudingen 28 nov 2026 door NACOC/BNI; namen per 17 dec 2026 nog niet gepubliceerd.', pivots: [{ label: 'Dork: GhanaCrimes 2.75t', url: 'https://www.google.com/search?q=site:ghanacrimes.com+OR+site:citinewsroom.com+%222.75%22+Tema+Dutch' }] },
      { id: 9, priority: 'HOOG', title: '[NIEUW — Tema] Volledige NACOC brief facts & oorspronkelijke verzender vóór Fresna', why: 'Inzicht in de volledige afschermingsketen rond Gouderak Rod Ltd → Fresna Commodities Ltd.', status: 'Gedeeltelijk', notes: 'Gouderak Rod Ltd (Prosper Peasah) geïdentificeerd als initiële shipper op sea waybill; volledige tekst brief facts ontbreekt.', pivots: [{ label: 'Dork: Gouderak Rod / Fresna', url: 'https://www.google.com/search?q=%22Gouderak+Rod%22+OR+%22Fresna+Commodities%22+Ghana' }] },
      { id: 10, priority: 'GEMIDDELD', title: '[NIEUW — Tema] Uitkomst strike-out Kwabenya, disclosure High Court & RGD-check', why: 'Bepaalt procesgang tegen de 10 verdachten en zakelijke banden van Fresna / Euro Spa.', status: 'Open', notes: 'Monitor zittingen Kwabenya Circuit Court (na 5 nov) en High Court Accra (advocaat Martin Kpebu).', pivots: [{ label: 'Dork: Kwabenya / High Court Tema', url: 'https://www.google.com/search?q=%22Kwabenya+Circuit+Court%22+OR+%22High+Court%22+Tema+3.9+cocaine+2026' }] }
    ];

    const MARITIME_WATCHLIST = [
      { name: 'RAPTOR', imo: '8812899', mmsi: '630001325', flag: 'Guinee-Bissau', status: 'Stilgelegen (0,0 kn) West-Afrika • Laatste haven: Dakar Anch. (York Shipping, Dubai)', admiralty: 'B2' },
      { name: 'SERVAL', imo: '8807337', mmsi: '667001801', flag: 'Sierra Leone', status: 'Stilgelegen (0,0 kn) West-Afrika • Laatste haven: Dakar Anch. (Den Haag Shipping, Dubai)', admiralty: 'B2' },
      { name: 'BLUE STAR', imo: '9130896', mmsi: '341201002', flag: 'St. Kitts & Nevis', status: 'Nisa ISM • Oil Products Tanker • Lomé/Abidjan — geen live openbare AIS (handmatige check vereist)', admiralty: 'F6' },
      { name: 'HELEN H', imo: '9139115', mmsi: '268253501', flag: 'San Marino', status: 'Yalova / Istanbul Anch. (TR) • Cargo - Hazard A • Status: Stopped op 17 dec 2026', admiralty: 'B2' }
    ];

    const GRAPH_NODES = {
      leijdekkers: {
        title: 'Jos Leijdekkers (Bolle Jos / Omar Sharif)',
        badge: 'DOELWIT • [A1]',
        color: 'text-rose-400',
        facts: 'Verblijft vermoedelijk in/rond Freetown (Aberdeen, Hamilton/Lumley Beach, Peninsula Highway). 103 jaar cel open (24 jr NL, 79 jr BE). Beloning € 2,0 mln specifiek voor aanhouding buiten Sierra Leone. Gebruikt roterende chauffeurs en verkenners 24u vooruit.',
        pivots: [{ label: 'Politie.nl Dossier', url: 'https://www.politie.nl/gezocht/nationale-opsporingslijst/2022/september/jos-leijdekkers' }, { label: 'EU Most Wanted', url: 'https://eumostwanted.eu/leijdekkers-joseph-johannes-jos' }]
      },
      politiek: {
        title: 'Politieke Dekking & State Capture (Sierra Leone)',
        badge: 'PIJLER 1 • [A1/B2]',
        color: 'text-amber-400',
        facts: 'President Julius Maada Bio erkende op 16 dec 2026 indirect verblijf en hintte op ruil met Adebayor (17 dec verworpen door Van Weel). Partner Agnes Bio is geaccrediteerd bij VN-missie NY. Neef Yankuba Bio leidt Queen Elizabeth II Quay.',
        pivots: [{ label: 'State House SL', url: 'https://www.google.com/search?q=site:statehouse.gov.sl+Bio+2026' }]
      },
      maritiem: {
        title: 'Maritieme Schaduwvloot (DE / TR / SL)',
        badge: 'PIJLER 2 • [A2/B2]',
        color: 'text-cyan-400',
        facts: 'Gedeeld Duits-Turks beheer (Tunaryan Flensburg + Nisa Gaziantep), verkoop aan nieuwe SL-dekmantels (Imperial, Diamond Line, Serenity), omvlagging Comoren/Gambia. Arconian: 30.215 kg coke (1 mei 2026). Actieve watchlist: RAPTOR, SERVAL, BLUE STAR, HELEN H.',
        pivots: [{ label: 'Equasis', url: 'https://www.equasis.org/' }, { label: 'MarineTraffic', url: 'https://www.marinetraffic.com/' }]
      },
      ghana: {
        title: 'Ghana / Tema Port Corridor',
        badge: 'PIJLER 3 • [A2/B2]',
        color: 'text-emerald-400',
        facts: '3 grote cocaïnezaken (aug–nov 2026): 3,9 ton (Duinkerke/Overasselt, 10 verdachten in Accra/Kwabenya + Leijdekkers op aanklacht), 2,75 ton gari-zaak (28 nov, 4 NL + 1 SL), en Gilano Owin (6 aug). NL-Ghana anti-drugs-partnerschap aangekondigd op 9 dec 2026.',
        pivots: [{ label: 'Open Tema Matrix', action: "switchTab('tab-tema')" }]
      },
      liberia: {
        title: 'Liberia / Duazon As ($317 mln)',
        badge: 'PIJLER 4 • [B2]',
        color: 'text-purple-400',
        facts: 'Vangsten op RIA (8 jun, 237,6 kg naar VK) en Duazon (21 jul, 3.971 platen). Leijdekkers vertrok 20 jul terug naar Freetown. Gezamenlijk proces tegen 20 verdachten (o.a. Jewel Howard-Taylor, Nikola Ivancic) gaat door na afwijzing severance motion (16 dec).',
        pivots: [{ label: 'Dork: Criminal Court C', url: 'https://www.google.com/search?q=%22Criminal+Court+C%22+Monrovia+Duazon+cocaine' }]
      },
      familie: {
        title: 'Familie & Turkse Financiële As',
        badge: 'PIJLER 5 • [B2]',
        color: 'text-slate-300',
        facts: 'Broer Harry Leijdekkers uitgeleverd uit Turkije (jun 2026). Zwager Abdullah Alp Üstün ("Don Vito Corleone") en alliantiepartner Çetin Gören vormen de Turks-Nederlandse brug. Moeder en zus vervolgd voor witwassen in NL.',
        pivots: [{ label: 'Rechtspraak.nl', url: 'https://uitspraken.rechtspraak.nl/' }]
      }
    };

    const DEFAULT_VAULT = [
      {
        id: 'ev-1',
        title: 'Min. Van Weel verwerpt Adebayor-ruil & bevestigt actieve € 2 mln tips',
        type: 'Geverifieerd Feit',
        url: 'https://nos.nl/',
        timestamp: '2026-12-17T19:27:00Z',
        admiralty: 'A1',
        desc: 'Minister Van Weel noemde het ruilvoorstel van president Bio een gelegenheidsexcuus en bevestigde dat meerdere serieuze tips uit NL en Sierra Leone worden onderzocht.',
        hash: 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'
      },
      {
        id: 'ev-2',
        title: 'High Court Accra: 4 verdachten & "Jos Leijdejjer" op aanklacht 3,9t Tema-zaak',
        type: 'Geverifieerd Feit',
        url: 'https://www.citinewsroom.com/',
        timestamp: '2026-09-16T14:00:00Z',
        admiralty: 'B2',
        desc: 'Desmond Koranteng Curiel, Jessica Hartog, Kweku Otchere en Musah Attah voorgeleid bij High Court Accra; NACOC brief facts (24 nov) noemen wijziging verzendgegevens naar Fresna Commodities Ltd.',
        hash: '8d969eef6ecad3c29a3a629280e686cf0c3f5d5a86aff3ca12020c923adc6c922'
      },
      {
        id: 'ev-3',
        title: 'Hypothese: Operationele overlap 2,75t Tema gari-zaak (28 nov) met West-Afrikaans netwerk',
        type: 'Hypothese (Gemiddeld vertrouwen)',
        url: 'https://www.ghanacrimes.com/',
        timestamp: '2026-12-17T19:35:00Z',
        admiralty: 'B2',
        desc: 'Identieke gari-dekmantel (vgl. Gilano Owin), samenwerking 4 Nederlanders + 1 Sierra Leoner en eindbestemming VK. Directe aansturing door Leijdekkers is niet bewezen.',
        hash: '4b227777d4dd1fc61c6f884f48641d02b4d121d3fd328cb08b5531fcacdabf8a'
      }
    ];

    const DEFAULT_LOGBOOK = [
      {
        id: 'check-2',
        title: 'Check #2 — 17 december 2026 (20:27 CET / 19:27 UTC)',
        status: 'ORANJE',
        summary: 'Diplomatieke druk (Van Weel verwerpt Adebayor-ruil, bevestigt tips), verwerping severance motion Howard-Taylor (Liberia), en 2,75t NL/SL-arrestaties in Tema Port (Ghana). HELEN H gestopt bij Yalova/Istanbul (TR); RAPTOR & SERVAL bij Dakar; BLUE STAR geen live AIS [F6].'
      },
      {
        id: 'check-1',
        title: 'Check #1 — 17 december 2026 (12:46 CET / 11:46 UTC)',
        status: 'GROEN',
        summary: 'Baseline-inrichting in Nederlandse CrimeDesk. Maritieme watchlist (4 schepen) en 7 kritieke inlichtingengaten vastgelegd. Geen directe verplaatsing buiten Sierra Leone waargenomen.'
      }
    ];

    // =========================================================================
