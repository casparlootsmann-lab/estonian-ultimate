# estonian-ultimate

Claude Code'i skill eesti keele jaoks.

See annab Claude'ile reeglid, kuidas eesti keeles kirjutada. Lisaks on seal skript, mis kontrollib valmis teksti. Skript otsib trükivigu ja sõnu, mida sõnaraamatus pole. Selleks kasutab see Hunspelli, Tartu Ülikooli EstNLTK-d ja Eesti Keele Instituudi sõnaraamatuid (Ekilex).

Claude kasutab skilli ise, kui on vaja eesti keeles kirjutada või teksti kontrollida.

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
