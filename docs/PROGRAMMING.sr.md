# Programiranje Galaksije 2.0

Ovaj priručnik opisuje pisanje programa za referentni emulator Galaksije 2.0.
Prvi deo (§1–§5) je praktičan kurs BASIC programiranja sa primerima koji rade na
Galaksiji 2.0; zatim sledi hardverski opis mašine i 2.0 proširenja (§6–§13).
Opisuje šta radi **trenutno**; svi dokumentovani v1 zahtevi su implementirani.
Pre dodavanja nove hardverski vidljive osobine pročitaj `docs/SPEC.md` i
`docs/REQUIREMENTS.md`.

---

## 1. Prvi koraci: programiranje u BASIC-u

Na `READY` promptu radiš na dva načina:

- **Komandni režim** — naredba bez broja linije izvršava se odmah posle RET (npr. `PRINT 2+2` ispisuje `4`).
- **Programski režim** — linija koja počne brojem (npr. `10 PRINT "ZDRAVO"`) pamti se pod tim brojem i ne izvršava se. Program pokrećeš sa `RUN` + RET; linije se izvršavaju od najmanje ka najvećoj.

Program se kuca **velikim slovima** (originalni karakter ROM nema mala slova). Na originalnoj tastaturi Č, Ć, Ž, Š su SHIFT+X/C/Z/S (u web TV-u ih kucaš normalno). Znak `"` se ne može upisati unutar teksta između navodnika; koristi `CHR$(34)`.

### Prvi program

Otkuci sledeće dve linije, pa `RUN`:

```basic
10 PRINT "ZDRAVO, GALAKSIJA!"
20 PRINT "MOJ PRVI PROGRAM"
RUN
```

Na ekranu se pojavljuje:

```text
ZDRAVO, GALAKSIJA!
MOJ PRVI PROGRAM
READY
```

`READY` ispisuje sam računar kada je program završio i spreman je za sledeću komandu.

### Brojevi linija, LIST, NEW, EDIT i brisanje

- Brojevi linija određuju redosled (ne moraju biti uzastopni); ostavi praznine (10, 20, 30...) za umetanje linije 15.
- Isti broj linije zamenjuje staru liniju; samo broj + RET briše liniju.
- `LIST` prikazuje program; `LIST 20` od linije 20. `RUN` pokreće od početka; `RUN 20` od linije 20. `NEW` briše program (ne i ekran/promenljive).
- `EDIT 20` ispravlja liniju 20: strelice levo/desno pomeraju kursor, DEL briše znak desno, kucanje ubacuje, RET pamti, BRK odustaje.
- BRK prekida program (`BREAK <linija>` + `READY`); DEL ga zaustavlja dok je pritisnut.
- Linija ima najviše četiri reda ekrana (~128 znakova). Naredbe u istoj liniji razdvajaj sa `:`; `GOTO`/`CALL` ciljaju samo početak linije.

### Komentari

Linija koja počinje uzvičnikom `!` je komentar i računar je preskače:

```basic
10 ! OVO JE KOMENTAR
20 PRINT "PROGRAM RADI"
30 ! KRAJ
RUN
```

Ako komentar ide iza naredbe u istoj liniji, pre `!` obavezno stavi dvotačku: `20 A=1 : ! KOMENTAR`. Bez dvotačke (`20 A=1 ! KOMENTAR`) računar prijavljuje `WHAT?`.

### Poruke o grešci

- `WHAT?` — pogrešna sintaksa/nepoznata naredba; ispisuje liniju sa `?` na mestu greške.
- `HOW?` — nepostojeća linija u `GOTO`/`CALL`, broj van opsega, aritmetičko prekoračenje ili previše ugnježdenih `CALL`-ova.
- `SORRY` — nema dovoljno memorije za program, nizove ili stringove.

I 2.0 grafičke/zvučne naredbe daju `WHAT?` za neispravan argument; program se zaustavlja i ostaje u memoriji.

---

## 2. Brojevi, promenljive i tekst

### Brojevi i računanje

Galaksija BASIC računa sa realnim brojevima na oko šest značajnih cifara; decimalni deo se piše tačkom (`.`). Množenje se piše zvezdicom (`*`): `(2+3)*(4+1)` je ispravno, a `(2+3)(4+1)` daje `WHAT?`. Primeri u komandnom režimu:

```basic
PRINT 2+3*4
PRINT (2+3)*4
PRINT 7/2
PRINT 1/3
PRINT INT(7/2)
PRINT INT(-2.9)
PRINT &FF
```

```text
 14
 20
 3.5
 .333333
 3
-3
 255
```

Pozitivni brojevi imaju vodeći razmak (mesto za minus), a brojevi između -1 i 1 nemaju vodeću nulu. Van opsega -999999 do 999999 koristi se eksponencijalni zapis (`PRINT 1000000` → `1E+06`). `&` označava heksadecimalni broj: `&FF` je 255. `INT(x)` zaokružuje naniže (najveći ceo broj ≤ x): `INT(2.9)` je `2`, `INT(-2.9)` je `-3`.

### Promenljive i INPUT

Numeričke promenljive su pojedinačna slova `A`–`Z`. Važno: na početku (i posle `NEW`) numeričke promenljive i elementi niza nisu nula, nego `0.5` — zato im pre upotrebe dodeli početnu vrednost. Primer:

```basic
10 HOME
20 S=370
30 V=800
40 T=S/V
50 PRINT "VREME (SATI):";T
60 PRINT "VREME (MINUTI):";T*60
RUN
```

```text
VREME (SATI): .4625
VREME (MINUTI): 27.75
```

`INPUT` zaustavlja program, ispiše `?` i čeka broj + RET; možeš uneti i izraz (npr. `2+3`). Primer:

```basic
10 HOME
20 PRINT "KOLIKO KILOMETARA?"
30 INPUT S
40 PRINT "KOLIKO SATI?"
50 INPUT T
60 PRINT "BRZINA JE";S/T;" KM/H"
RUN
```

Ako uneseš `120`, pa `2`, dobijaš:

```text
KOLIKO KILOMETARA?
?120
KOLIKO SATI?
?2
BRZINA JE 60 KM/H
```

### PRINT: tekst, brojevi i pozicija na ekranu

- `PRINT "TEKST"` ispisuje tekst i prelazi u novi red; `PRINT` sam ispisuje prazan red.
- `PRINT A;B` spaja vrednosti neposredno (brojevi nose svoj razmak/minus); `PRINT A,B` prebacuje u kolone 8, 16, 24.
- `PRINT "A";` na kraju ne prelazi u novi red.
- `PRINT AT adresa, "TEKST";` ispisuje na `adresa = red*32 + kolona` (0–511); `;` na kraju čuva ostatak reda.

```basic
10 HOME
20 PRINT "IME","RAZMER","OCENA"
30 PRINT "ANA",5.5,4
40 PRINT "MARKO",7,5
RUN
```

```text
IME     RAZMER  OCENA
ANA      5.5     4
MARKO    7       5
```

```basic
10 HOME
20 PRINT AT 0,"GORE";
30 PRINT AT 32,"DRUGI RED";
40 PRINT AT 150,"USRED REDA";
RUN
```

`AT 0` je početak prvog reda, `AT 32` drugog, a `AT 150` peti red (red 4), kolona 22.
`HOME` briše ekran i vraća kursor u gornji levi ugao. `HOME n` (1–512) štiti prvih `n` znakovnih mesta od skrolovanja (npr. `HOME 64` prva dva reda; `HOME 512` isključuje spori skrol); običan `HOME` poništava zaštitu.

### Slučajni brojevi i matematičke funkcije

`RND` daje slučajan broj u [0,1). Kockica 1–6 je `INT(RND*6)+1`, a opšta formula za cele brojeve `[A,B)` je `INT(RND*(B-A)+A)`:

```basic
10 HOME
20 PRINT "KOCKICA:";INT(RND*6)+1
30 PRINT "KOCKICA:";INT(RND*6)+1
RUN
```

Svako pokretanje daje drugačije brojeve (na primer `KOCKICA: 4` i `KOCKICA: 2`).

Dostupne su i `ABS(x)`, `SQR(x)`, `SIN(x)`, `COS(x)`, `LN(x)`, `EXP(x)`, `POW(x,y)` i konstanta `PI`; npr. `SQR(9)` → `3`, `ABS(-7)` → `7`, `PI` → `3.14159`.

### Alfanumerici (tekstualni nizovi)

Za tekst postoje dve fiksne promenljive, `X$` i `Y$` (najviše 16 znakova). `CHR$(n)` pravi znak koda `n` (0–255), a `+` spaja tekstove:

```basic
10 HOME
20 X$="GALA"+CHR$(75)+"SIJA"
30 Y$=" 2.0"
40 X$=X$+Y$
50 PRINT X$
RUN
```

```text
GALAKSIJA 2.0
```

Ako se promenljiva kojoj dodeljuješ pojavljuje i sa desne strane, mora biti **na samom početku** izraza: `X$=X$+Y$` radi, `X$=Y$+X$` ne.

Stringovi se porede sa `EQ` (isti znakovi na istim mestima i ista dužina):

```basic
10 HOME
20 X$="42"
30 Y$="42"
40 IF EQ X$,Y$ PRINT "ISTI": ELSE PRINT "RAZLICITI"
50 PRINT VAL(PTR X$)+1
RUN
```

```text
ISTI
 43
```

`VAL(PTR X$)` tumači string kao brojni izraz (`"42"` → 42, pa `+1` daje 43).
Za više tekstova koristi string-niz `X$(I)`: `ARR$(n)` rezerviše `n` stringova od po 16 znakova, indeksi 0–`n-1`:

```basic
10 HOME
20 ARR$(3)
30 X$(0)="NULA"
40 X$(1)="JEDAN"
50 X$(2)="DVA"
60 PRINT X$(0)
70 PRINT X$(1)
80 PRINT X$(2)
RUN
```

```text
NULA
JEDAN
DVA
```

### Numerički nizovi

Numerički niz `A(I)` ne deklariše se; elementi `A(0)`, `A(1)`... zauzimaju po 4 bajta. `PRINT MEM` daje slobodne bajtove za niz, a `PRINT MEM/4` približan broj elemenata. Primer:

```basic
10 HOME
20 A(0)=10
30 A(1)=20
40 A(2)=30
50 PRINT A(0);A(1);A(2)
RUN
```

```text
 10 20 30
```

Indeksi počinju od nule; `A(0)` i `A` su različite stvari.

### Podaci u programu: TAKE i #

Umesto da svaki podatak unosiš pomoću `INPUT`, možeš ga upisati u linije koje počinju znakom `#`, a naredbom `TAKE` preuzeti vrednosti redom u promenljive. Podaci su razdvojeni zarezima:

```basic
10 HOME
20 TAKE A,B,X$
30 PRINT "A=";A;" B=";B
40 PRINT "TEKST=";X$
50 STOP
100 # 10,20,"GALAKSIJA"
RUN
```

```text
A= 10 B= 20
TEKST=GALAKSIJA
```

Linija `#` može biti bilo gde. `TAKE` pamti gde je stao; `TAKE 0` vraća na početak prve `#` linije (`RUN` to radi automatski), a `TAKE n` postavlja na liniju `n` ili prvu sledeću `#` liniju. Nedostatak podataka je greška; višak se ignoriše.

### Za radoznale: BYTE, WORD, MEM, PTR i USR

- `BYTE(adresa)` čita bajt, `BYTE adresa,vrednost` ga upisuje; `BYTE 10240,65` upisuje `A` na početak ekrana (10240 = `0x2800`), a `PRINT CHR$(BYTE(10240))` ga ispisuje.
- `WORD(adresa)` čita 16-bitnu reč, `WORD adresa,vrednost` je upisuje (`WORD 20480,12345` i `PRINT WORD(20480)` daju ` 12345`). Upisuj samo na poznate adrese — pogrešan upis može da pokvari program.
- `MEM` daje slobodne bajtove za niz (`PRINT MEM/4`); `PTR X$` vraća adresu stringa; `USR(adresa)` poziva mašinski kod (nije potreban za običan BASIC).

---

## 3. Uslovi, petlje i potprogrami

### IF...ELSE i GOTO

U Galaksija BASIC-u **nema `THEN`**. Uslovna naredba ima oblik:

```basic
IF uslov naredba : ELSE naredba
```

Ako je uslov tačan, izvršava se naredba posle `IF`; ako nije, izvršava se naredba posle `ELSE`. Ako `ELSE` izostaviš, pri netačnom uslovu računar samo prelazi na sledeću liniju. Dvotačku pre `ELSE` je najbolje da uvek napišeš (radi i u oblicima gde nije obavezna, i sprečava zabunu).

Uslovi koriste `=`, `<` i `>`. Logički izraz ima vrednost 1 ako je tačan, inače 0, pa se `AND` dobija množenjem, a `OR` sabiranjem:

```basic
10 IF (X>Y)*(Z>2) PRINT "USLOV JE ISPUNJEN": ELSE PRINT "USLOV NIJE ISPUNJEN"
```

`GOTO n` prelazi na liniju `n` (ili `GOTO A` ako `A` sadrži broj linije); nepostojeća linija daje `HOW?`. Primer pita za brojeve dok ne uneseš 0:

```basic
10 HOME
20 PRINT "UNESI BROJ (0 ZA KRAJ)"
30 INPUT A
40 IF A=0 GOTO 90
50 IF A<0 PRINT "NEGATIVAN": ELSE PRINT "POZITIVAN"
60 PRINT "KVADRAT JE";A*A
70 GOTO 20
90 PRINT "KRAJ"
RUN
```

Sa unosima `-5`, `7`, `0` ekran izgleda ovako:

```text
UNESI BROJ (0 ZA KRAJ)
?-5
NEGATIVAN
KVADRAT JE 25
UNESI BROJ (0 ZA KRAJ)
?7
POZITIVAN
KVADRAT JE 49
UNESI BROJ (0 ZA KRAJ)
?0
KRAJ
```

`STOP` zaustavlja program i vraća `READY`. Da slika ostane na ekranu, napravi "mrtvu petlju" kao `50 GOTO 50` i prekini BRK-om.

### Petlje: FOR, TO, STEP, NEXT

`FOR I=1 TO N` ponavlja naredbe do `NEXT I` sa korakom 1; `STEP s` menja korak (može biti negativan za brojanje unazad). Vrednosti u `FOR`/`STEP` moraju biti cele (decimale se odsecaju). Primer:

```basic
10 HOME
20 INPUT N
30 FOR I=1 TO N
40 PRINT I;I*I
50 NEXT I
RUN
```

Za unos `5`:

```text
?5
 1 1
 2 4
 3 9
 4 16
 5 25
```

Brojanje unazad:

```basic
10 HOME
20 FOR I=5 TO 1 STEP -1
30 PRINT I
40 NEXT I
50 PRINT "KRAJ"
RUN
```

```text
 5
 4
 3
 2
 1
KRAJ
```

### Potprogrami: CALL i RETURN

`CALL n` poziva potprogram od linije `n`, a `RETURN` (ili `RET`) se vraća na liniju posle `CALL`-a. Potprogram ne sme slučajno da se izvrši u glavnom toku: posle glavnog dela stavi `STOP` (ili `GOTO` na mrtvu petlju) ili potprogram na kraj programa.

```basic
10 HOME
20 FOR I=1 TO 3
30 CALL 100
40 NEXT I
50 PRINT "KRAJ"
60 STOP
100 PRINT "POTPROGRAM";I
110 RETURN
RUN
```

```text
POTPROGRAM 1
POTPROGRAM 2
POTPROGRAM 3
KRAJ
```

Dubina ugnježdenih `CALL`-ova je ograničena na 13; `RETURN` bez odgovarajućeg `CALL`-a daje `HOW?`.

### Igra: pogodi broj

Spojimo `RND`, `INPUT`, `IF...ELSE` i `GOTO` u malu igru:

```basic
10 HOME
20 N=INT(RND*100)+1
30 PRINT "POGODI BROJ 1-100"
40 INPUT A
50 IF A=N PRINT "POGODIO SI!": GOTO 90
60 IF A<N PRINT "VECI JE": ELSE PRINT "MANJI JE"
70 GOTO 40
90 PRINT "KRAJ"
RUN
```

Ako je zamišljeni broj na primer 42, a ti uneseš 50, 20, 42, ekran pokazuje:

```text
POGODI BROJ 1-100
?50
MANJI JE
?20
VECI JE
?42
POGODIO SI!
KRAJ
```

Svako pokretanje bira novi broj; BRK prekida igru.

### Tastatura bez INPUT: KEY

`INPUT` čeka RET i kvari sliku, pa za igre postoji `KEY`. `KEY(n)` je 1 dok je taster `n` pritisnut, inače 0. `KEY(0)` čeka bilo koji taster i vraća kod; **mora u promenljivu** (`A=KEY(0)`), ne direktno u `IF`.

Kodovi tastera: 1–26 su slova A–Z, 27–30 strelice (gore, dole, levo, desno), 31 razmak, 32–41 cifre 0–9, a ostali znaci imaju kodove iz tabele u §7. Za slova i cifre `KEY(0)` vraća ASCII kod (A=65, 0=48), a za strelice 27–30.

```basic
10 HOME
20 PRINT "PRITISNI A"
30 IF KEY(1) GOTO 50
40 GOTO 30
50 PRINT "STIGLO A"
RUN
```

Kada pritisneš taster A, ispisuje se `STIGLO A`. Za strelicu gore možeš pisati `IF KEY(27) ...`, a za razmak `IF KEY(31) ...`.

---

## 4. Grafika i zvuk u BASIC-u

### Blok grafika: DOT i UNDOT

Ekran od 32×16 znakovnih ćelija istovremeno je i mreža od **64×48 blok-tačaka**: `x` ide od 0 do 63 s leva na desno, a `y` od 0 do 47 odozgo nadole. Naredba `DOT x,y` uključuje blok, a `UNDOT x,y` ga isključuje. U izrazu i u `IF` naredbi `DOT x,y` vraća 1 ako je tačka uključena, inače 0.

```basic
10 HOME
20 FOR I=0 TO 63
30 DOT I,0
40 DOT I,47
50 NEXT I
60 FOR J=1 TO 46
70 DOT 0,J
80 DOT 63,J
90 NEXT J
100 PRINT AT 36,"GALAKSIJA";
RUN
```

Program crta okvir oko ekrana i ispisuje `GALAKSIJA` u drugom redu (blok-znakovi dele video RAM sa znakovima, pa `PRINT AT` može da ih pregazi).

### Boja i blok grafika 2.0: COLOR, PLOT, LINE, CIRCLE

One rade na istoj 64×48 blok mreži; `COLOR` daje boje iz palete Jadran 16 (§9):

- `COLOR bg,fg` — `bg` i `fg` su 0–15; puni sve ćelije ekrana pozadinom `bg` i prednjom bojom `fg` i uključuje režim boje (isključuje 3-pojasni i desni-polovinski režim, ali čuva hi-res bitmap režim ako je uključen). Pozovi ga pre crtanja.
- `PLOT x,y,c` — `x` 0–63, `y` 0–47, `c` je 1 (upali) ili 0 (ugasi); isto kao `DOT`/`UNDOT` sa eksplicitnim `c`.
- `LINE x1,y1,x2,y2` — linija širine jednog bloka između dve tačke, upaljuje blokove.
- `CIRCLE x,y,r` — kružnica poluprečnika `r` (0–47), isečena na ivicama ekrana, upaljuje blokove.

```basic
10 HOME
20 COLOR 1,14
30 LINE 0,40,63,40
40 CIRCLE 12,12,8
50 LINE 40,36,50,20
60 LINE 50,20,60,36
70 PLOT 49,30,1 : PLOT 51,30,1
80 PRINT AT 40,"GALAKSIJA 2.0";
RUN
```

Dobijaš plavu pozadinu sa žutim tekstom i blokovima, sunce i kuću. Pogrešni argumenti (npr. `COLOR 20,0`) daju `WHAT?`.

### Hi-res bitmapa: HIRES i PIXEL

`HIRES 1` uključuje 256×208 bitmap režim u boji; `HIRES 0` vraća tekst/blok režim. U bitmap režimu:

- `PIXEL x,y,c` upisuje piksel (`x` 0–255, `y` 0–207, `c` = 1 upali / 0 ugasi). Radi i van bitmap režima, bez promene režima.
- `PLOT x,y,c`, `LINE x1,y1,x2,y2` i `CIRCLE x,y,r` automatski rade u hi-res koordinatama (x 0–255, y 0–207, r 0–207) i upisuju piksele.
- `COLOR bg,fg` menja boje ćelija (8×13 piksela), a u bitmap režimu ne ispisuje znakove; tekstualni video RAM se ne prikazuje dok se ne vratiš sa `HIRES 0`.

Dok je bitmap režim uključen, vidi se samo bitmapa (ne i `READY`/tekst), pa program koji uključi `HIRES 1` treba da završi sa `HIRES 0`. Primer:

```basic
10 HIRES 1
20 COLOR 0,15
30 FOR X=0 TO 255 STEP 4
40 PIXEL X,0,1
50 PIXEL X,207,1
60 NEXT X
70 LINE 0,0,255,207
80 CIRCLE 128,104,40
90 HIRES 0
100 HOME
110 PRINT "GOTOVO"
RUN
```

Program crta okvir po ivicama, dijagonalu i kružnicu, pa se vraća u tekst režim i ispisuje `GOTOVO` (crtanje petljom može da potraje nekoliko sekundi).

### Zvuk: SOUND i PLAY

YM2149 PSG se iz BASIC-a može kontrolisati na dva načina (detalji registara su u §10):

- `SOUND reg,data` upisuje `data` u registar `reg` (0–15) zvučnog čipa. Na primer, tihi ton kanala A od oko 440 Hz:

```basic
SOUND 0,180
SOUND 1,1
SOUND 8,15
SOUND 7,254
```

Utišaj kanal sa `SOUND 8,0`.

- `PLAY kanal,nota,trajanje` odsvira jednu notu: `kanal` je 0 (A), 1 (B) ili 2 (C); `nota` je MIDI broj 31–95 (G1–B6, A4 = 440 Hz); `trajanje` je u 50 Hz taktovima (20 ms po taktu, 0–32767). `PLAY` blokira BASIC dok nota ne završi, pa za melodiju koristi kratka trajanja; posle svake note sva tri kanala se utišavaju.

```basic
10 HOME
20 ! JEDNOSTAVNA MELODIJA
30 PLAY 0,60,15
40 PLAY 0,64,15
50 PLAY 0,67,15
60 PLAY 0,72,30
70 PRINT "KRAJ"
RUN
```

Za zvuk u web TV-u potrebno je jednom kliknuti na stranicu ili pritisnuti taster da pregledač dobije dozvolu za WebAudio (isto važi i za igre koje koriste `PLAY`/`SOUND`).

---

## 5. Čuvanje i učitavanje programa

Galaksija 2.0 ima flash-disk skladište sa naredbama u BASIC-u (detalji hardvera su u §11):

- `DSAVE "IME"` — snima tekući BASIC program na disk. Ime ima 1–8 znakova i pretvara se u velika slova. Snima se samo program, ne i vrednosti promenljivih niti sadržaj ekrana.
- `DLOAD "IME"` — učitava program sa diska u memoriju (zamenjuje tekući BASIC program).
- `DIR` — prikazuje sadržaj diska: ime i veličinu programa u bajtovima (na primer `TEST     16`).
- `ERASE "IME"` — briše program sa diska. Nepostojeće ime, prazno ime, ime duže od 8 znakova ili pun disk daju `WHAT?`.

Primer rada u praksi (linije 100 i 110 su program; ostalo su komande koje kucaš na `READY`):

```basic
100 HOME
110 PRINT "SNIMLJENO"
DSAVE "TEST"
NEW
DIR
DLOAD "TEST"
LIST
RUN
```

Posle `RUN` ekran prikazuje `SNIMLJENO`. Redosled je: upiši program, snimi ga, obriši program sa `NEW` (da vidiš da je zaista sačuvan), proveri `DIR`, učitaj ga sa `DLOAD`, po potrebi prikaži `LIST` i pokreni `RUN`.

Originalne kasetne naredbe `SAVE` i `OLD` ostaju netaknute za Galaksiju 1 i rad sa kasetofonom. U web TV-u se programi iz USB diska (`SOFTWARE/`) i `.gtp` datoteke učitavaju dugmetom **Load .GTP** (vidi §11).

### Brza referenca naredbi

| Naredba | Čemu služi |
|---|---|
| `PRINT izraz` | ispis teksta/broja; `,` tabulator, `;` spajanje, `;` na kraju bez novog reda |
| `PRINT AT adresa,tekst;` | ispis na poziciji `red*32+kolona` (0–511) |
| `INPUT A` / `INPUT X$` | unos broja odnosno stringa sa tastature |
| `IF uslov naredba : ELSE naredba` | uslovno izvršavanje (nema `THEN`) |
| `GOTO n` | skok na liniju `n` |
| `FOR I=a TO b STEP s` ... `NEXT I` | petlja (celi brojevi; `STEP` može biti negativan) |
| `CALL n` ... `RETURN` | poziv potprograma i povratak (`RET` je skraćenica) |
| `STOP` | zaustavlja program i vraća `READY` |
| `HOME` / `HOME n` | briše ekran / štiti prvih `n` znakovnih mesta od skrolovanja |
| `RND`, `INT(x)` | slučajan broj 0–1 i zaokruživanje naniže |
| `! tekst` | komentar (ceo red; iza naredbe prvo `:`) |
| `A(I)`, `ARR$(n)` / `X$(I)` | numerički niz i string-niz |
| `TAKE A,B,X$` / `# ...` | uzimanje podataka iz `#` linija |
| `KEY(n)` / `KEY(0)` | ispitivanje pritisnutog tastera / čekanje tastera |
| `DOT x,y`, `UNDOT x,y` | blok-tačka na 64×48 mreži |
| `COLOR bg,fg` | boje ekrana (0–15) |
| `PLOT x,y,c`, `LINE x1,y1,x2,y2`, `CIRCLE x,y,r` | blok grafika 64×48 (u bitmap režimu pikseli) |
| `HIRES 0/1`, `PIXEL x,y,c` | hi-res bitmap režim 256×208 i piksel |
| `SOUND reg,data`, `PLAY kanal,nota,trajanje` | YM2149 zvuk i note |
| `DSAVE`/`DLOAD`/`DIR`/`ERASE` | rad sa flash diskom |

---

## 6. Šta trenutno radi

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
§12.

---

## 7. Mapa mašine

| Opseg | Namena |
|---|---|
| `0x0000–0x0FFF` | ROM A (originalni OS / video rutina / BASIC) |
| `0x1000–0x1FFF` | ROM B (originalni dodatni BASIC, asembler, monitor) |
| `0x2000–0x27FF` | periferije; tasteri na `0x2000 + kod_tastera` |
| `0x2800–0x29FF` | video RAM: 512 znakova, po redovima 32×16 |
| `0x2A00–0x3FFF` | osnovni RAM Galaksije 1 (sistemske promenljive, BASIC program) |
| `0x4000–0x67FF` | dodatni RAM Galaksije 2.0: ukupno 16 KB SRAM na `0x2800–0x67FF` |
| `0x8000–0x9FFF` | ROM C, 8 KB EPROM ekstenzija Galaksije 2.0 (BASIC 2.0 naredbe) |
| `0xE000–0xE5FF` | atributi boje, 3 ravni (vidi §9) |
| `0xE600–0xFFFF` | hi-res bitmap RAM, 6.656 bajtova (32 bajta/red × 208 redova, vidi §9) |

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

## 8. Ekran i skup znakova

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

## 9. Režim boje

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

## 10. Zvuk — YM2149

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
SOUND 0,180
SOUND 1,1
SOUND 8,15
SOUND 7,254
PLAY 1,60,25
```

Prve četiri linije upisuju AY R0=180 i R1=1 (TP=436, ~440 Hz), R8=15
(jačina kanala A) i R7=254 (uključen samo ton A, bez šuma). Poslednja linija
pušta notu C4 na kanalu B u trajanju od 25 taktova (0,5 s), pa utišava sve
kanale.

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

ROM B je već povezan pri podizanju (kao i ROM C), pa naredba
`OUT port,vrednost` radi direktno na `READY` promptu:

```basic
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

## 11. Hardverski detalji, test programi i .gtp

### U BASIC-u
Praktični kurs BASIC-a je u §1–§5. Kratak test (podigni sistem ili klikni
**Reset** na web TV-u, pa na `READY` ukucaj):

```basic
10 PRINT "HELLO GALAKSIJA 2.0"
20 GOTO 10
RUN
```

Originalne BASIC naredbe (`PRINT`, `INPUT`, `IF/ELSE`, `FOR/NEXT`, `GOTO`,
`CALL/RETURN`, `DOT`, `UNDOT`, `HOME`, `LIST`, `SAVE`, `OLD`, ...) su skup
Galaksije 1; mala slova ne postoje u originalnom karakter ROM-u.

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

Ekran je 32×16 znakovnih ćelija sa **2×3 blok mrežom** (64×48 tačaka,
`x` 0–63, `y` 0–47); blok-znak je `0x80 | maska` (bit 0 gore-levo, 1
gore-desno, 2 sredina-levo, 3 sredina-desno, 4 dole-levo, 5 dole-desno).

```basic
COLOR 2,14
PLOT 10,10,1
PLOT 10,10,0
LINE 0,45,63,45
CIRCLE 32,24,10
```

- `COLOR bg,fg` (`bg`,`fg` 0–15, paleta §9) puni svih 512 ćelija sa
  `(bg<<4)|fg`, sekundarnu/tercijarnu ravan sa `fg` i upisuje port `0x80 = 1`
  (boja uključena, 3 pojasa i desna polovina isključeni; čuva bit 3).
- `PLOT x,y,c` (c=1 upali, 0 ugasi) pali/gasi blok (ne-blok ćelija prvo
  postaje `0x80`); `LINE x1,y1,x2,y2` crta Bresenham liniju; `CIRCLE x,y,r`
  (`r` 0–47) crta midpoint kružnicu isečenu na ivicama. Pogrešni argumenti
  daju `WHAT?`. Ulazi: `COLOR 0x9000`, `PLOT 0x9400`, `LINE 0x9800`,
  `CIRCLE 0x9C00`.

### BASIC 2.0 hi-res bitmap naredbe (ROM C)

```basic
10 HIRES 1
20 COLOR 0,15
30 PIXEL 10,10,1
40 PIXEL 10,10,0
50 PLOT 20,20,1
60 LINE 0,0,255,207
70 CIRCLE 128,104,40
80 HIRES 0
RUN
```

- `HIRES n`: `0` = tekst/blok režim u boji (port `0x80 = 1`), `1` = hi-res
  bitmap režim u boji (port `0x80 = 9`).
- `PIXEL x,y,c` (`x` 0–255, `y` 0–207, `c` 1/0) upisuje piksel u bitmap RAM
  (`0xE600–0xFFFF`) u bojama primarne ćelije; radi u oba režima bez promene
  porta `0x80`.
- Sa bitom 3 = 1, `PLOT x,y,c` postaje `PIXEL`, a `LINE` i `CIRCLE` rade u
  hi-res koordinatama (`x` 0–255, `y` 0–207, `r` 0–207), isečeno na ivicama;
  sa bitom 3 = 0 sve tri rade na 64×48 blok mreži. `COLOR` čuva bit 3.
  Pogrešni argumenti daju `WHAT?`. Ulazi: `HIRES 0x8430`, `PIXEL 0x8434`.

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
DSAVE "ZDRAVO"
NEW
DIR
DLOAD "ZDRAVO"
RUN
ERASE "ZDRAVO"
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

## 12. Stanje implementacije

Svi dokumentovani v1 zahtevi (R1–R13) su implementirani:
- `SOUND`/`PLAY` (ROM C `0x8400`/`0x8800`), `COLOR`/`PLOT`/`LINE`/`CIRCLE`
  (ROM C `0x9000`–`0x9C00`) i `HIRES`/`PIXEL` (ROM C `0x8430`/`0x8434`) —
  vidi §10 i §11.
- Portovi flash diska `0x84–0x88` i `DSAVE`/`DLOAD`/`DIR`/`ERASE` — vidi §11.
- Hi-res bitmap režim preko porta `0x80` bit 3 i bitmap RAM-a
  `0xE600–0xFFFF` — vidi §9.
- Video opseg je konačan na `0xE000–0xFFFF` (atributi boje + bitmap RAM).

Buduće ekstenzije prate `docs/SPEC.md` i `AGENTS.md`: prvo specifikuj
hardverski vidljivi interfejs, implementiraj ga u jezgru emulatora i dodaj
Z80 test usklađenosti.

---

## 13. Autori i izvori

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
