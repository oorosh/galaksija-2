# Programiranje Galaksije 2.0

Ovaj priručnik opisuje pisanje programa za referentni emulator Galaksije 2.0.
Opisuje šta radi **trenutno**; svi dokumentovani v1 zahtevi su implementirani.
Pre dodavanja nove hardverski vidljive osobine pročitaj `docs/SPEC.md` i
`docs/REQUIREMENTS.md`.

---

## 1. Šta trenutno radi

- **Galaksija 1 ROM A + ROM B + karakter ROM**: originalni BASIC, monitor,
  asembler/disasembler, rutine za kasetu.
- **Originalna mapa memorije i tajming** (Z80A @ 3.072 MHz, prekid na 50 Hz).
- **Režim boje** (2.0 ekstenzija, podrazumevano uključen).
- **Hi-res bitmap režim** (2.0 ekstenzija, port `0x80` bit 3): 256×208 1-bpp
  bitmap u `0xE600–0xFFFF`, bojen po 8×13 ćeliji primarnim atributima.
- **Zvuk**: YM2149 PSG na 3.072 MHz (3 tonska kanala, šum, envelope);
  reprodukcija u pregledaču preko USB/WebAudio; upravljanje ROM B naredbom
  `OUT` i BASIC 2.0 naredbama `SOUND`/`PLAY` (ROM C).
- **ROM C / BASIC 2.0 ekstenzija**: 8 KB EPROM na `0x8000–0x9FFF`, boot
  overlay na portu `0x82`, veza komandi na `0x2BA9`; daje `SOUND`, `PLAY`,
  `COLOR`, `PLOT`, `LINE` i `CIRCLE` (64×48 blok grafika i hi-res piksel
  režim), `HIRES` i `PIXEL`.
- **Flash-disk skladište**: portovi `0x84–0x88` i BASIC 2.0 `DSAVE`/`DLOAD`/
  `DIR`/`ERASE` (64 KB referentni disk; na RP2040 ploči opstaje između
  isključivanja napajanja).
- Tajming od 50 Hz (61440 T-state po frejmu).

Svi dokumentovani v1 zahtevi (R1–R13) su implementirani; pregled API-ja je u
§7.

---

## 2. Mapa mašine

| Opseg | Namena |
|---|---|
| `0x0000–0x0FFF` | ROM A (originalni OS / video rutina / BASIC) |
| `0x1000–0x1FFF` | ROM B (originalni dodatni BASIC, asembler, monitor) |
| `0x2000–0x27FF` | periferije; tasteri na `0x2000 + kod_tastera` |
| `0x2800–0x29FF` | video RAM: 512 znakova, po redovima 32×16 |
| `0x2A00–0x3FFF` | osnovni RAM Galaksije 1 (sistemske promenljive, BASIC program) |
| `0x4000–0x67FF` | dodatni RAM Galaksije 2.0: ukupno 16 KB SRAM na `0x2800–0x67FF` |
| `0x8000–0x9FFF` | ROM C, 8 KB EPROM ekstenzija Galaksije 2.0 (BASIC 2.0 naredbe) |
| `0xE000–0xE5FF` | atributi boje, 3 ravni (vidi §4) |
| `0xE600–0xFFFF` | hi-res bitmap RAM, 6.656 bajtova (32 bajta/red × 208 redova, vidi §4) |

**Port `0x82` (boot overlay latch, na resetu bit 0 = 1):** dok je bit 0
postavljen, čitanja sa `0x0000–0x0FFF` dolaze iz prva 4 KB ROM C umesto
ROM A. Cold-start kod ROM C ga čisti pri podizanju, upisuje port `0x80 = 1`
i puni video RAM atributa/bitmape dokumentovanim reset vrednostima, čime se
vraćaju netaknuti ROM A i ROM B i instalira se veza za `SOUND`/`PLAY`. Programi ne
treba da diraju port `0x82` osim ako namerno remapiraju donja 4 KB; upis 0
vraća ROM A. (Čitanje porta `0x82` vraća bit 0.)

Ulazna tačka za BASIC warm start: `PC = 0x0317` (emulator je koristi posle
učitavanja `.gtp` datoteke; loader briše ekran i vraća pokazivač kursora ROM A
na `0x2A68` na `0x2800`, pa se prompt prikazuje jednom na vrhu).

### Tastatura
Taster je pritisnut kada čitanje njegove adrese vrati bit 0 = 0 (`0xFE`), a
otpušten kada vrati `0xFF`. Kodovi (adresa `0x2000 + kod`):

| Kod | Taster | Kod | Taster | Kod | Taster |
|---|---|---|---|---|---|
| 1–26 | A–Z | 27 | Gore | 28 | Dole |
| 29 | Levo | 30 | Desno | 31 | Razmak |
| 32–41 | 0–9 | 42 | `;` | 43 | `:` |
| 44 | `,` | 45 | `=` | 46 | `.` |
| 47 | `/` | 48 | RET | 49 | BRK |
| 50 | REPT | 51 | DEL | 52 | LIST |
| 53 | SHIFT | | | | |

Shift+slovo u originalnom ROM-u daje srpska latinična slova:
`SHIFT+X` = Č (0x5B), `SHIFT+C` = Ć (0x5C), `SHIFT+Z` = Ž (0x5D),
`SHIFT+S` = Š (0x5E); slovo Đ ne postoji u originalnom skupu znakova.
Shiftovane cifre i simboli obrađuju se u ROM A.

---

## 3. Ekran i skup znakova

- 32 kolone × 16 redova, ćelije znakova 8×13 = 256×208 piksela, prikazano u
  odnosu 4:3 kao originalni PAL televizor.
- Svaki bajt ekrana na `0x2800 + red*32 + kolona`:
  - `0x20–0x7E` obični ASCII-ju slični znakovi (originalno samo velika slova)
  - `0x5B–0x5E` = Č, Ć, Ž, Š
  - `0x80–0xBF` = blok grafika 2×3 unutar jedne ćelije znaka:
    `kod = 0x80 | maska`, bitovi `0`=gore-levo, `1`=gore-desno,
    `2`=sredina-levo, `3`=sredina-desno, `4`=dole-levo, `5`=dole-desno.
    Primer: `0x80 | 0x01 = 0x81` gornji-levi blok; `0xBF` pun blok;
    `0x80` prazno.
- Glifovi znakova dolaze iz ugrađenog fonta 8×13 (originalno 128 glifova);
  blok pikseli su široki 4 px (2 po ćeliji) i visoki 4/5/4 px za 3 reda.

---

## 4. Režim boje

- **Kontrolni port `0x80`** (vrednost na resetu `1`):
  - bit 0 = 1 uključuje 2.0 atribute boje; 0 daje staro monohromatsko
    prikazivanje.
  - bit 1 = **režim prednje boje u 3 pojasa** (trikolor ćelije), na resetu 0.
    Upis `3` uključuje boju + trikolor.
  - bit 2 = **zamena prednje boje desne polovine**, na resetu 0. Kada je
    uključen, pikseli kolona glifa 4–7 koriste tercijarne atribute; kolone 0–3
    zadržavaju boju pojasa. Upis `7` uključuje boju + 3 pojasa + desnu polovinu.
  - bit 3 = **hi-res bitmap režim**, na resetu 0. Upis `9` uključuje bitmapu u
    boji (ili `1` za mono bitmapu). Čitanje porta `0x80` vraća bitove 0–3.
- **Primary atributi**: 512 bajtova, po jedan za svaku ćeliju znaka 8×13, po
  redovima 32×16: `attr = (pozadina << 4) | fg_gore`; niblovi su indeksi
  palete 0–15. Reset ih puni sa `0x0F` (papirno-belo na praznini).
- **Sekundarni atributi**: 512 bajtova na `0xE200–0xE3FF`, po jedan za ćeliju:
  `attr2 = (fg_dole << 4) | fg_sredina`; reset ih puni sa `0xFF`.
  Sa bitom 1 = 0 svaki piksel red koristi `fg_gore` (obična dvobojna ćelija).
  Sa bitom 1 = 1, redovi piksela glifa 0–3 koriste `fg_gore`, redovi 4–8
  `fg_sredina`, redovi 9–12 `fg_dole`. Pozadina je zajednička. Ovi pojasevi se
  poklapaju sa 3 reda blok grafike, pa jedna ćelija može prikazati tri boje
  (npr. žuta glava, crveno telo, plave pantalone).
- **Tercijarni atributi**: 512 bajtova na `0xE400–0xE5FF`, po jedan za ćeliju:
  donji nibl = prednja boja za piksele kolona glifa 4–7 (desna kolona blokova
  od 4 px); gornji nibl rezervisan (0). Reset postavlja donji nibl na `15`
  (`0x0F`). Koriste se samo kada je bit 2 porta `0x80` = 1; inače se ignorišu.
  Zajedno sa bitom 1 dele ćeliju i na 3 vertikalna pojasa i na levu/desnu
  polovinu — npr. ležeći lik od 3 bloka sa žutom glavom, crvenim telom i
  plavim pantalonama preko dve ćelije.
- Atributi uvek postoje; originalni softver za Galaksiju 1 ih nikada ne dira,
  pa se prikazuje u podrazumevanom izgledu papirno-belo na tamnoj pozadini.
- Reset vrednosti iznad upisuje cold-start ROM C (port `0x80 = 1`, atributi
  `0x0F`/`0xFF`/`0x0F`, bitmapa `0x00`), pa početni sadržaj obične SRAM nije
  bitan.

### Hi-res bitmap režim (port `0x80` bit 3)

- Postavi bit 3 porta `0x80` da prikažeš **256×208 1-bpp bitmapu** umesto
  znakovnog/blok ekrana. Bit 0 i dalje bira boju ili mono; bitovi 1–2
  (3 pojasa / desna polovina) se ignorišu u bitmap režimu. Na resetu je 0.
- **Bitmap RAM** je obična R/W memorija na **`0xE600–0xFFFF`** (6.656
  bajtova): 32 bajta po redu × 208 redova, od vrha ka dnu. Piksel `(x, y)`
  (`x` 0–255, `y` 0–207) je na `0xE600 + y*32 + (x >> 3)`, bit
  `7 - (x & 7)`; `1` = prednja boja, `0` = pozadina. Reset je puni sa `0x00`.
- **Boju** daje primarna ravan atributa po 8×13 ćeliji (`kolona = x >> 3`,
  `red = y / 13`): `fg = attr & 15`, `bg = (attr >> 4) & 15` iz palete
  Jadran 16. Sa bitom 0 = 0 koriste se stare monohromatske boje.
  Sekundarna/tercijarna ravan se ignorišu u bitmap režimu. Znakovni video RAM
  `0x2800–0x29FF` ostaje čitljiv i upisiv, ali se ne prikazuje dok se bit 3
  ne isključi.

```asm
; bitmapa u boji; upali levih 4 piksela reda 0
        ld      a,9
        out     (0x80),a       ; boja + hi-res bitmap režim
        ld      hl,0xE600
        ld      (hl),0xF0      ; red 0, pikseli x=0..3 uključeni, x=4..7 isključeni
```

### Paleta Jadran 16 (fiksna hardverska paleta)

| # | Naziv | RGB | # | Naziv | RGB |
|---|---|---|---|---|---|
| 0 | void | `#0A0D12` | 8 | slate | `#4A5362` |
| 1 | plava | `#1F4E9E` | 9 | sky | `#5B8CFF` |
| 2 | crvena | `#A83232` | 10 | coral | `#FF6B63` |
| 3 | magenta | `#7D3C98` | 11 | orchid | `#D58AFF` |
| 4 | zelena | `#2F7D4F` | 12 | mint | `#5FD98A` |
| 5 | cyan | `#1B7F8C` | 13 | cyan | `#4FD8E5` |
| 6 | ochre | `#B8861B` | 14 | sunflower | `#FFD166` |
| 7 | parchment | `#B8B0A0` | 15 | paper | `#FFF4DC` |

Normalne boje 0–7 dobro rade kao pozadina sa papirnom prednjom bojom; svetle
boje 8–15 dobro rade kao prednja boja na praznini (sve ≥ 6:1 kontrast).

### Pristup atributima (konačno)

Atributi su obična memorija na **`0xE000–0xE1FF`** (primarni),
**`0xE200–0xE3FF`** (sekundarni pojasevi) i **`0xE400–0xE5FF`** (tercijarna
zamena desne polovine):

```asm
; Uključi režim boje i postavi ćeliju (kolona 0, red 0) na svetlo papirno
; na plavoj pozadini
        ld      a,1
        out     (0x80),a       ; uključi režim boje (bit 1 = 0)
        ld      hl,0xE000
        ld      (hl),0x1F      ; pozadina = 1 (plava), prednja = 15 (papir)

; Trikolor ćelija: žuto gore, crveno u sredini, plavo dole na praznini
        ld      a,3
        out     (0x80),a       ; uključi boju + prednju boju u 3 pojasa
        ld      hl,0xE000
        ld      (hl),0x0E      ; pozadina = 0, gornja prednja = 14 (sunflower)
        ld      hl,0xE200
        ld      (hl),0x9A      ; donja prednja = 9 (sky), srednja = 10 (coral)

; Zamena desne polovine: postavi desnu kolonu od 4 px na žuto
        ld      a,7
        out     (0x80),a       ; boja + 3 pojasa + zamena desne polovine
        ld      hl,0xE400
        ld      (hl),0x0E      ; prednja desne polovine = 14 (sunflower)
```

**Adresa je konačna:** `0xE000–0xE5FF` je zvanični Galaksija 2.0 opseg za
atribute (`docs/SPEC.md`). Galaksija 2.0 ima 16 KB SRAM koji se završava na
`0x67FF`, pa je opseg slobodan; stvarna 2.0 video ploča dekodira taj opseg i
isključuje ga iz RAM chip-select-a. Originalno proširenje od 54 KB je
Galaksija 1 konfiguracija, ne 2.0, a predloženi I/O port opseg je odbijen kao
nepotreban. Adrese ravni piši direktno (ili preko konstante/pomoćne rutine).

---

## 5. Zvuk — YM2149

Hardverski ugovor: Yamaha **YM2149** (AY-3-8910 kompatibilan model registara),
takt **3.072 MHz** (isti kao CPU).

- **Port `0x00` (alias `0xBE`)**: izbor registra (upis)
- **Port `0x01` (alias `0xBF`)**: upis podatka u registar (čitanje vraća `0xFF`)
- Registri se resetuju na `0` (tišina); zvuk je mono, zbir 3 kanala.

| Reg | Namena |
|---|---|
| R0/R1 | period tona kanala A (12-bit fino/grubo) |
| R2/R3 | period tona kanala B |
| R4/R5 | period tona kanala C |
| R6 | period šuma (5-bit) |
| R7 | mikser: bitovi 0–2 = isključenje tona A/B/C, bitovi 3–5 = isključenje šuma |
| R8–R10 | jačina A/B/C: bitovi 0–3 = nivo 0–15, bit 4 = koristi envelope |
| R11/R12 | period envelope (16-bit fino/grubo) |
| R13 | oblik envelope (CONT 8, ATT 4, ALT 2, HOLD 1) |
| R14/R15 | I/O portovi (pamte se, nisu spojeni) |

Frekvencije: ton `f = takt / (16 × TP)` (TP=0 se tretira kao 1);
pomeranje šuma `f = takt / (16 × NP)`; envelope ima 32 polukoraka po
`8 × EP` taktova. Primer: TP=436 → ~440 Hz na 3.072 MHz.

### BASIC 2.0 `SOUND` i `PLAY` (ROM C)

ROM C je već povezan pri podizanju; ove naredbe ne traže `USR(4096)`:

```basic
SOUND 0,180      : REM izaberi AY R0, upiši 180
SOUND 1,1        : REM izaberi AY R1, upiši 1 (TP = 436 ~ 440 Hz)
SOUND 8,15       : REM jačina kanala A = 15
SOUND 7,254      : REM mikser: samo ton A, šum isključen
PLAY 1,60,25     : REM kanal B, MIDI 60 (C4), 25 taktova = 0,5 s, pa tišina
```

- `SOUND reg,data` upisuje `data` u AY registar `reg & 15` (ispod je isto
  odabir/upis preko portova 0xBE/0xBF).
- `PLAY channel,note,duration`: `channel` 0=A, 1=B, 2=C; `note` MIDI 31–95
  (G1–B6, ravnomerna temperacija, A4=440 Hz); `duration` u 50 Hz taktovima
  (20 ms svaki, 0–32767). Postavlja period tog kanala, jačinu 15 i mikser
  (samo izabrani ton, bez šuma), čeka sa uključenim prekidima, pa utišava
  sva tri kanala (`R8–R10 = 0`). `PLAY` blokira BASIC dok ton traje (za
  efekte koristi kratka trajanja). Neispravni argumenti ispisuju `WHAT?`.
- Tabela perioda: 65 unosa na `0x8C00`; maske miksera na `0x8D00`; ulazi
  komandi `0x8400` (`SOUND`) i `0x8800` (`PLAY`).

### Test tona iz BASIC-a preko ROM B `OUT`

ROM B daje naredbu `OUT port,vrednost`. Prvo inicijalizuj ROM B sa
`A=USR(4096)` (jednom posle svakog reseta), pa na `READY` ukucaj:

```basic
A=USR(4096)
OUT 0,7
OUT 1,254
OUT 0,8
OUT 1,15
OUT 0,0
OUT 1,180
OUT 0,1
OUT 1,1
```

R7=254 (0xFE) uključuje samo ton kanala A; R8=15 postavlja maksimalnu jačinu;
R0=180 + R1=1 daje TP=436 (~440 Hz). Utišaj sa:

```basic
OUT 0,8
OUT 1,0
```

Klikni u stranicu ili pritisni taster bar jednom da WebAudio dobije dozvolu.
Emulator šalje 22050 Hz 16-bit mono PCM preko USB `RSP_AUDIO (0x84)` do TV
stranice; prava mašina koristi analogni izlaz YM2149 kroz pojačalo/zvučnik.

---

## 6. Pisanje i pokretanje test programa

### U BASIC-u
Podigni sistem (ili klikni **Reset** na web TV-u), pa na `READY` ukucaj:
```basic
10 PRINT "HELLO GALAKSIJA 2.0"
20 GOTO 10
RUN
```
Originalne BASIC naredbe (`PRINT`, `INPUT`, `IF/ELSE`, `FOR/NEXT`, `GOTO`,
`CALL/RETURN`, `DOT`, `UNDOT`, `HOME`, `LIST`, `SAVE`, `OLD`, ...) su skup
Galaksije 1. Mala slova ne postoje u originalnom karakter ROM-u.

### Brzi test atributa boje (Z80 mašinski kod)
ROM C već daje BASIC naredbu `COLOR bg,fg` (puni sve ravni atributa i
uključuje režim boje), kao i blok grafiku `PLOT`/`LINE`/`CIRCLE`. Z80 test
program može i direktno da piše atribute (zvanični opseg `0xE000–0xE5FF`):

```asm
; oboj ćeliju (0,0): pozadina=2(crvena) prednja=15(papir), ostalo podrazumevano
        ld      a,1
        out     (0x80),a
        ld      hl,0xE000
        ld      (hl),0x2F
        ret
```

### BASIC 2.0 boja i blok grafika (ROM C)

Ekran je 32×16 znakovnih ćelija; svaka ćelija nosi i **2×3 blok mrežu**, što
daje **64×48 blok platno** (`x` 0–63 levo-desno, `y` 0–47 gore-dole). Blok
znakovi su `0x80 | maska` (bitovi 0=gore-levo, 1=gore-desno, 2=sredina-levo,
3=sredina-desno, 4=dole-levo, 5=dole-desno).

```basic
COLOR 2,14                 : REM crvena pozadina, žuta prednja boja, sve ćelije
PLOT 10,10,1               : REM upali blok na x=10,y=10
PLOT 10,10,0               : REM ugasi taj blok
LINE 0,45,63,45            : REM horizontalna linija pri dnu
CIRCLE 32,24,10            : REM kružnica u sredini
```

- `COLOR bg,fg`: `bg`, `fg` 0–15 (paleta Jadran 16, §4). Postavlja svih 512
  ćelija na `(bg<<4)|fg`; sekundarna/tercijarna ravan se puni sa `fg` da
  režimi 3 pojasa i desne polovine ostanu jednaki; upisuje port `0x80 = 1`
  (boja uključena, 3 pojasa i desna polovina isključeni). Pogrešne vrednosti
  daju `WHAT?`.
- `PLOT x,y,c`: `x` 0–63, `y` 0–47, `c` = 1 upali / 0 ugasi. Ako ciljna
  znakovna ćelija nije blok grafika (`0x80–0xBF`), prvo se zameni praznom
  blok ćelijom (`0x80`).
- `LINE x1,y1,x2,y2`: Bresenham linija širine 1 bloka, upisuje blokove.
- `CIRCLE x,y,r`: kružnica midpoint algoritmom, `r` 0–47, isečena na ivicama
  ekrana, upisuje blokove. Klasična celobrojna kružnica za mali `r` uključuje
  i tačke tipa `(0,r)` i `(1,r)`, pa neke ćelije imaju dva bita.
- Naredbe se izvršavaju kao BASIC iskazi u jednoj liniji; koristi kratke
  naredbe ili `:` razdelnike. Pogrešni argumenti daju `WHAT?` i vraćaju na
  `READY`. Ulazi: `COLOR 0x9000`, `PLOT 0x9400`, `LINE 0x9800`,
  `CIRCLE 0x9C00`.

### BASIC 2.0 hi-res bitmap naredbe (ROM C)

```basic
HIRES 1                  : REM prebaci na hi-res bitmapu u boji (port 0x80 = 9)
COLOR 0,15               : REM crna pozadina / papirna prednja (čuva bitmap režim)
PIXEL 10,10,1            : REM upali piksel x=10,y=10 (x 0..255, y 0..207)
PIXEL 10,10,0            : REM ugasi taj piksel
PLOT 20,20,1             : REM u bitmap režimu PLOT = PIXEL
LINE 0,0,255,207         : REM hi-res Bresenham linija, upaljuje piksele
CIRCLE 128,104,40        : REM hi-res midpoint kružnica (r 0..207)
HIRES 0                  : REM vrati tekstualni/blok režim
```

- `HIRES n`: `0` = tekst/blok režim u boji (port `0x80 = 1`), `1` = hi-res
  bitmap režim u boji (port `0x80 = 9`). Pogrešne vrednosti daju `WHAT?`.
- `PIXEL x,y,c`: upisuje piksel u bitmap RAM (`0xE600–0xFFFF`) koristeći
  boje primarne ćelije atributa `(bg, fg)`; `c` = 1 upali, 0 ugasi. Radi u
  oba režima bez promene porta `0x80`. Pogrešni `x`/`y`/`c` daju `WHAT?`.
- Dok je bitmap režim aktivan (port `0x80` bit 3 = 1), `PLOT x,y,c` se
  ponaša kao `PIXEL`; `LINE x1,y1,x2,y2` i `CIRCLE x,y,r` prelaze na hi-res
  koordinate piksela `x` 0–255, `y` 0–207, `r` 0–207 i upaljuju piksele
  (kružnice se isecaju na ivicama ekrana). Sa bitom 3 = 0 sve tri zadržavaju
  postojeće ponašanje 64×48 blok grafike.
- `COLOR bg,fg` čuva bit 3, pa menja boje hi-res ćelija bez izlaska iz
  bitmap režima.
- Ulazi: `HIRES 0x8430`, `PIXEL 0x8434`.

### Flash-disk skladište (R9/R11, ROM C)

Galaksija 2.0 dodaje flash/EEPROM disk na I/O portovima **`0x84–0x88`**
(64 KB / 256 × 256-bajtnih sektora u referentnom emulatoru; protokol adresira
do 512 KB / 2.048 sektora). Originalne kasetne naredbe `SAVE` i `OLD` ostaju
potpuno netaknute.

| Port | Naziv | Pristup | Opis |
| --- | --- | --- | --- |
| `0x84` | `DISK_DATA` | R/W | Bajt na `(sector, offset)`, automatski uvećava `offset` (`255→0` prelazi na sledeći sektor) |
| `0x85` | `DISK_OFFSET` | R/W | Pozicija bajta `0–255` unutar tekućeg sektora |
| `0x86` | `DISK_SEC_L` | R/W | Donji bajt broja sektora (bitovi `0–7`) |
| `0x87` | `DISK_SEC_H` | R/W | Gornji bitovi broja sektora (`8–10`) |
| `0x88` | `DISK_CTRL` | W/R | Čitanje: bit 0 spreman, bit 1 upisiv, bit 2 zauzet, bit 3 greška, bitovi 4–7 kapacitet (`0`=64 KB, `1`=128 KB, `2`=256 KB, `3`=512 KB). Upis: `0x00` reset pokazivača i greške, `0x01` brisanje sektora (`0xFF`), `0x02` commit/sync |

Sektori 0–1 čuvaju ravan direktorijum od 32 ulaza (16 bajtova po ulazu: ime 8
velikih slova dopunjeno razmacima, zastavica `0x01`, rezervisano, adresa
učitavanja LE `0x2C36`, dužina LE, početni sektor LE). Sadržaj diska opstaje
posle reseta procesora i posle isključivanja napajanja (na RP2040 ploči
`0x02` commit upisuje prljave blokove od 4 KB u poslednjih 64 KB fleša, a
slika se učitava pri podizanju; host buildovi je drže u RAM-u).

```basic
10 PRINT "ZDRAVO"
DSAVE "ZDRAVO"             : REM snima BASIC program 0x2C36..(0x2C38)
NEW
DIR                        : REM prikazuje snimljene fajlove i veličinu
DLOAD "ZDRAVO"             : REM učitava nazad u 0x2C36..
RUN
ERASE "ZDRAVO"             : REM briše ulaz iz direktorijuma
```

- Imena su 1–8 karaktera pod navodnicima (pretvaraju se u velika slova).
- Nepostojeća/neispravna imena, pun disk ili preveliki programi vraćaju `WHAT?`.
- Ulazi u ROM C: `DSAVE 0x8420`, `DLOAD 0x8424`, `DIR 0x8428`, `ERASE 0x842C`.

### Učitavanje `.gtp` datoteke
- U web TV-u: **Load .GTP**, izaberi datoteku iz `GALAKSIJA2/SOFTWARE/`
  (uključeno je 57 klasičnih programa + `AYTEST.GTP` test zvuka +
  `BitmapDemo.gtp` hi-res bitmap demo + `JumpingJack2.gtp` i
  `TetrisPlus2.gtp`, remake verzije sa bojama i zvukom + `FlappyBird2.gtp` +
  `JetpackJoyride.gtp`) ili `GALAKSIJA2/SOFTWARE 2.0/` (2.0 programi
  `AYTEST.GTP`, `BitmapDemo.gtp`, `JumpingJack2.gtp`, `TetrisPlus2.gtp`,
  `FlappyBird2.gtp` i `JetpackJoyride.gtp`), ili sopstveni `.gtp`.
- `BitmapDemo.gtp` (gradi ga `tools/make_bitmap_demo.py`, samo stdlib)
  uključuje hi-res bitmap režim u boji (port `0x80` = 9), puni atribute
  obojenim trakama, puni bitmap RAM šahovskom tablom od 1 piksela i crta
  "GALAKSIJA 2.0" fontom 8×13; BRK briše ekran, vraća kursor na vrh i
  uspostavlja tekstualni režim/atribute uz `READY` prompt.
- `JumpingJack2.gtp` je originalni Jumping Jack prerađen za Galaksiju 2.0:
  obojeno polje po redovima, šareni lik igrača i trokanalna YM2149 muzika +
  zvučni efekti. `AYTEST.GTP` je kratak YM2149 test ton.
- `FlappyBird2.gtp` je originalna igra napravljena za Galaksiju 2.0 (izvor:
  `tools/make_flappy.py`): 64x48 blok-grafika sa plavim nebom, mint cevima,
  oker tlom i žuto/koralnom pticom (3-band atributi drže boje ptice i cevi
  razdvojenim u zajedničkim ćelijama); SPACE ili strelica gore = mahanje,
  SPACE = ponovni početak, BRK izlazi na `READY` na vrhu i vraća atribute/AY
  stanje; YM2149
  kanal A zvučni efekti za mahanje, poen i sudar; naslovna strana, HUD sa
  poenima i GAME OVER ekran.
- `JetpackJoyride.gtp` je originalna igra napravljena za Galaksiju 2.0
  (izvor: `tools/make_jetpack.py`): 64x48 blok-grafika laboratorijskog terena
  sa plafonskom gredom, linijama zidova i žuto-crnim opasnim podom, cijan-belim
  električnim zapperima sa plafona i poda, zlatnim novčićima i velikim Barry
  likom sa jetpack-om u više boja i treperavim plamenom; drži SPACE ili
  strelicu gore za mlaz (pusti da padaš), izbegavaj zappere, skupljaj novčiće,
  HUD sa poenima i ikonom novčića, naslov / GAME OVER / SPACE ponovni početak,
  YM2149 kanal A motorna tutnjava + zvučni efekti za novčić/poen/sudar; BRK
  izlazi i vraća atribute/AY.
- `TetrisPlus2.gtp` je originalni Tetris Plus (1988, Dragoljub Obradivić)
  prerađen za Galaksiju 2.0: obojeno polje/UI (port `0x80` 3-band režim +
  atributi) sa jednom stalnom punom bojom po tetrominu (I cijan, O žuta,
  T ljubičasta, S zelena, Z crvena, J plava, L narandžasta) koja se ne menja
  dok figura pada/pomera/rotira, ostaje na zaključanim blokovima i prikazuje
  se i u NEXT pregledu; trokanalna YM2149 muzika **Korobeiniki (Tetris
  tema)** sa basom/harmonijom koja održava ritam i dok traju zvučni efekti;
  SFX za pomeranje, rotaciju, brzi pad, zaključavanje, brisanje linije, nivo
  i kraj igre. BRK izlazi na `READY` na vrhu i vraća originalne atribute,
  port 0x80 i AY stanje.
- Pregledač parsira GTP blokove (stari jednostruki i moderni višestruki),
  upisuje RAM preko USB protokola, briše ekran/vraća kursor i pokreće BASIC
  warm start (`0x0317`), a zatim ukucaš `RUN` + `Enter`.
- Alati za `.GTP` iz zajednice: `bin2gtp` / `gtp2wav` iz `jl-uboot-tool` i
  `mejs/galaksija`; vidi i `z88dk` cilj za Galaksiju.

### Provera kompatibilnosti sa Galaksijom 1
Pre nego što proglasiš program/izmenu firmvera završenom, proveri:
1. Podiže se direktno na originalni `@'READY` (bez boot animacije).
2. `PRINT 1+1` → `2`; unos programa/LIST/RUN radi.
3. Učitaj i pokreni bar jedan pravi `.gtp` iz `SOFTWARE/`.
4. Radi i stari put bez boje ako si dirao video/atribute
   (`OUT (0x80),A` sa bitom 0 = 0 daje mono prikaz).

---

## 7. Stanje implementacije

Svi dokumentovani v1 zahtevi (R1–R13) su implementirani:
- `SOUND`/`PLAY` (ROM C `0x8400`/`0x8800`), `COLOR`/`PLOT`/`LINE`/`CIRCLE`
  (ROM C `0x9000`–`0x9C00`) i `HIRES`/`PIXEL` (ROM C `0x8430`/`0x8434`) —
  vidi §5 i §6.
- Portovi flash diska `0x84–0x88` i `DSAVE`/`DLOAD`/`DIR`/`ERASE` — vidi §6.
- Hi-res bitmap režim preko porta `0x80` bit 3 i bitmap RAM-a
  `0xE600–0xFFFF` — vidi §4.
- Video opseg je konačan na `0xE000–0xFFFF` (atributi boje + bitmap RAM).

Buduće ekstenzije prate `docs/SPEC.md` i `AGENTS.md`: prvo specifikuj
hardverski vidljivi interfejs, implementiraj ga u jezgru emulatora i dodaj
Z80 test usklađenosti.

---

## 8. Autori i izvori

**Posebno hvala Voju Antoniću — legendi Galaksije.**

- **Originalna Galaksija** (1983), ROM A/B i BASIC: dizajnirao **Voja
  Antonić**. Galaksija Plus ROM-C i izvori monitora su iz arhiva zajednice.
- **ROM A / ROM B binarni fajlovi** (u `assets/`) su izvučeni iz
  [MiSTer-devel/Galaksija_MiSTer](https://github.com/MiSTer-devel/Galaksija_MiSTer)
  (`roms/ROM1.hex`, `roms/ROM2.hex`), MIT FPGA jezgro autora **Hrvoja
  Čavraka**, originalno portovano sa MiST jezgra autora **Gehstocka**.
- **Podaci fonta** (`web/font8.bin`, `assets/font8.bin`) dolaze iz tabele
  `FONT8_1bit` u
  [rpsubc8/ESP32TinyGalaksija](https://github.com/rpsubc8/ESP32TinyGalaksija)
  (zasnovano na x86 emulatoru autora **Miodraga Jevremovića, Tomaža Šolca i
  Petera Bakote**), izvedeno iz originalnog karakter ROM-a Galaksije.
- **Klasične igre:** 57 klasičnih `.gtp` programa u `assets/software/` dolazi
  sa **RetroSpec — ex-YU Računalniška Scena** Galaksija arhive koju održava
  **Tomaž Šolc („Tomcat”)**:
  [Galaksija_list.php](https://retrospec.elite.org/users/tomcat/yu/Galaksija_list.php).
  Originalni autori i napomene su navedeni u naslovnom/help ekranu svakog
  programa (npr. `TetrisPlus.gtp` je „PROGRAM BY DRAGOLJUB OBRADOVIĆ”,
  21.7.1988). `TetrisPlus2.gtp` i `JumpingJack2.gtp` su izmenjene verzije tih
  originalnih programa sa Galaksija 2.0 dodacima za boju i zvuk;
  `FlappyBird2.gtp`, `JetpackJoyride.gtp`, `BitmapDemo.gtp` i `AYTEST.GTP` su
  napravljeni za ovaj projekat (`tools/make_bitmap_demo.py` gradi BitmapDemo.gtp
  samo stdlib-om; `tools/make_flappy.py` i `tools/make_jetpack.py` grade
  FlappyBird2.gtp i JetpackJoyride.gtp uz SkoolKit).
- **Drugi projekti/biblioteke:**
  - [superzazu/z80](https://github.com/superzazu/z80) — MIT Z80 emulator jezgro
  - [Raspberry Pi Pico SDK](https://github.com/raspberrypi/pico-sdk) i
    [TinyUSB](https://github.com/hathach/tinyusb) — build RP2040 firmvera
  - [DigitalVS/Galaksija-Resources](https://github.com/DigitalVS/Galaksija-Resources)
    — MIT, Vitomir Spasojević (DigitalVS): izvori ROM-a, generator znakova,
    `Bin2Gtp` autora **Tomaža Šolca**, monitor autora **Voje Antonića** i
    referenca za G2024 YM2149 zvučnu ekspanziju
  - [nikp123/Galaksija-Emulator](https://github.com/nikp123/Galaksija-Emulator)
    — referenca za emulator (zasnovano na
    [emulator.galaksija.org](https://emulator.galaksija.org/))
  - [SkoolKit](https://skoolkit.ca) autora **Richarda Dymonda** — alat za
    Z80 asembler/disasembler korišćen pri izradi 2.0 game patch-eva
  - **Galaksija zajednica:** [galaksija.org](http://galaksija.org/) forum i
    [galaksija.net](http://galaksija.net/) / RetroSpec arhive.
