# Guida per aggiornare offertespaziali.it

Il sito è un solo file, `index.html`. Ogni giorno si aggiornano **solo** le schede dentro queste quattro griglie:

| Griglia | Dove si vede | Cosa contiene |
|---|---|---|
| `<div class="grid" id="grid-errori-oggi">` | pagina Errori (sopra) | errori di prezzo segnalati oggi |
| `<div class="grid" id="grid-main">` | pagina Offerte, che è anche la home (le 4 più scontate in evidenza sopra il catalogo) | **catalogo**: tutte le offerte valide, senza limite di numero |
| `<div class="grid" id="grid-errori-ieri">` | pagina Errori (sotto gli errori di oggi) | errori di prezzo di ieri |
| `<div class="grid" id="grid-coupon">` | pagina Coupon | **copia** delle schede di `grid-main` con badge `Coupon`: solo prodotti con coupon Amazon attivo e verificato |

## Pagine e dock (struttura dal 2026-12-11)

- Pagine JS (`PAGES` in `index.html`): `offerte` (home = catalogo con KPI, evidenza top-4, ricerca/filtri e `grid-main`), `errori` (errori di oggi + errori di ieri), `coupon`, `guide` (link agli articoli), `opzioni`. Non esistono più le pagine `oggi` e `ieri`: ogni `data-go="oggi"`/`"ieri"` va convertito (`oggi` → `offerte`, `ieri` → `errori`).
- Dock (4 tasti, icone tutte diverse): Offerte (tag) | Errori (triangolo di allerta, con badge rosso `id="badge-errori"` col numero di errori di oggi, nascosto se 0) | Coupon (forbici) | Guide (libro). Opzioni resta fuori dalla dock (ingranaggio in alto a destra).
- Il badge errori è calcolato dal JS contando le card in `grid-errori-oggi`: non scriverlo a mano, si aggiorna da solo a ogni push.

Tutto il resto del file (stile, script, dock, opzioni, intestazioni) **non va toccato**. Aggiorna anche le date nei titoli delle sezioni e i numeri del riepilogo (offerte del giorno, errori, sconto massimo).

## Scadenza delle schede (controllo ogni 2 ore)

- In `grid-main` e `grid-errori-oggi` resta solo una scheda la cui data di verifica è **oggi**, oppure il cui prezzo/sconto è confermato da una fonte datata oggi. **Una scheda non confermata oggi è da considerarsi scaduta e va rimossa**: il controllo delle scadute è obbligatorio a ogni aggiornamento, come l'aggiunta delle nuove. Le pagine Amazon dirette danno 403: verifica da fonti secondarie italiane datate oggi.
- `grid-errori-ieri` contiene solo gli errori di ieri (mai più vecchi): ogni giorno gli errori di oggi passano in `grid-errori-ieri` e quelli di ieri escono.
- Quando una scheda esce da `grid-main`, toglila anche da `grid-coupon` (vedi sotto).

## Immagine della scheda (controllo obbligatorio)

- L'immagine di una scheda deve mostrare **quel prodotto e solo quello**. Prima di pubblicare una scheda, **apri l'immagine e confrontala col titolo**: se mostra un altro prodotto (es. un profumo al posto di un powerbank, una tastiera al posto di una giacca), la scheda **non va pubblicata** e va tolta subito se è già online.
- Il testo alternativo (`alt`) **non basta**: viene scritto dal titolo e non rivela un'immagine sbagliata. Vale solo l'immagine vista.
- Se non riesci a verificare l'immagine, non pubblicare la scheda.

## Prezzo e variante (controllo obbligatorio)

- Il prezzo di una scheda vale per **una variante precisa** (colore, taglia, capacità). Se il prezzo dipende dalla variante, il titolo deve indicare la variante e il prezzo vecchio deve essere il prezzo di listino di **quella** variante, **non** il prezzo corrente di un'altra variante.
- La foto deve mostrare la stessa variante del prezzo (es. prezzo Off-white → foto bianca, non nera). Foto di variante diversa = scheda da non pubblicare, come foto di prodotto diverso.
- Preferisci il link diretto (`amazon.it/dp/ASIN`) al link di ricerca: il link di ricerca non fissa la variante e il prezzo visto dall'utente può essere un altro.
- Se la fonte non chiarisce variante e prezzo di listino, non pubblicare la scheda finché non è verificata.
- Incidente 2026-12-11: scheda Anker Nano Power Bank con prezzo vecchio 49,99 €, che era il prezzo corrente della variante Grafite, non il listino (69,99 €); sconto reale Off-white −59%, non −43%; foto nera con prezzo della variante bianca.

## Struttura delle griglie (controllo obbligatorio)

- **Tutte** le schede di `grid-main` devono stare **dentro** il `<div class="grid" id="grid-main">...</div>`: nessun `</div>` vagante tra una scheda e l'altra, e il `</div>` di chiusura della griglia va solo dopo l'ultima scheda, subito prima del pulsante «Mostra altre». Stessa regola per le altre griglie.
- Prima di pubblicare, verifica che il numero di schede **dentro** `grid-main` sia uguale al totale delle schede del catalogo (es. con un parser HTML): se è minore, c'è un `</div>` di troppo che ha chiuso la griglia in anticipo.
- Bug già successo il 2026-12-10: un `</div>` di troppo dopo la scheda 68 aveva lasciato 18 schede fuori dalla griglia — sempre visibili in fondo, mai ordinate per sconto e mai nascoste da «Mostra altre» — e il sito mostrava 42 schede invece di 24 con «44 rimaste» invece di «62 rimaste».

## Pagina Coupon e tasto Opzioni

- Telegram e Opzioni stanno in alto a destra in **ogni** pagina (home: nell'header; altre pagine: nella riga `.topbar` col `brand-mini`), e **scorrono via con la pagina: NON fissi** (niente `position:fixed`, niente barra slim). Non rimettere Opzioni nel dock.
- Il cambio tema rapido in home (`#quick-theme`) è stato **rimosso** su richiesta di Salvatore: il tema si cambia solo dalla pagina Opzioni (segmento Tema: Auto/Chiaro/Scuro). Non rimettere il tasto luna/sole in home. Il JS fa già `if(qt)` quindi non si rompe; la regola CSS `#quick-theme` rimasta è inutilizzata.
- Coupon: solo prodotti con coupon Amazon attivo e verificato dalla fonte. **Mai codici sconto inventati**: su Amazon non esistono codici da inserire al checkout, solo coupon da ritagliare sulla pagina del prodotto.
- Quando una scheda con badge `Coupon` entra in `grid-main`, copiala identica anche in `grid-coupon`; quando esce da `grid-main` (scaduta o prezzo tornato normale), toglila anche da `grid-coupon`. Aggiorna la data nel titolo «Coupon attivi - …».

## Catalogo ampio

Nel catalogo (`grid-main`) puoi mettere quante offerte vuoi, anche 100-300: offerte del giorno, prezzi scontati, minimi storici, coupon, offerte lampo. Il sito le ordina per sconto, mostra 24 schede alla volta con «Mostra altre», e crea da solo i filtri per categoria in base alle schede presenti.

## Modello di scheda

```html
<article class="card" data-cats="tech" data-name="parole chiave per la ricerca">
  <div class="card-media"><img src="https://m.media-amazon.com/images/I/XXXXXXX._AC_SL600_.jpg" alt="Foto di ..." loading="lazy"/><span class="discount-bubble">−35%</span></div>
  <div class="card-body">
    <div class="badges"><span class="badge badge-offerta">Offerta</span><span class="badge badge-cat">Tech</span></div>
    <h3>Nome del prodotto</h3>
    <div class="price-row"><span class="price-new">64,99&nbsp;€</span><span class="price-old">99,99&nbsp;€</span></div>
    <span class="save">Risparmi 35,00&nbsp;€ · −35%</span>
    <a class="btn-amazon" href="https://www.amazon.it/dp/ASIN?tag=TAG-21" target="_blank" rel="noopener">Vedi su Amazon →</a>
    <p class="verified">Prezzo verificato il GG mese AAAA, verifica su Amazon prima di acquistare, può cambiare.</p>
  </div>
</article>
```

- **Prezzi** sempre nel formato `12,34&nbsp;€`. Sconto e risparmio devono corrispondere ai due prezzi.
- **Badge**: `badge-errore` (Errore di prezzo), `badge-minimo` (Minimo storico), `badge-offerta` (Offerta, Offerta lampo, Coupon…), `badge-cat` per la categoria o la fonte.
- **Immagini**: usa l'URL dell'immagine Amazon (`m.media-amazon.com/...`) oppure salva il file in `img/` e scrivi `src="img/nome.jpg"`. **Mai immagini incorporate in base64**: appesantiscono la pagina (con 23 schede era arrivata a 3 MB).
- **Link**: preferisci il link diretto al prodotto (`amazon.it/dp/ASIN`). Quando il tag affiliato sarà attivo, aggiungi `?tag=...` a tutti i link.

## Categorie (`data-cats`)

Una o più parole separate da spazio. Usa queste, così i filtri hanno il nome giusto:

`tech` · `informatica` · `smartphone` · `audio` · `tv` · `foto` · `gaming` · `apple` · `casa-smart` · `casa-cucina` · `elettrodomestici` · `bellezza` · `salute` · `sport` · `giocattoli` · `moda` · `scarpe` · `animali` · `alimentari` · `fai-da-te` · `giardino` · `auto` · `libri` · `ufficio` · `bambini` · `viaggio` · `musica` · `film`

Le schede degli errori di prezzo hanno anche `errori` (es. `data-cats="errori tech"`).

## Telegram

Quando `index.html` cambia, l'azione «Pubblica su Telegram» pubblica sul canale @offertespaziali_it gli errori di prezzo nuovi e le 4 offerte più scontate non ancora pubblicate. Non serve fare altro.

## Affiliazione Amazon (regole da rispettare)

- Il tag affiliato si scrive **una sola volta** in cima a `index.html`: `<meta name="amazon-tag" content="TUOTAG-21"/>`. Il sito e il bot Telegram lo aggiungono da soli a tutti i link Amazon: non scriverlo nei singoli link.
- Con il tag attivo il sito nasconde prezzi, sconti e risparmi (`<meta name="price-mode" content="auto"/>`): le regole Amazon permettono di mostrare prezzi solo se arrivano dalle loro API (Creators API) e sono aggiornati spesso, con data e ora. Continua comunque a compilare prezzi e sconti nelle schede: servono per ordinare il catalogo e torneranno visibili quando avremo le API.
- Link sempre diretti al prodotto: `https://www.amazon.it/dp/ASIN`.
- Immagini: usa l'URL di Amazon (`m.media-amazon.com/...`). **Non salvare copie delle foto dei prodotti nel repo.**
- Nel testo «Prezzo verificato il …» scrivi anche l'ora: «Prezzo verificato il 9 dicembre 2026 alle 18:30».

## Social (Instagram e Threads)

Ogni giorno alle 09:00 il workflow «Pubblica sui social» (`.github/workflows/social.yml`)
pubblica su Instagram e Threads offertespaziali.it le schede nuove di `index.html`
(errori di prezzo di oggi + offerte più scontate, max 6 foto in carosello).
Lo stato sta in `tools/social_state.json` (separato per social, come
`tools/telegram_state.json` per Telegram). I token sono solo Secret del repo
e si rinnovano da soli ogni domenica con «Rinnova i token social»
(`tools/social_refresh.py`): non mettere mai token in file, commit o log.
Guida completa e passaggi per Salvatore in `tools/SOCIAL_SETUP.md`.
Il workflow accetta `dry_run=true` per provare senza pubblicare niente.
