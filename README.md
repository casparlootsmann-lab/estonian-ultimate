# estonian-ultimate

Claude Code'i skill, mis aitab Claude'il paremini eesti keelt kirjutada.

Claude kipub eesti keeles tegema kolme sorti vigu. Ta mõtleb välja liitsõnu, mida pole olemas, näiteks „paiksekiir“ päris sõna „päikesekiir“ asemel. Ta tõlgib inglise keelest otse ja tulemus on „Toode omab garantiid“ või „läbi äpi“. Ja ta ajab sassi vormistuse: valed jutumärgid, suured tähed nuppudel jne.

Skillis on kaks osa. `SKILL.md` on reeglid, mida Claude loeb enne eesti keeles kirjutamist. `scripts/check-all.py` on skript, mis käib valmis teksti läbi ja otsib sõnu, mida sõnaraamatus pole.

Kui skill on paigaldatud, võtab Claude selle ise kasutusele iga kord, kui on vaja eesti keeles midagi kirjutada või kontrollida.

## Kust skript info saab

Skript kontrollib iga sõna mitmest kohast:

- **Hunspell** koos LibreOffice'i eesti sõnastikuga leiab trükivead. Töötab sinu arvutis.
- **EstNLTK** on Tartu Ülikooli keeletööriist. See leiab sõna algvormi ja jagab liitsõnad osadeks. Töötab samuti sinu arvutis.
- **Ekilex** on Eesti Keele Instituudi sõnaraamatute andmebaas, sama, mis on Sõnaveebi taga. Skript küsib sealt üle kõik kahtlased sõnad ja kõik liitsõnad. Just see leiab väljamõeldud liitsõnad, sest Hunspell laseb need tavaliselt läbi.
- Lisaks on skriptis nimekiri tuntud kirjavigadest. Samuti kontrollib skript, et ladina tähtedega sõna sees poleks vene tähte (а ja a näevad välja ühesugused).
- Soovi korral saab teksti saata ka TartuNLP grammatikaparandajale (`--gec`).

Lauseehitust ja tähendust ükski neist ei kontrolli. Selle jaoks on reeglid.

## Paigaldamine (Mac)

1. Kopeeri skill Claude Code'i:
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
4. Tee endale tasuta Ekilexi võti: logi sisse aadressil https://ekilex.ee, ava oma profiil ja loo võti. Siis:
   ```
   echo 'export EKILEX_API_KEY="sinu-võti"' >> ~/.zshrc
   ```
   Ava uus terminaliaken.
5. Kontrolli, kas kõik töötab:
   ```
   python3 ~/.claude/skills/estonian-ultimate/scripts/check-all.py --selftest
   ```
   Kõik read peavad olema `PASS`.
6. Käivita Claude Code uuesti.

Uuendamiseks: `cd ~/.claude/skills/estonian-ultimate && git pull`

## Kasutamine käsurealt

Skripti saab kasutada ka ilma Claude'ita:

```bash
C=~/.claude/skills/estonian-ultimate/scripts/check-all.py
python3 $C "Tere, kuidas läheb?"                  # tekst
python3 $C --words "päikesekiir paiksekiir"       # sõnad
python3 $C --file tekst.txt                       # fail
python3 $C --file index.html --extract-estonian   # eestikeelne tekst HTML-ist
```

Kui skript märgib sõna, mis on sinu arvates õige, vaata see Sõnaveebist (sonaveeb.ee) järele. Eesti keeles saab liitsõnu vabalt moodustada, nii et harva kasutatav õige liitsõna võib ka vahele jääda. Nimed märgitakse alati.

## Privaatsus

Ekilexi lähevad ainult üksikud sõnad. `--gec` saadab kogu teksti Tartu Ülikooli serverisse, nii et ära kasuta seda privaatse teksti peal.
