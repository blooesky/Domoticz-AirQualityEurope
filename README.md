# Air Quality Europe — Domoticz

Versiunea **1.0.0**, pentru testare în Domoticz.

Calitatea aerului pentru o locație definită prin latitudine și longitudine. Interfața senzorilor este disponibilă în română și engleză. Poți adăuga mai multe instanțe hardware pentru locații diferite.

Date: [Open-Meteo](https://open-meteo.com/) / **CAMS ENSEMBLE**. Sunt estimări de model pentru o celulă de aproximativ 11 km, nu măsurători de la o stație instalată la adresa ta. Modelul este regional: poate să nu surprindă fumul, traficul sau alte surse de poluare strict locale.

## Senzori creați

| Unit | Senzor | Tip Domoticz | Unitate |
|---|---|---|---|
| 1 | Calitatea aerului | Alert | Categorie + valoare AQI |
| 2 | AQI european | Custom | AQI |
| 3 | PM2.5 | Custom | µg/m³ |
| 4 | PM10 | Custom | µg/m³ |
| 5 | NO₂ | Custom | µg/m³ |
| 6 | O₃ | Custom | µg/m³ |
| 7 | SO₂ | Custom | µg/m³ |
| 8 | CO | Custom | µg/m³ |
| 9 | Detalii aer | Text | Rezumat, ora datelor în UTC și sursa |

CO înseamnă monoxid de carbon, nu CO₂. AQI european este un indice, nu un procent. Valorile numerice pot fi folosite în graficele și automatizările Domoticz. Versiunea aceasta afișează condițiile estimate pentru ora curentă, fără senzori separați pentru mâine.

## Instalare pe Raspberry Pi / Linux

Necesită Domoticz cu suport Python 3 și HTTPS funcțional, acces la internet și ora sistemului corectă. Recomandat Python 3.9 sau mai nou. Nu necesită `pip`, biblioteci externe ori mediu virtual și nu modifică dependențele altor pluginuri.

1. Dezarhivează arhiva. Copiază folderul **AirQualityEurope** în folderul `plugins` al instalării Domoticz, astfel încât fișierul să fie:

   ```text
   /home/pi/domoticz/plugins/AirQualityEurope/plugin.py
   ```

   Adaptează calea dacă Domoticz este instalat în altă parte. Evită un folder suplimentar între `AirQualityEurope` și `plugin.py`.

2. Repornește Domoticz:

   ```bash
   sudo systemctl restart domoticz
   ```

3. În **Setup → Settings**, permite temporar adăugarea de dispozitive noi, dacă opțiunea este dezactivată.
4. În **Setup → Hardware**, adaugă tipul **Air Quality Europe - Open-Meteo / CAMS**.
5. Configurează coordonatele și apasă **Add**. Cei 9 senzori vor fi creați automat și marcați ca utilizați. Îi găsești la **Utility** și **Setup → Devices**.

La acest hardware, lasă **Data Timeout = Disabled**, deoarece pluginul gestionează singur expirarea și reconectarea. Un timeout hardware mai mic decât intervalul de actualizare poate provoca reporniri inutile.

## Configurare

| Câmp | Comportament |
|---|---|
| Latitudine | Coordonată WGS84; acceptă punct sau virgulă zecimală |
| Longitudine | Coordonată WGS84; est pozitiv, vest negativ |
| Actualizare | Minute, între 15 și 1440; implicit 60 |
| Limba senzorilor | Română implicit; English opțional |
| Debug | Log suplimentar pentru diagnostic |

- Introdu **ambele** coordonate pentru o locație manuală.
- Dacă ambele sunt goale, pluginul încearcă locația din **Setup → Settings → Location**. Dacă nu o poate citi, completează coordonatele manual în hardware.
- Nu există coordonate implicite și nici localizare automată după IP.
- Coordonatele sunt trimise către Open-Meteo pentru interogare.
- Domeniul CAMS Europe este aproximativ 30–72° N și −25–45° E; pluginul refuză coordonate în afara acestuia. Acoperirea nu urmează frontierele țărilor.
- Exemplu strict orientativ pentru București: `44.4268`, `26.1025`. Folosește coordonatele locației dorite.
- Modificarea limbii schimbă textele de stare. Numele senzorilor existenți sunt păstrate pentru a nu suprascrie denumirile personalizate; le poți redenumi manual.

## Indice și alertă

Pluginul folosește direct AQI european furnizat de API, fără să calculeze un indice din praguri locale proprii.

| AQI | Categorie RO | English | Nivel alertă Domoticz |
|---|---|---|---|
| 0–20 | Bună | Good | 1 — verde |
| >20–40 | Acceptabilă | Fair | 1 — verde |
| >40–60 | Moderată | Moderate | 2 — galben |
| >60–80 | Slabă | Poor | 3 — portocaliu |
| >80–100 | Foarte slabă | Very poor | 4 — roșu |
| >100 | Extrem de slabă | Extremely poor | 4 — roșu |

Domoticz are mai puține niveluri colorate decât cele șase categorii AQI; textul păstrează categoria exactă. Nivelul 0 nu este folosit pentru a reprezenta date lipsă.

## Actualizare și erori

Prima cerere pornește la activarea hardware-ului. Următoarele se fac la intervalul configurat, implicit **60 minute**. Interogarea folosește conexiunile asincrone native Domoticz, fără threaduri suplimentare sau așteptare blocantă în callbacks.

O interogare mai frecventă nu garantează date noi. Rezoluția temporală a modelului european este orară; rulările modelului și interogările pluginului au ritmuri diferite.

- La răspuns valid, valorile schimbate sunt actualizate. Valorile identice primesc `Touch()` pentru a confirma că senzorul este încă activ, fără evenimente suplimentare de schimbare.
- La eroare HTTP, lipsă internet sau răspuns invalid, valorile anterioare sunt păstrate și senzorii sunt marcați `TimedOut` în Domoticz. **Valorile păstrate nu trebuie interpretate ca date actuale.**
- O valoare lipsă sau o unitate neașteptată marchează doar senzorul afectat ca indisponibil. Nu este înlocuită cu zero.
- Răspunsurile cu ora datelor mai veche de 2 ore sau cu peste 15 minute în viitor sunt respinse. Intervalele de interogare mari păstrează ultima probă între cereri; ora probei este vizibilă în senzorul text.
- Reîncercări la aproximativ 5, 10, 20, 40 și maximum 80 minute, fără a depăși intervalul configurat. La revenirea datelor valide, senzorii disponibili ies automat din timeout.
- Nu șterge și nu recreează senzorii existenți la repornire. Dacă ai șters manual un senzor, repornește hardware-ul pentru recreare.

Pluginul nu trimite notificări direct. Poți configura notificări/automatizări în Domoticz folosind AQI, poluanții sau alerta. În automatizări, verifică și disponibilitatea senzorilor.

## Actualizare manuală

Înlocuiește `plugin.py` în același folder și repornește Domoticz. Păstrează hardware-ul existent pentru continuitatea IDX-urilor și a istoricului. O instalare din ZIP nu este un repository Git; `git pull` nu funcționează în acel folder decât dacă instalarea a fost făcută ulterior prin `git clone`.

## Depanare

- **Nu apare tipul hardware:** verifică locația exactă a `plugin.py`, suportul Python și logul după restart.
- **Lipsesc coordonatele:** introdu-le pe ambele manual sau verifică locația Domoticz.
- **HTTP 429:** limita serviciului a fost atinsă; păstrează un interval mai mare și așteaptă reîncercarea.
- **Date expirate:** verifică data/ora Raspberry Pi și sincronizarea NTP.
- **Conexiune eșuată:** verifică DNS și accesul HTTPS către `air-quality-api.open-meteo.com:443`.
- **Senzori inexistenți:** verifică opțiunea de acceptare a dispozitivelor noi și logul Domoticz.

## Validare

Au fost verificate cererea reală către API pentru București, sintaxa Python/XML și testele automate cu un simulator al interfeței Domoticz. Testele acoperă coordonate, praguri AQI, valori lipsă, răspunsuri invalide, timeout, recuperare și păstrarea senzorilor. **Nu a fost rulat într-o instanță Domoticz reală în acest mediu; este necesar testul pe serverul tău.**

Pentru rularea testelor offline, din folderul pluginului:

```bash
python3 -m unittest discover -s tests -v
```

## Surse și atribuire

Date furnizate de **CAMS ENSEMBLE** prin **Open-Meteo**:

- [Documentația Open-Meteo Air Quality API](https://open-meteo.com/en/docs/air-quality-api)
- [CAMS European air quality forecasts](https://ads.atmosphere.copernicus.eu/datasets/cams-europe-air-quality-forecasts)
- [Condițiile Open-Meteo](https://open-meteo.com/en/terms)
- [Documentația pluginurilor Python Domoticz](https://wiki.domoticz.com/Developing_a_Python_plugin)

Pluginul folosește endpointul public fără cheie, destinat utilizării necomerciale conform condițiilor Open-Meteo. Pentru utilizare comercială trebuie verificat un plan și un endpoint corespunzător; această versiune nu configurează abonamente comerciale.
