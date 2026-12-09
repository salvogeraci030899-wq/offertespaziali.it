# Pubblicazione automatica su Instagram e Threads

Ogni giorno alle 09:00 il workflow **Pubblica sui social** (`.github/workflows/social.yml`)
prende le schede nuove di `index.html` — prima gli errori di prezzo di oggi,
poi le offerte più scontate (max 6 foto) — e le pubblica in un carosello su
Instagram **offertespaziali.it** e su Threads **offertespaziali.it**, con foto,
testo e link al sito. Niente pubblicazione su salvo.grc, mai.

**Prezzi nelle foto, link solo in bio.** Ogni foto del carosello ha il prezzo
sovraimpresso in una banda scura in basso (prezzo grande + prezzo vecchio
barrato e sconto, es. "6,63 €" e "invece di 19,08 € · −65%"): lo script
genera queste immagini con Pillow e le salva in `img/social/`, e il workflow
le pubblica su GitHub Pages **prima** di pubblicare il post, perché Meta le
scarica da lì. Instagram **non permette link cliccabili nella didascalia**
(limite di Instagram, non aggirabile): il link al sito è nella bio del
profilo (già impostato) e la didascalia riporta l'indirizzo del sito in
testo in chiaro + i prezzi di ogni slide. Su Threads il link nel testo è
cliccabile.

I token si rinnovano da soli ogni domenica con il workflow
**Rinnova i token social** (`.github/workflows/social-refresh.yml`): vedi
"Come funziona il rinnovo" in fondo. **Prima di tutto questo, però, servono
i passaggi qui sotto, che solo Salvatore può fare nel suo account Meta.**
Senza di essi i workflow girano ma non pubblicano niente (e lo scrivono nel log).

> ⚠️ Niente token in file, commit, chat o log: i token vanno **solo** nei
> Secret del repo (Settings → Secrets and variables → Actions → Secrets).
> Gli script non stampano mai i token interi.

---

## Secret e variabili da creare

Repo → Settings → Secrets and variables → Actions → scheda **Secrets**
(New repository secret). Variabili nella scheda **Variables**.

| Nome | Tipo | Valore |
|---|---|---|
| `IG_USER_TOKEN` | Secret | Token utente Facebook long-lived (passo 3) |
| `IG_PAGE_TOKEN` | Secret (facoltativo) | Token della Pagina Facebook: **non serve** con Facebook Login for Business. Il workflow di rinnovo prova a derivarlo ma non fallisce se non ci riesce; la pubblicazione usa direttamente `IG_USER_TOKEN` + `IG_USER_ID` |
| `THREADS_ACCESS_TOKEN` | Secret | Token Threads long-lived (passo 4) |
| `META_APP_ID` | Secret | ID dell'app Meta (passo 2) |
| `META_APP_SECRET` | Secret | Segreto dell'app Meta (passo 2) |
| `GH_SECRETS_PAT` | Secret | PAT GitHub per aggiornare i Secret (passo 5) |
| `IG_USERNAME` | Variable (facoltativa) | `offertespaziali.it` (già il valore predefinito) |
| `IG_USER_ID` | Variable (facoltativa) | `17841409260785197` (id Instagram offertespaziali.it, già il valore predefinito negli script) |
| `IG_PAGE_ID` | Variable (facoltativa) | `61597598932469` (id Pagina Offerte Spaziali, già il valore predefinito negli script) |

---

## Passo 1 — Instagram: account Professionale + Pagina Facebook (app Instagram, ~5 minuti)

1. Apri **Instagram** con l'account **offertespaziali.it** (quello dedicato,
   non salvo.grc).
2. Profilo → ☰ → **Impostazioni** → **Tipo di account e strumenti** →
   **Passa a un account professionale** → scegli **Business** → Avanti fino alla fine.
3. Sempre in Impostazioni → **Centro gestione account** → **Pagine** →
   **Aggiungi** → scegli la Pagina Facebook **Offerte Spaziali** (è già
   nell'account Meta offertespaziali.it@gmail.com).
4. Verifica: sul profilo Instagram deve comparire la categoria Business e,
   in Centro gestione account → Pagine, la Pagina Offerte Spaziali collegata.

Senza questo passo l'API di Instagram risponde che l'account non è
professionale e non pubblica niente: non c'è aggiramento.

## Passo 2 — Crea l'app Meta "Offerte Spaziali" (developers.facebook.com, ~10 minuti)

1. Vai su <https://developers.facebook.com/> e accedi con Facebook
   (account collegato a offertespaziali.it@gmail.com).
2. **Le mie app** → **Crea app** → tipo **Altro** → Avanti.
3. Tipo di app: **Business** → nome app `Offerte Spaziali` → Crea.
4. Nella dashboard dell'app, a sinistra, **Impostazioni** → **Di base**:
   copia **ID app** → Secret `META_APP_ID`, e **Chiave segreta dell'app**
   (clicca Mostra) → Secret `META_APP_SECRET`.
5. **Aggiungi prodotto** → cerca **Instagram** → **Configura** →
   scegli **Instagram API with Facebook Login** (quella con accesso
   Facebook, non "Instagram Login").
6. **Aggiungi prodotto** → cerca **Threads** → **Configura**.
7. Nella sezione Instagram dell'app, **Autorizzazioni**: servono
   `instagram_basic`, `instagram_content_publish`, `pages_show_list`,
   `pages_read_engagement`.
   Nella sezione Threads: `threads_basic`, `threads_content_publish`.
   Per il solo account dell'amministratore dell'app (tu) **non serve
   l'App Review**: in modalità Sviluppo i permessi funzionano già per te.
   Non mettere l'app in Live finché non te lo chiede Meta: non serve.

## Passo 3 — Token Instagram (Graph API Explorer, ~5 minuti)

1. Vai su <https://developers.facebook.com/tools/explorer/>.
2. In alto a destra seleziona l'app **Offerte Spaziali** e, sotto,
   **Token utente** → **Genera token di accesso**.
3. Nella finestra dei permessi spunta `instagram_basic`,
   `instagram_content_publish`, `pages_show_list`, `pages_read_engagement`
   → **Genera token di accesso** → approva con Facebook.
4. Copia il token (dura circa 1 ora: è normale) e incollalo nel Secret
   `IG_USER_TOKEN` del repo.
5. Lancia a mano il workflow **Rinnova i token social** (repo → Actions →
   Rinnova i token social → Run workflow): lo script scambia il token
   breve con uno long-lived da ~60 giorni, lo verifica con
   `debug_token` e con `GET /{IG_USER_ID}?fields=username` (deve
   rispondere `offertespaziali.it`) e lo salva nel Secret `IG_USER_TOKEN`.
   `IG_PAGE_TOKEN` **non serve**: il token è business-scoped (Facebook
   Login for Business, legato direttamente all'account Instagram), quindi
   `/me/accounts` restituisce 0 Pagine — è atteso, non un errore — e la
   pubblicazione usa direttamente `IG_USER_TOKEN` + `IG_USER_ID`.
   Se la run è verde, Instagram è pronto. Se va in rosso con
   "verificato ma non salvato", manca solo `GH_SECRETS_PAT` (passo 5):
   il token è stato scambiato e verificato, ma non salvato; crea il PAT
   e rilancia.

## Passo 4 — Token Threads (~10 minuti, con due comandi da terminale)

L'Explorer di Meta non genera token Threads: serve il flusso OAuth, una volta sola.

1. Nell'app Meta (passo 2), sezione **Threads** → **Impostazioni**:
   aggiungi come **URI di reindirizzamento** `https://localhost/`
   (serve solo per leggere il codice dall'indirizzo del browser) e copia
   **ID app Threads** e **Segreto app Threads** (sono gli stessi ID/segreto
   dell'app se usi la stessa app; se Threads ne mostra di propri, usa quelli).
2. Apri nel browser questo indirizzo (sostituisci `ID_APP_THREADS`):
   `https://threads.net/oauth/authorize?client_id=ID_APP_THREADS&redirect_uri=https://localhost/&scope=threads_basic,threads_content_publish&response_type=code`
   Accedi con Threads **offertespaziali.it** e approva.
3. Il browser finisce su un indirizzo `https://localhost/?code=CODICE...`:
   copia il valore di `code` (la pagina non si carica: è normale).
4. Da terminale (o da un servizio come Postman), scambia il codice con un
   token breve (sostituisci i valori):
   `curl -X POST https://graph.threads.net/oauth/access_token -d grant_type=authorization_code -d client_id=ID_APP_THREADS -d client_secret=SEGRETO_APP_THREADS -d code=CODICE -d redirect_uri=https://localhost/`
5. Scambia il token breve con uno long-lived da 60 giorni:
   `curl "https://graph.threads.net/access_token?grant_type=th_exchange_token&client_secret=SEGRETO_APP_THREADS&access_token=TOKEN_BREVE"`
6. Copia il token long-lived nel Secret `THREADS_ACCESS_TOKEN` del repo.

Se i comandi da terminale sono un problema, dimmelo: ti preparo io i due
comandi già compilati con i tuoi valori (senza mai scriverli in file o chat
pubbliche) e tu dovrai solo incollarli nel terminale.

## Passo 5 — PAT GitHub per aggiornare i Secret (github.com, ~5 minuti)

Il `GITHUB_TOKEN` automatico dei workflow **non può** aggiornare i Secret:
serve un Personal Access Token, usato solo dal workflow di rinnovo.

1. GitHub → foto profilo → **Settings** → **Developer settings** →
   **Personal access tokens** → **Fine-grained tokens** → **Generate new token**.
2. Nome: `offertespaziali-social-refresh`. Scadenza: **No expiration**
   (se non compare, scegli la più lunga disponibile, 1 anno: vedi nota sotto).
3. **Resource owner**: il tuo account; **Repository access**: **Only select
   repositories** → seleziona solo `offertespaziali.it`.
4. **Repository permissions** → **Secrets**: **Read and write**. Nient'altro.
5. **Generate token** → copia il token e incollalo nel Secret `GH_SECRETS_PAT`.

> Nota sulla scadenza del PAT: un fine-grained senza scadenza, limitato a
> questo solo repo e al solo permesso Secrets, è la scelta consigliata qui.
> Se GitHub per il tuo account impone una scadenza massima (1 anno), il
> rinnovo automatico dei token Meta continua a funzionare fino a quella data:
> il workflow di rinnovo fallisce solo quando il PAT scade, e a quel punto
> basta rigenerare il PAT e aggiornare il Secret `GH_SECRETS_PAT` (una volta
> l'anno, non ogni 60 giorni). GitHub revoca inoltre i PAT inutilizzati da
> 12 mesi: il giro settimanale usa questo PAT, quindi non succede.

## Passo 6 — Prova in dry-run, poi prima pubblicazione vera

1. Repo → **Actions** → **Pubblica sui social** → **Run workflow** →
   spunta **dry_run** → Run. La run deve essere verde e il log deve
   mostrare le slide, i testi Instagram/Threads, i percorsi e gli URL
   delle immagini con prezzo generate (`img/social/<id>-<data>.jpg`) e
   "DRY RUN: niente pubblicato". In dry-run le immagini vengono
   generate in locale ma **non** pushati e Meta non viene chiamato.
2. Se il dry-run è a posto, lancia di nuovo **senza** dry_run: pubblica
   il primo carosello vero. Controlla poi su Instagram e Threads che il
   post ci sia.
3. Da lì in poi è automatico: ogni giorno alle 09:00, solo schede nuove.
   Se un giorno non ci sono schede nuove, non pubblica niente.

### Come funziona il flusso con le immagini con prezzo (per chi tocca il workflow)

Il workflow `social.yml` ha tre passi, in quest'ordine (il commit+push
delle immagini **deve** stare prima della pubblicazione, altrimenti Meta
non trova le foto):

1. **Genera immagini**: `pip install pillow` e
   `python3 tools/social_post.py --prepare-only` — valida le slide,
   genera `img/social/<id>-<data>.jpg` (prezzo sovraimpresso) e cancella
   quelle più vecchie di 7 giorni. Niente Meta, niente stato.
2. **Push immagini**: commit+push di `img/social/` su main (stesso
   giro con pull --rebase + retry dello step che salva lo stato).
3. **Pubblica**: `python3 tools/social_post.py` — riusa le immagini già
   generate, aspetta che ogni URL GitHub Pages risponda 200 (max ~3
   minuti: GitHub Pages impiega qualche decina di secondi a servire i
   file nuovi) e solo dopo crea i contenitori Meta con quegli URL.
   Se un URL non diventa live, il job va in rosso con il motivo invece
   di pubblicare foto rotte.

Righe esatte da mettere nel workflow (step 1 e 2, subito dopo
`uses: actions/checkout@v4` e prima dello step "Pubblica su Instagram
e Threads"):

```yaml
      - name: Installa Pillow e genera immagini con prezzi
        if: ${{ inputs.dry_run != true }}
        run: |
          pip install -q pillow
          python3 tools/social_post.py --prepare-only
      - name: Pubblica immagini con prezzi su GitHub Pages
        if: ${{ inputs.dry_run != true }}
        run: |
          if [ -n "$(git status --porcelain img/social/)" ]; then
            git config user.name "offertespaziali-bot"
            git config user.email "actions@users.noreply.github.com"
            git add img/social/
            git commit -m "Social: immagini con prezzi del $(date +%F)"
            for i in 1 2 3; do git pull --rebase -q origin main && git push -q origin HEAD:main && break; sleep 5; done
          fi
```

Lo step "Pubblica su Instagram e Threads" resta com'è, ma la sua riga
`run:` diventa:

```yaml
        run: |
          pip install -q pillow
          python3 tools/social_post.py
```

(`pip install pillow` anche lì perché, se lo step di preparazione
venisse saltato, la pubblicazione rigenera le immagini e Pillow serve
comunque. Se Pillow manca, lo script fallisce con il messaggio chiaro
"Pillow (PIL) non installata: serve pip install pillow".)

---

## Come funziona il rinnovo automatico

- **Domenica 07:00 UTC** il workflow `social-refresh.yml` lancia
  `tools/social_refresh.py`:
  - **Instagram**: scambia `IG_USER_TOKEN` con uno nuovo da ~60 giorni
    (`fb_exchange_token`, solo API, nessun login). Il token vecchio resta
    valido fino alla sua scadenza, quindi nessun buco. Lo verifica con
    `debug_token` (permessi) e con `GET /{IG_USER_ID}?fields=username`
    usando il token stesso: se risponde `offertespaziali.it`, il token è
    buono. **Niente più `/me/accounts` come percorso obbligatorio**: il
    token è business-scoped (Facebook Login for Business) e
    `/me/accounts` restituisce 0 Pagine — atteso, non un errore. Lo
    script prova comunque a derivare `IG_PAGE_TOKEN` come extra
    facoltativo e lo scrive nel log diagnostico (quante Pagine trova,
    mai i token); se non ci riesce, stampa che resta vuoto ma non
    blocca nulla, perché la pubblicazione usa direttamente
    `IG_USER_TOKEN` + `IG_USER_ID` (predef. `17841409260785197`).
    Se `GH_SECRETS_PAT` manca (Secret non ancora creato, passo 5), lo
    scambio e la verifica avvengono comunque: lo script fallisce con
    un errore distinto, "token rinnovato e VERIFICATO ma NON SALVATO",
    senza confonderlo con una verifica fallita; i token esistenti non
    vengono toccati e il log lo dice chiaramente.
    Ogni token nuovo viene verificato prima di sovrascrivere il Secret:
    se la verifica fallisce, il Secret vecchio resta e il job va in rosso.
  - **Threads**: chiama `refresh_access_token` (`th_refresh_token`) e
    aggiorna `THREADS_ACCESS_TOKEN` (60 giorni dalla data del rinnovo).
    Il token deve avere almeno 24 ore: il giro settimanale lo garantisce.
- **Se un token è già scaduto**, il rinnovo è impossibile per tutti e due:
  il job fallisce con il messaggio `RINNOVO FALLITO` e serve rifare i
  passi 3/4 per quel social. Finché il giro settimanale gira, non succede.
- **Casi che fermano tutto anche con il rinnovo attivo** (da sapere, non
  da temere): cambio password Facebook, revoca dell'app, rimozione del
  ruolo sulla Pagina, disattivazione dell'account, o scadenza
  dell'accesso ai dati (90 giorni senza usare l'app: i rinnovi settimanali
  sono attività dell'app, ma se Meta li considera insufficienti, serve un
  nuovo login una tantum). In tutti i casi il workflow va in rosso con il
  motivo: basta rifare il passo 3 o 4 per quel social.

## Limiti noti

- 1 post al giorno, max 6 slide (carosello). Niente Reels, niente Storie
  (servirebbero video e un flusso diverso).
- Le foto del carosello vengono ritagliate in base alla prima immagine.
- La didascalia Instagram non ha link cliccabili: dice "link in bio".
  Su Threads il link al sito è nel testo ed è cliccabile.
- I prezzi sono sovraimpressi sulle foto (banda in basso) e nella
  didascalia; le foto originali senza prezzo non vengono più pubblicate.
  Le immagini con prezzo vivono in `img/social/` e vengono cancellate
  dopo 7 giorni.
- Il testo Threads è al massimo 500 caratteri: lo script accorcia da solo.
- Instagram pubblica al massimo 100 post API al giorno: ne facciamo 1.
- Se una scheda non ha immagine pubblica (URL Amazon o `img/`), viene
  saltata per i social ma resta sul sito e su Telegram.
- **Tag affiliato Amazon**: quando il tag sarà attivo, il sito nasconde
  prezzi/sconti/risparmi (regole Amazon: prezzi solo dalle loro API).
  Lo script social invece pubblica i prezzi letti dalle schede, come fa
  già il bot Telegram: quando il tag diventa attivo, ricontrolla le
  regole Amazon per i prezzi pubblicati fuori dal sito prima di lasciare
  attive le pubblicazioni con prezzo.
- Le schede già pubblicate su un social non vengono ripubblicate su
  quello; se un social fallisce un giorno, riprova il giorno dopo
  (stato in `tools/social_state.json`, separato per social).
