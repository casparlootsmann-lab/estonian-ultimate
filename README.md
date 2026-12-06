# estonian-ultimate

Claude Code'i oskus (skill) eesti keele kirjutamiseks ja kontrollimiseks.

## Mis see on

Claude kirjutab eesti keelt hästi, aga mitte veatult. Kõige sagedamad vead on need:

- **Väljamõeldud liitsõnad.** Näiteks `paiksekiir` (õige on `päikesekiir`) või `suuskaaslane`. Need näevad välja nagu päris sõnad, aga sõnaraamatus neid ei ole.
- **Tõlkekeel.** Inglise lause ülesehitus eesti sõnadega: „Toode omab garantiid“, „läbi äpi“, „meeskonna poolt tehtud“.
- **Vormistus.** Valed jutumärgid ("tekst" asemel „tekst“), suur algustäht nuppudel, vale mõttekriips.

Ükski keelemudel ei suuda oma eesti keelt ise usaldusväärselt kontrollida. Seepärast on oskuses kaks osa:

1. **Kirjutamise reeglid** (`SKILL.md`, osa 1). Claude loeb need enne, kui kirjutab eestikeelset teksti.
2. **Kontrollskript** (`scripts/check-all.py`). See kontrollib valmis teksti päris sõnaraamatute ja keeletööriistade abil.

Claude võtab oskuse kasutusele ise, kui kirjutad, tõlgid või kontrollid eestikeelset teksti. Eraldi käsku pole vaja.

## Kust info tuleb

Skript ei arva midagi ise. Iga kiht küsib vastust välisest allikast:

| Kiht | Allikas | Kus töötab | Mida leiab |
|---|---|---|---|
| 1. Hunspell | LibreOffice'i eesti õigekirjasõnastik `et_EE` | sinu arvutis | trükivead, puuduvad täpitähed |
| 2. EstNLTK | Tartu Ülikooli keeletööriistad (Vabamorf ja liitsõnade jagaja) | sinu arvutis | tundmatud sõnavormid; jagab iga liitsõna osadeks ja leiab sõna algvormi |
| 3. Ekilex | Eesti Keele Instituudi sõnaraamatute andmebaas (ekilex.ee). Sama andmebaas on Sõnaveebi taga, ÕS 2025 kaasa arvatud. | internetis | sõnad, mida ühestki sõnaraamatust ei leia. Ainult see kiht püüab kinni väljamõeldud liitsõnad. |
| 5. Ohumustrid | skripti sisse kirjutatud nimekiri | sinu arvutis | teadaolevad kirjavead (`varukopia` → `varukoopia`); kirillitsa täht ladina sõna sees (а/a, е/e, о/o) |
| 6. TartuNLP (valikuline) | Tartu Ülikooli grammatikaparandaja (api.tartunlp.ai) | internetis | grammatikavead lauses |

Kiht 4 on aeglane lugemine. Seda teeb Claude ise: ta loeb teksti lause kaupa ja kontrollib lause ülesehitust ja tähendust. Ükski tööriist seda ei tee.

## Kuidas see töötab

1. Skript võtab sinu teksti ja jagab selle sõnadeks.
2. Hunspell ja EstNLTK kontrollivad iga sõna sinu arvutis. See on kiire.
3. Kahtlased sõnad ja **kõik liitsõnad** lähevad Ekilexi. Liitsõnad lähevad alati, sest Hunspell võtab vastu peaaegu iga liitsõna, ka väljamõeldud.
4. Iga leid saab raskusastme selle järgi, mitu kihti sõna märkisid:
   - **CRITICAL**: 3 või enam kihti
   - **HIGH**: 2 kihti
   - **MEDIUM**: ainult Ekilex või ohumuster
   - **LOW**: ainult Hunspell või ainult morfoloogia
5. Lõpus tuleb väljumiskood:
   - `0`: puhas
   - `1`: leiti vigu
   - `2`: mõni kiht ei töötanud. See **ei ole** puhas tulemus.

MEDIUM ainult Ekilexist tähendab: „seda sõna pole sõnaraamatus märksõnana“. Eesti keeles saab liitsõnu vabalt moodustada, nii et ka õige, aga harv liitsõna võib siia sattuda. Vaata see Sõnaveebist (sonaveeb.ee) järele ja otsusta ise.

Nimed ja kaubamärgid märgitakse alati vigaseks. See on ootuspärane.

## Kasutamine käsurealt

```bash
C=~/.claude/skills/estonian-ultimate/scripts/check-all.py
python3 $C "Tere, kuidas läheb?"                  # tekst
python3 $C --words "päikesekiir paiksekiir"       # sõnade nimekiri
python3 $C --file tekst.txt                       # tekstifail
python3 $C --file index.html --extract-estonian   # eestikeelsed laused HTML-ist või JS-ist
python3 $C --gec --file tekst.txt                 # lisab kihi 6 (saadab kogu teksti TartuNLP-le)
python3 $C --selftest                             # kontrollib, kas skript ise töötab
```

## Paigaldamine (macOS)

1. Kopeeri oskus Claude Code'i:
   ```
   git clone https://github.com/casparlootsmann-lab/estonian-ultimate ~/.claude/skills/estonian-ultimate
   ```
2. Paigalda Hunspell ja eesti sõnastik:
   ```
   brew install hunspell
   mkdir -p ~/Library/Spelling
   curl -L -o ~/Library/Spelling/et_EE.dic https://raw.githubusercontent.com/LibreOffice/dictionaries/master/et_EE/et_EE.dic
   curl -L -o ~/Library/Spelling/et_EE.aff https://raw.githubusercontent.com/LibreOffice/dictionaries/master/et_EE/et_EE.aff
   ```
3. Paigalda EstNLTK:
   ```
   pip3 install "estnltk>=1.7.4"
   ```
4. Hangi tasuta Ekilexi võti. Logi sisse aadressil https://ekilex.ee, ava oma profiil ja loo võti. Siis:
   ```
   echo 'export EKILEX_API_KEY="sinu-võti"' >> ~/.zshrc
   ```
   Ava uus terminaliaken.
5. Kontrolli:
   ```
   python3 ~/.claude/skills/estonian-ultimate/scripts/check-all.py --selftest
   ```
   Kõik read peavad olema `PASS`.
6. Käivita Claude Code uuesti. Oskuse nimi on `estonian-ultimate`.

Uuendamine: `cd ~/.claude/skills/estonian-ultimate && git pull`

Windowsis on sammud 2 ja 4 teistsugused. Skript otsib sõnastikku kaustast `~/Library/Spelling/`.

## Privaatsus

- Kihid 1, 2 ja 5 töötavad ainult sinu arvutis.
- Kiht 3 saadab ekilex.ee-le üksikuid sõnu, mitte lauseid.
- Kiht 6 (`--gec`) saadab **kogu teksti** aadressile api.tartunlp.ai. Ära kasuta seda privaatse teksti, kliendi teksti ega paroolide peal.

## Piirangud

- Skript leiab valed **sõnad**. Valet **lauset** see ei näe. Selleks on kirjutamise reeglid ja aeglane lugemine.
- Õige sõna vales tähenduses läbib kõik kihid.
- „Puhas“ tähendab ainult seda, et valesid sõnu ei leitud.
