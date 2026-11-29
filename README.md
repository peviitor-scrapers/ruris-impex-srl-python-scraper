# RURIS IMPEX SRL — scraper peviitor.ro

Sursă publică: pagina de cariere a firmei, https://www.ruris.ro/cariere/ .
Pagina e statică și conține 4 posturi (Sudor MIG/MAG, Vopsitor, Consilier
Vânzări Magazin, Agent Vânzări), cu 9 localități în total. Nu există linkuri
separate per job, deci folosim ancore stabile (`#slug-titlu`) ca URL.

## Verificări înainte de scraper (29.11.2026)

- ANAF: `5045437` — RURIS IMPEX SRL, înregistrat 04.01.1994, sediu pe
  Bulevardul Decebal nr. 111, Craiova, Dolj; siteul indică aceeași firmă,
  `J1993003158160, RO 5045437`.
- peviitor: `/v1/scraper/jobs/?cif=5045437` → 404 (0 joburi);
  `/v1/search/?company=RURIS` → 404 (0 joburi); ANOFM după CIF → 0.
- căutare de cod în orgurile GitHub `peviitor-ro` și `peviitor-scrapers` →
  0 rezultate pentru `ruris.ro`: nu există scraper/workflow care acopere firma.
- prospețime: captura Common Crawl din 08.09.2026 (`CC-MAIN-2026-39`) afișa
  încă „În acest moment, refacem secțiunea de Cariere”; anunțurile există la
  29.11.2026, deci au apărut în ultimele 82 de zile. Scraperul oprește
  încărcarea la 180 de zile de la 09.09.2026.

## Reguli

- numai GET public, fără autentificare, cu retry pentru erori temporare;
- GDPR: paragraful cu `cariere@ruris.ro` și cele două numere de telefon e
  exclus înainte de parsare; descrierile trimise nu conțin date personale;
- localitățile „(1 post)”, „(2 posturi)” sunt curățate și normalizate;
- anti-dublare: URL-urile deja prezente pe CIF (endpoint
  `/v1/scraper/jobs/?cif=5045437`) nu se reîncarcă;
- `python scraper.py` = dry run; `python scraper.py --upload` = trimitere;
- teste: `python -m unittest discover tests -v`.
