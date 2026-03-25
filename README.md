# Halvin Ostoskori

Paikallinen Flask-sovellus, joka vertaa perustuotteiden ostoskoria eri kaupoissa, laskee split-korin, näyttää hintahistorian ja tekee päivittäisen snapshot-päivityksen.

## Käynnistys

```bash
cd /Users/kasperi/jauhenliha/perustuotteiden-hintaarvio-vertailu
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

Avaa selain:

```text
http://127.0.0.1:5000
```

## Päivittäinen refresh käsin

Yksi ajokerta:

```bash
.venv/bin/python scripts/daily_refresh.py
```

Tai lokittava wrapper:

```bash
/bin/zsh scripts/run_daily_refresh.sh
```

## Suositeltu paivittainen datasyotto

Paivita vain yksi tiedosto:

```text
data/current_prices.csv
```

Tyokulku:

1. Muokkaa tiedoston taman paivan hinnat.
2. Tallenna tiedosto.
3. Avaa sivu uudelleen tai aja:

```bash
.venv/bin/python scripts/daily_refresh.py
```

Tiedoston muoto:

```csv
product_id,S-kaupat,K-Ruoka,Lidl
chicken_mince,4.39,4.55,4.25
beef_mince,5.19,5.45,4.99
eggs_10,2.35,2.49,2.19
milk_1l,1.15,1.19,1.05
oat_drink_1l,2.05,2.09,1.95
pasta_1kg,1.59,1.69,1.39
rice_1kg,2.25,2.39,2.09
bananas_1kg,1.79,1.95,1.69
```

Sovellus kirjoittaa tiedoston hinnat automaattisesti taman paivan snapshotiksi. Erillista admin-sivua ei tarvita.

## CSV-tuonti administa

Admin-sivu:

```text
http://127.0.0.1:5000/admin
```

Turvallinen CSV-muoto on:

```csv
snapshot_date,store,product_id,price
2026-03-25,S-kaupat,chicken_mince,4.39
2026-03-25,S-kaupat,beef_mince,5.19
```

Saannot:

- yhdessa CSV:ssa saa olla vain yksi `snapshot_date`
- tiedostossa on oltava kaikki kaupat ja kaikki tuotteet
- taman projektin oletuksilla tiedostossa pitaa olla `24` riviä
- jos yksikin rivi puuttuu tai sisalto on virheellinen, koko CSV hylataan
- hylatyt tiedostot siirtyvat kansioon `data/imports/rejected/`

Valmis esimerkkitiedosto loytyy polusta:

```text
data/example_prices.csv
```

## Automaattinen päivittäinen refresh macOS:ssa

Asenna `launchd`-jobi:

```bash
/bin/zsh scripts/install_launchd.sh
```

Tämä tekee:

- ajaa refresherin heti asennuksen yhteydessä
- ajaa refresherin joka päivä klo `07:00`
- kopioi uuden paivan snapshotin viimeisimmasta tunnetusta datasta
- kasittelee automaattisesti kaikki `data/imports/*.csv` tiedostot
- kirjoittaa lokit tiedostoihin:
  - `data/daily_refresh.log`
  - `data/launchd.out.log`
  - `data/launchd.err.log`

Poista jobi:

```bash
launchctl unload ~/Library/LaunchAgents/fi.kapesi.halvinostoskori.daily.plist
rm ~/Library/LaunchAgents/fi.kapesi.halvinostoskori.daily.plist
```

## Cron-vaihtoehto

Jos haluat mieluummin cronin:

```bash
crontab -e
```

Lisää rivi:

```cron
0 7 * * * /bin/zsh /Users/kasperi/jauhenliha/perustuotteiden-hintaarvio-vertailu/scripts/run_daily_refresh.sh
```

## API:t

- `GET /api/comparison`
- `GET /api/history`
- `POST /api/refresh`
