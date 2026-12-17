#!/usr/bin/env python3
"""Pubblica ogni giorno su Instagram, Threads e Facebook le schede nuove di index.html.

Due corse:
  - Corsa giornaliera (09:00): un post al giorno, in carosello (fino a
    MAX_SLIDES foto): prima gli errori di prezzo di oggi, poi le offerte
    piu' scontate. Niente pubblicazione su salvo.grc.
  - Corsa solo-errori (su ogni push di index.html): pubblica SUBITO solo
    gli errori di prezzo di oggi non ancora pubblicati su quel social
    (ERRORS_ONLY=1 o --errors-only). Gli aggiornamenti offerte girano
    ogni 2 ore, quindi un errore nuovo arriva sui social entro pochi
    minuti dall'aggiornamento del sito, senza aspettare le 09:00. Le
    offerte normali restano solo nella corsa delle 09:00.

Come funziona (API ufficiali Meta, niente login manuale per ogni post):
  Instagram: account Professionale collegato alla Pagina Facebook
    "Offerte Spaziali". Flusso Instagram API con Facebook Login, in due
    passi: POST /{ig-id}/media (contenitore) -> POST /{ig-id}/media_publish.
    Token: IG_USER_TOKEN (business-scoped, legato direttamente all'account
    Instagram) + IG_USER_ID (17841409260785197), verificato con
    GET /{ig-id}?fields=username. IG_PAGE_TOKEN, se presente, viene usato
    al suo posto; NON serve: con Facebook Login for Business /me/accounts
    restituisce 0 Pagine (atteso, non un errore) e la pubblicazione non
    passa dalla Pagina.
  Threads: API Threads in due passi: POST /{threads-id}/threads (contenitore)
    -> POST /{threads-id}/threads_publish. Token: THREADS_ACCESS_TOKEN
    (long-lived, 60 giorni, rinnovato da tools/social_refresh.py).
  Facebook: Pagina "Offerte Spaziali" (id 61597598932469). Una foto:
    POST /{page-id}/photos (url + caption). Piu' foto (carosello):
    POST /{page-id}/photos con published=false per ogni foto, poi
    POST /{page-id}/feed con attached_media. Token: FB_PAGE_TOKEN (Page
    access token, Secret GitHub; vedi tools/SOCIAL_SETUP.md passo 6).
    Se FB_PAGE_TOKEN manca, Facebook viene saltato con un log chiaro e
    gli altri social pubblicano comunque. Il link al sito nella
    didascalia Facebook E' cliccabile (a differenza di Instagram).

  Prezzi nelle foto: per ogni slide lo script genera (Pillow) una copia
    dell'immagine con il prezzo sovraimpresso in una banda scura in
    basso (prezzo grande + prezzo vecchio barrato e sconto) e la salva
    in img/social/<id>-<data>.jpg. Il workflow deve fare commit+push
    di img/social/ PRIMA di pubblicare, perche' Meta scarica le foto
    dall'URL pubblico GitHub Pages; lo script aspetta che ogni URL
    risponda 200 prima di creare i contenitori. Le immagini piu'
    vecchie di 7 giorni vengono cancellate. Instagram NON permette
    link cliccabili in didascalia: il link al sito resta in bio (gia'
    impostato) e come testo in chiaro in didascalia; i prezzi sono
    nelle foto e nella didascalia.

Variabili d'ambiente:
  IG_USER_TOKEN        token utente Facebook long-lived (business-scoped:
                       legato direttamente all'account Instagram; usato
                       DIRETTAMENTE per pubblicare con IG_USER_ID)
  IG_PAGE_TOKEN        token della Pagina (facoltativo: se presente viene
                       usato al suo posto; NON serve con Facebook Login
                       for Business)
  IG_USER_ID           id numerico dell'account Instagram (predef.
                       17841409260785197; se manca viene scoperto via API)
  IG_PAGE_ID           id numerico della Pagina Facebook (predef.
                       61597598932469; usato come fallback se /me/accounts
                       non restituisce l'instagram_business_account)
  IG_USERNAME          nome utente Instagram atteso (predef. offertespaziali.it)
  THREADS_ACCESS_TOKEN token Threads long-lived
  THREADS_USER_ID      id numerico dell'account Threads (opzionale)
  FB_PAGE_TOKEN        Page access token della Pagina "Offerte Spaziali"
                       (Secret GitHub; se manca, Facebook viene saltato)
  FB_PAGE_ID           id asset Business Suite della Pagina (predef.
                       1593940157129350; l'id classico 61597598932469
                       non è leggibile via Graph API per questa Pagina)
  SITE_URL             indirizzo del sito (predef. GitHub Pages)
  MAX_SLIDES           quante foto al massimo nel carosello (predef. 6)
  ERRORS_ONLY=1        pubblica solo gli errori di prezzo di oggi
                       (corsa su push di index.html); senza, corsa
                       completa (errori + offerte piu' scontate)
  DRY_RUN=1            stampa slide e testi senza chiamare Meta
  --prepare-only       genera solo le immagini con prezzo in
                       img/social/ (step del workflow prima del
                       commit+push): niente Meta, niente stato
  --errors-only        come ERRORS_ONLY=1
Lo stato delle schede gia' pubblicate sta in tools/social_state.json
(separato per Instagram, Threads e Facebook: se un social fallisce,
l'altro riprova il giorno dopo; una scheda gia' pubblicata su un
social non viene mai ripubblicata su quello).
"""
import glob, io, json, os, re, struct, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import date, datetime

try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None

try:
    from PIL import Image, ImageDraw, ImageFont
    HAVE_PIL = True
except ImportError:
    Image = ImageDraw = ImageFont = None
    HAVE_PIL = False

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from site_cards import load_cards, public_image_url, SITE as DEFAULT_SITE

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, 'tools', 'social_state.json')
SOCIAL_IMG_DIR = os.path.join(ROOT, 'img', 'social')
FB = 'https://graph.facebook.com/v26.0'
TH = 'https://graph.threads.net/v1.0'
SITE = os.environ.get('SITE_URL', DEFAULT_SITE).strip().rstrip('/') + '/'
SOCIAL_IMG_URL = SITE + 'img/social/'
SITE_SHORT = SITE.replace('https://', '').rstrip('/')
IG_USER_TOKEN = os.environ.get('IG_USER_TOKEN', '').strip()
IG_PAGE_TOKEN = os.environ.get('IG_PAGE_TOKEN', '').strip()
IG_USER_ID = os.environ.get('IG_USER_ID', '17841409260785197').strip()
IG_PAGE_ID = os.environ.get('IG_PAGE_ID', '61597598932469').strip()
IG_PAGE_NAME = 'Offerte Spaziali'
IG_USERNAME = os.environ.get('IG_USERNAME', 'offertespaziali.it').strip()
TH_TOKEN = os.environ.get('THREADS_ACCESS_TOKEN', '').strip()
TH_USER_ID = os.environ.get('THREADS_USER_ID', '').strip()
FB_PAGE_TOKEN = os.environ.get('FB_PAGE_TOKEN', '').strip()
FB_PAGE_ID = os.environ.get('FB_PAGE_ID', '1593940157129350').strip()
MAX_SLIDES = int(os.environ.get('MAX_SLIDES', '6'))
ERRORS_ONLY = os.environ.get('ERRORS_ONLY') == '1' or '--errors-only' in sys.argv
DRY = os.environ.get('DRY_RUN') == '1'


def _now_rome():
    if ZoneInfo is not None:
        return datetime.now(ZoneInfo('Europe/Rome'))
    return datetime.now()


def full_publish_due(state):
    """True se il carosello completo di oggi non e' ancora uscito dopo le
    09:00 (Europe/Rome). L'avvio programmato di GitHub a volte salta: cosi'
    la prima pubblicazione del sito dopo le 09:00 fa uscire anche il
    carosello social completo, senza dipendere dall'orario programmato."""
    now = _now_rome()
    if now.hour < 9:
        return False
    last = state.get('last_full_publish') or ''
    return last[:10] != now.date().isoformat() or last[11:16] < '09:00'


class ApiError(Exception):
    pass


def api(method, url, params=None, timeout=60):
    """Chiamata Meta (GET o POST form). Ritorna il JSON, o solleva ApiError."""
    data = None
    headers = {'User-Agent': 'offertespaziali-social/1.0'}
    if method == 'POST':
        data = urllib.parse.urlencode(params or {}).encode()
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
    elif params:
        url += ('&' if '?' in url else '?') + urllib.parse.urlencode(params)
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read() or b'{}')
        except urllib.error.HTTPError as e:
            try:
                last = json.loads(e.read() or b'{}')
            except Exception:
                last = {'error': {'message': 'HTTP %d' % e.code}}
            err = (last.get('error') or {})
            if e.code in (429, 500, 502, 503) and attempt < 2:
                time.sleep(10 * (attempt + 1))
                continue
            raise ApiError('%s %s' % (e.code, err.get('message', last)))
        except urllib.error.URLError as e:
            last = e
            if attempt < 2:
                time.sleep(10 * (attempt + 1))
                continue
            raise ApiError('rete: %s' % e)
    raise ApiError(str(last))


def short(titolo, n=60):
    t = (titolo or '').strip()
    return t if len(t) <= n else t[:n - 1].rstrip() + '…'


def ig_caption(slides, errori):
    head = '🚨 Errori di prezzo di oggi su Amazon ⚡' if errori else '🛸 Offerte del giorno su Amazon ⚡'
    lines = [head, '']
    for i, c in enumerate(slides, 1):
        riga = '%d. %s: %s' % (i, short(c['titolo']), c['prezzo'])
        if c['prima']:
            riga += ' invece di %s' % c['prima']
        if c['sconto']:
            riga += ' (%s)' % c['sconto']
        lines.append(riga)
    lines += ['', '⚠️ Prezzi verificati oggi: controlla il prezzo su Amazon prima di acquistare, possono cambiare in fretta.',
              '🔗 Tutte le offerte: %s' % SITE_SHORT,
              '#offerte #erroridiprezzo #amazon #sconti #offertaamazon #scontiamazon #risparmio #offertedelgiorno']
    txt = '\n'.join(lines)
    return txt[:2200]


def th_text(slides, errori):
    head = '🚨 Errori di prezzo oggi ⚡' if errori else '🛸 Offerte del giorno ⚡'
    lines = [head]
    for c in slides[:3]:
        riga = '%s: %s' % (short(c['titolo'], 45), c['prezzo'])
        if c['sconto']:
            riga += ' (%s)' % c['sconto']
        lines.append(riga)
    lines.append('Tutte le offerte: %s' % SITE)
    txt = '\n'.join(lines)
    # Threads: max 500 caratteri. Togli slide finche' ci sta.
    while len(txt) > 500 and len(lines) > 3:
        del lines[2]
        txt = '\n'.join(lines)
    return txt[:500]


def fb_caption(slides, errori):
    """Didascalia Facebook: il link al sito qui E' cliccabile."""
    head = '🚨 Errori di prezzo di oggi su Amazon ⚡' if errori else '🛸 Offerte del giorno su Amazon ⚡'
    lines = [head, '']
    for i, c in enumerate(slides, 1):
        riga = '%d. %s: %s' % (i, short(c['titolo']), c['prezzo'])
        if c['prima']:
            riga += ' invece di %s' % c['prima']
        if c['sconto']:
            riga += ' (%s)' % c['sconto']
        lines.append(riga)
    lines += ['', '⚠️ Prezzi verificati oggi: controlla il prezzo su Amazon prima di acquistare, possono cambiare in fretta.',
              '🔗 Tutte le offerte: %s' % SITE,
              '#offerte #erroridiprezzo #amazon #sconti #offertaamazon #scontiamazon #risparmio #offertedelgiorno']
    return '\n'.join(lines)


def poll_status(base, container_id, token, field):
    """Aspetta che il contenitore sia FINISHED (max ~2 minuti).

    Se il contenitore va in ERROR/EXPIRED, rilegge il contenitore e
    stampa tutti i dettagli che Meta restituisce (status_code e
    qualsiasi campo errore), cosi' il log dice PERCHE' e' fallito
    invece di un generico "ERROR". Non stampa mai il token."""
    for _ in range(12):
        r = api('GET', '%s/%s' % (base, container_id),
                {'fields': field, 'access_token': token})
        st = r.get(field) or r.get('status') or r.get('status_code')
        if st == 'FINISHED':
            return
        if st in ('ERROR', 'EXPIRED'):
            try:
                det = api('GET', '%s/%s' % (base, container_id),
                          {'fields': 'status_code,media_type',
                           'access_token': token})
            except ApiError as e:
                det = {'lettura_dettagli_fallita': str(e)}
            print('Contenitore %s in %s. Dettagli Meta: %s'
                  % (container_id, st, json.dumps(det, ensure_ascii=False)))
            raise ApiError('contenitore %s: %s (dettagli: %s)'
                           % (container_id, st, json.dumps(det, ensure_ascii=False)))
        time.sleep(10)
    raise ApiError('contenitore %s: ancora in elaborazione dopo 2 minuti' % container_id)


def image_dims(data):
    """Dimensioni (w, h) di un JPEG o PNG dai primi byte, o None."""
    if data[:8] == b'\x89PNG\r\n\x1a\n' and len(data) >= 24:
        w = struct.unpack('>I', data[16:20])[0]
        h = struct.unpack('>I', data[20:24])[0]
        return w, h
    if data[:2] == b'\xff\xd8':
        i = 2
        while i < len(data) - 9:
            if data[i] != 0xFF:
                i += 1
                continue
            m = data[i + 1]
            if m in (0xC0, 0xC1, 0xC2):
                h = struct.unpack('>H', data[i + 5:i + 7])[0]
                w = struct.unpack('>H', data[i + 7:i + 9])[0]
                return w, h
            ln = struct.unpack('>H', data[i + 2:i + 4])[0]
            i += 2 + ln
    return None


def check_image_url(url):
    """Controlla che un'immagine sia usabile da Instagram.

    Ritorna (ok, motivo, (w, h)). Regole Instagram per le foto del feed:
    JPEG/PNG, larghezza e altezza >= 320 px, aspect ratio tra 4:5 (0.8)
    e 1.91:1. Un'immagine fuori da questi limiti fa andare il
    contenitore in ERROR (caso visto nella run #1: 280x500, ratio 0.56).
    Fa solo HEAD + un GET parziale (primi 64 KB) sull'host
    dell'immagine, MAI verso Meta."""
    try:
        req = urllib.request.Request(
            url, headers={'User-Agent': 'offertespaziali-social/1.0'},
            method='HEAD')
        with urllib.request.urlopen(req, timeout=20) as r:
            if r.status != 200:
                return False, 'HTTP %s' % r.status, None
            ctype = (r.headers.get('Content-Type') or '').split(';')[0].strip()
            if ctype not in ('image/jpeg', 'image/png'):
                return False, 'Content-Type %s (serve image/jpeg o image/png)' % ctype, None
    except urllib.error.HTTPError as e:
        return False, 'HEAD HTTP %s' % e.code, None
    except Exception as e:
        return False, 'HEAD non raggiungibile: %s' % e, None
    try:
        req = urllib.request.Request(
            url, headers={'User-Agent': 'offertespaziali-social/1.0',
                          'Range': 'bytes=0-65535'})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read(65536)
    except Exception as e:
        return False, 'GET non riuscito: %s' % e, None
    dims = image_dims(data)
    if not dims:
        return False, 'formato immagine non riconosciuto (serve JPEG o PNG)', None
    w, h = dims
    if w < 320 or h < 320:
        return False, 'dimensioni %dx%d: minimo 320x320' % (w, h), dims
    ratio = w / h
    if ratio < 0.8 or ratio > 1.91:
        return False, 'aspect ratio %.2f fuori da 0.80-1.91 (%dx%d)' % (ratio, w, h), dims
    return True, 'ok %dx%d ratio %.2f' % (w, h, ratio), dims


def filter_slides(slides):
    """Verifica le immagini e scarta le slide non pubblicabili.

    Una slide con immagine non raggiungibile o fuori dai limiti
    Instagram viene saltata con un motivo nel log; le altre vanno
    avanti. Se non resta nessuna slide, errore chiaro invece di un
    contenitore ERROR di Meta. Controlla solo gli host delle immagini,
    MAI Meta: in dry-run viene chiamata lo stesso (la dry-run non fa
    chiamate Meta, ma scarica le immagini per generare quelle con
    prezzo)."""
    ok_slides = []
    ratios = []
    for c in slides:
        url = public_image_url(c['img'])
        ok, motivo, dims = check_image_url(url)
        print('Slide "%s": immagine %s -> %s'
              % (short(c['titolo'], 45), url, motivo))
        if ok:
            ok_slides.append(c)
            ratios.append(dims[0] / dims[1])
        else:
            print('Slide "%s" SALTATA: %s' % (short(c['titolo'], 45), motivo))
    if slides and not ok_slides:
        raise ApiError('nessuna slide con immagine valida per Instagram '
                       '(%d slide scartate, vedi log sopra)' % len(slides))
    if ratios and max(ratios) - min(ratios) > 0.05:
        print('ATTENZIONE: le slide hanno aspect ratio diversi (%.2f-%.2f): '
              'Instagram ritaglia il carosello al ratio della prima slide; '
              'se il contenitore padre va in ERROR, uniformare i ratio.'
              % (min(ratios), max(ratios)))
    return ok_slides


def today_str():
    """Data di oggi (Europe/Rome) come YYYY-MM-DD, per i nomi file."""
    try:
        if ZoneInfo is not None:
            return datetime.now(ZoneInfo('Europe/Rome')).strftime('%Y-%m-%d')
    except Exception:
        pass
    return date.today().isoformat()


_FONT_BOLD = [
    '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',
    'DejaVuSans-Bold.ttf',
]
_FONT_REG = [
    '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
    'DejaVuSans.ttf',
]


def _load_font(size, bold=True):
    """Font TrueType (DejaVu/Liberation, presenti sui runner Ubuntu);
    se mancano, font di base con avviso nel log."""
    for path in (_FONT_BOLD if bold else _FONT_REG):
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    print('ATTENZIONE: nessun font TrueType trovato, uso il font di base '
          '(testo piccolo).')
    return ImageFont.load_default()


def overlay_price_image(card, day):
    """Genera l'immagine della slide con il prezzo sovraimpresso.

    Scarica l'immagine originale, disegna in basso una banda scura
    semitrasparente con il prezzo grande e, sotto, il prezzo vecchio
    barrato + sconto (es. "invece di 19,08 € · −65%"). Salva in
    img/social/<id>-<data>.jpg, stesse dimensioni dell'originale
    (ratio invariato), e ritorna (percorso locale, URL pubblico GitHub
    Pages). Se il file esiste gia', lo riusa senza riscaricare.
    Solleva ApiError con messaggio chiaro se Pillow manca o l'immagine
    non si scarica/legge."""
    if not HAVE_PIL:
        raise ApiError('Pillow (PIL) non installata: serve "pip install pillow" '
                       'nel workflow prima di lanciare lo script '
                       '(vedi tools/SOCIAL_SETUP.md)')
    os.makedirs(SOCIAL_IMG_DIR, exist_ok=True)
    fname = '%s-%s.jpg' % (card['id'], day)
    path = os.path.join(SOCIAL_IMG_DIR, fname)
    url = SOCIAL_IMG_URL + fname
    if os.path.exists(path) and os.path.getsize(path) > 0:
        print('Immagine con prezzo gia\' pronta: %s' % path)
        return path, url
    src = public_image_url(card['img'])
    try:
        req = urllib.request.Request(
            src, headers={'User-Agent': 'offertespaziali-social/1.0'})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
    except Exception as e:
        raise ApiError('download immagine "%s" fallito: %s'
                       % (short(card['titolo'], 45), e))
    try:
        img = Image.open(io.BytesIO(data)).convert('RGB')
    except Exception as e:
        raise ApiError('immagine "%s" non leggibile da Pillow: %s'
                       % (short(card['titolo'], 45), e))
    w, h = img.size
    prezzo = (card.get('prezzo') or '').strip()
    prima = (card.get('prima') or '').strip()
    sconto = (card.get('sconto') or '').strip()
    if prima and sconto:
        sub = 'invece di %s · %s' % (prima, sconto)
    elif prima:
        sub = 'invece di %s' % prima
    elif sconto:
        sub = sconto
    else:
        sub = ''
    price_size = max(30, w // 9)
    sub_size = max(18, w // 18)
    pad = max(12, w // 40)
    band_h = pad + price_size + pad
    if sub:
        band_h += pad // 2 + sub_size
    max_band = int(h * 0.34)
    if band_h > max_band:
        scale = max_band / band_h
        price_size = max(20, int(price_size * scale))
        sub_size = max(14, int(sub_size * scale))
        pad = max(8, int(pad * scale))
        band_h = pad + price_size + pad
        if sub:
            band_h += pad // 2 + sub_size
    img = img.convert('RGBA')
    overlay = Image.new('RGBA', (w, band_h), (0, 0, 0, 178))
    img.paste(overlay, (0, h - band_h), overlay)
    draw = ImageDraw.Draw(img)
    y_price = h - band_h + pad
    draw.text((pad, y_price), prezzo,
              font=_load_font(price_size, bold=True), fill=(255, 255, 255))
    if sub:
        y_sub = y_price + price_size + pad // 2
        sub_font = _load_font(sub_size, bold=False)
        draw.text((pad, y_sub), sub, font=sub_font, fill=(230, 230, 230))
        if prima:
            prefix = 'invece di '
            x0 = pad + draw.textlength(prefix, font=sub_font)
            x1 = x0 + draw.textlength(prima, font=sub_font)
            ly = y_sub + sub_size // 2
            draw.line([(x0, ly), (x1, ly)], fill=(255, 90, 90),
                      width=max(2, sub_size // 10))
    img.convert('RGB').save(path, 'JPEG', quality=88, optimize=True)
    print('Immagine con prezzo: %s (%dx%d) -> %s' % (path, w, h, url))
    return path, url


def prune_social_images(day, keep_days=7):
    """Cancella le immagini con prezzo piu' vecchie di keep_days giorni.

    La data e' nel nome file (<id>-YYYY-MM-DD.jpg). Restano solo quelle
    del giorno corrente + ultimi 7 giorni."""
    try:
        today = date.fromisoformat(day)
    except ValueError:
        return
    for path in glob.glob(os.path.join(SOCIAL_IMG_DIR, '*.jpg')):
        m = re.search(r'-(\d{4}-\d{2}-\d{2})\.jpg$', os.path.basename(path))
        if not m:
            continue
        try:
            d = date.fromisoformat(m.group(1))
        except ValueError:
            continue
        if (today - d).days > keep_days:
            print('Pulizia immagine vecchia: %s' % path)
            try:
                os.unlink(path)
            except OSError:
                pass


def wait_for_url(url, tries=18, delay=10):
    """Aspetta che un URL risponda HTTP 200 (GitHub Pages dopo il push).

    GitHub Pages impiega qualche decina di secondi a servire i file
    appena pushati: se Meta li scaricasse troppo presto, il contenitore
    andrebbe in ERROR. Ritorna True se live, False se dopo ~3 minuti
    ancora no. Solo HEAD, MAI verso Meta."""
    for i in range(tries):
        try:
            req = urllib.request.Request(
                url, headers={'User-Agent': 'offertespaziali-social/1.0'},
                method='HEAD')
            with urllib.request.urlopen(req, timeout=20) as r:
                if r.status == 200:
                    print('URL live: %s (dopo %d s)' % (url, i * delay))
                    return True
        except Exception:
            pass
        time.sleep(delay)
    print('URL NON live dopo %d s: %s' % (tries * delay, url))
    return False


def prepare_images(slides, wait_live=False, limit=None):
    """Valida le slide e genera le immagini con prezzo.

    Ritorna (slide_valide, urls_pubblici) allineati. Le slide con
    immagine originale non valida vengono scartate (filter_slides);
    quelle la cui immagine non si scarica vengono saltate con il
    motivo nel log. In dry-run wait_live=False: genera in locale e
    non aspetta Pages (niente push in dry-run). In pubblicazione
    wait_live=True: aspetta che ogni URL GitHub Pages risponda 200
    prima di usarlo e verifica l'immagine generata con
    check_image_url."""
    day = today_str()
    prune_social_images(day)
    slides = filter_slides(slides)
    if limit is None:
        limit = MAX_SLIDES
    slides = slides[:limit]
    ok_slides, urls = [], []
    for c in slides:
        try:
            path, url = overlay_price_image(c, day)
        except ApiError as e:
            print('Slide "%s" SALTATA: %s' % (short(c['titolo'], 45), e))
            continue
        ok_slides.append(c)
        urls.append(url)
    if slides and not ok_slides:
        raise ApiError('nessuna slide con immagine generata '
                       '(%d slide scartate)' % len(slides))
    if wait_live:
        for c, url in zip(ok_slides, urls):
            if not wait_for_url(url):
                raise ApiError('immagine con prezzo non ancora live su '
                               'GitHub Pages: %s (il push di img/social/ '
                               'deve precedere la pubblicazione)' % url)
            ok, motivo, _ = check_image_url(url)
            if not ok:
                raise ApiError('immagine generata non valida per Instagram '
                               '(%s): %s' % (url, motivo))
    return ok_slides, urls


def resolve_ig():
    """ULTIMO fallback: trova (page_token, ig_id) via /me/accounts.

    Con un token business-scoped /me/accounts restituisce 0 Pagine: e'
    atteso, quindi questa funzione viene chiamata SOLO se IG_USER_ID non
    e' noto o la verifica diretta fallisce. Non solleva: ritorna
    (None, None) se non trova niente. Stampa solo nomi/ID, MAI token."""
    r = api('GET', '%s/me/accounts' % FB, {
        'fields': 'name,instagram_business_account{id,username},access_token',
        'limit': '100', 'access_token': IG_USER_TOKEN})
    pages = r.get('data', [])
    print('Instagram: /me/accounts trova %d Pagine.' % len(pages))
    for p in pages:
        ig = p.get('instagram_business_account') or {}
        print('Instagram: Pagina "%s" (id %s), IG collegato: %s'
              % (p.get('name'), p.get('id'), ig.get('username') or 'nessuno'))
        if ig.get('username') == IG_USERNAME:
            return p.get('access_token'), ig.get('id')
    for p in pages:
        if (p.get('name') or '').strip().lower() == IG_PAGE_NAME.lower():
            print('Instagram: fallback per nome Pagina "%s".' % IG_PAGE_NAME)
            return p.get('access_token'), IG_USER_ID
    if IG_PAGE_ID:
        print('Instagram: fallback per ID Pagina %s.' % IG_PAGE_ID)
        page = api('GET', '%s/%s' % (FB, IG_PAGE_ID), {
            'fields': 'name,instagram_business_account{id,username},access_token',
            'access_token': IG_USER_TOKEN})
        ig = page.get('instagram_business_account') or {}
        if page.get('access_token'):
            return page.get('access_token'), ig.get('id') or IG_USER_ID
    return None, None


def verify_ig_id(page_token, ig_id):
    if not ig_id:
        return False
    try:
        me = api('GET', '%s/%s' % (FB, ig_id),
                 {'fields': 'username', 'access_token': page_token})
    except ApiError as e:
        print('Instagram: verifica IG id %s fallita: %s' % (ig_id, e))
        return False
    ok = me.get('username') == IG_USERNAME
    print('Instagram: verifica IG id %s -> username %s (%s)'
          % (ig_id, me.get('username'), 'ok' if ok else 'NON CORRISPONDE'))
    return ok


def publish_instagram(slides, caption):
    """Ritorna l'id del post pubblicato. Solleva ApiError se fallisce.

    Percorso principale (Facebook Login for Business): IG_USER_TOKEN +
    IG_USER_ID, verificato con GET /{ig-id}?fields=username. Se
    IG_PAGE_TOKEN e' presente viene usato al suo posto. La ricerca via
    /me/accounts (resolve_ig) e' solo un ultimo fallback, mai bloccante
    se IG_USER_ID e' noto: con token business-scoped /me/accounts
    restituisce 0 Pagine ed e' atteso."""
    token, ig_id = None, None
    if IG_PAGE_TOKEN and IG_USER_ID:
        token, ig_id = IG_PAGE_TOKEN, IG_USER_ID
        print('Instagram: uso IG_PAGE_TOKEN + IG_USER_ID %s.' % ig_id)
    elif IG_USER_TOKEN and IG_USER_ID:
        if verify_ig_id(IG_USER_TOKEN, IG_USER_ID):
            token, ig_id = IG_USER_TOKEN, IG_USER_ID
            print('Instagram: uso IG_USER_TOKEN (business-scoped) + IG_USER_ID %s.' % ig_id)
        else:
            print('Instagram: verifica diretta fallita, provo il fallback /me/accounts.')
    if not token:
        if not IG_USER_TOKEN:
            raise ApiError('manca IG_USER_TOKEN: impossibile pubblicare su Instagram')
        token, ig_id = resolve_ig()
        if not token:
            raise ApiError('nessuna Pagina con Instagram %s e IG_USER_ID non '
                           'verificabile: /me/accounts restituisce 0 Pagine con '
                           'token business-scoped (atteso); controlla che '
                           'IG_USER_TOKEN sia valido e IG_USER_ID sia %s'
                           % (IG_USERNAME, IG_USER_ID))
        if not verify_ig_id(token, ig_id):
            raise ApiError('IG id %s non verificato come %s' % (ig_id, IG_USERNAME))
    slides, urls = prepare_images(slides, wait_live=True)
    if len(urls) == 1:
        print('Instagram: creo contenitore per "%s" (%s)'
              % (short(slides[0]['titolo'], 45), urls[0]))
        cont = api('POST', '%s/%s/media' % (FB, ig_id),
                   {'image_url': urls[0], 'caption': caption, 'access_token': token})
        print('Instagram: contenitore %s per "%s"'
              % (cont['id'], short(slides[0]['titolo'], 45)))
        poll_status(FB, cont['id'], token, 'status_code')
        pub = api('POST', '%s/%s/media_publish' % (FB, ig_id),
                  {'creation_id': cont['id'], 'access_token': token})
        return pub.get('id')
    children = []
    for c, u in zip(slides, urls):
        cont = api('POST', '%s/%s/media' % (FB, ig_id),
                   {'image_url': u, 'is_carousel_item': 'true', 'access_token': token})
        print('Instagram: contenitore figlio %s per "%s"'
              % (cont['id'], short(c['titolo'], 45)))
        children.append(cont['id'])
    for cid in children:
        poll_status(FB, cid, token, 'status_code')
    parent = api('POST', '%s/%s/media' % (FB, ig_id),
                 {'media_type': 'CAROUSEL', 'children': ','.join(children),
                  'caption': caption, 'access_token': token})
    poll_status(FB, parent['id'], token, 'status_code')
    pub = api('POST', '%s/%s/media_publish' % (FB, ig_id),
              {'creation_id': parent['id'], 'access_token': token})
    return pub.get('id')


def publish_threads(slides, text):
    """Ritorna l'id del post pubblicato. Solleva ApiError se fallisce."""
    if not TH_TOKEN:
        raise ApiError('manca THREADS_ACCESS_TOKEN')
    th_id = TH_USER_ID
    if not th_id:
        me = api('GET', '%s/me' % TH, {'fields': 'id,username', 'access_token': TH_TOKEN})
        th_id = me.get('id')
        if not th_id:
            raise ApiError('token Threads non valido (GET /me senza id)')
    slides, urls = prepare_images(slides, wait_live=True)
    if len(urls) == 1:
        cont = api('POST', '%s/%s/threads' % (TH, th_id),
                   {'media_type': 'IMAGE', 'image_url': urls[0],
                    'text': text, 'access_token': TH_TOKEN})
        print('Threads: contenitore %s per "%s"'
              % (cont['id'], short(slides[0]['titolo'], 45)))
        poll_status(TH, cont['id'], TH_TOKEN, 'status')
        pub = api('POST', '%s/%s/threads_publish' % (TH, th_id),
                  {'creation_id': cont['id'], 'access_token': TH_TOKEN})
        return pub.get('id')
    children = []
    for c, u in zip(slides, urls):
        cont = api('POST', '%s/%s/threads' % (TH, th_id),
                   {'media_type': 'IMAGE', 'image_url': u,
                    'is_carousel_item': 'true', 'access_token': TH_TOKEN})
        print('Threads: contenitore figlio %s per "%s"'
              % (cont['id'], short(c['titolo'], 45)))
        children.append(cont['id'])
    for cid in children:
        poll_status(TH, cid, TH_TOKEN, 'status')
    parent = api('POST', '%s/%s/threads' % (TH, th_id),
                 {'media_type': 'CAROUSEL', 'children': ','.join(children),
                  'text': text, 'access_token': TH_TOKEN})
    poll_status(TH, parent['id'], TH_TOKEN, 'status')
    pub = api('POST', '%s/%s/threads_publish' % (TH, th_id),
              {'creation_id': parent['id'], 'access_token': TH_TOKEN})
    return pub.get('id')


def publish_facebook(slides, caption):
    """Ritorna l'id del post pubblicato sulla Pagina. Solleva ApiError se fallisce.

    Una foto: POST /{page-id}/photos (url + caption). Piu' foto:
    una POST /{page-id}/photos con published=false per foto (foto non
    pubblicate, ritornano l'id), poi POST /{page-id}/feed con
    attached_media (lista JSON di {"media_fbid": id}) e message.
    Meta scarica le foto dagli URL pubblici GitHub Pages (preparati da
    prepare_images con wait_live=True, come per Instagram/Threads)."""
    if not FB_PAGE_TOKEN:
        raise ApiError('manca FB_PAGE_TOKEN: la Pagina Facebook viene saltata '
                       '(vedi tools/SOCIAL_SETUP.md passo 6 per creare il Secret)')
    if not FB_PAGE_ID:
        raise ApiError('manca FB_PAGE_ID: id della Pagina Facebook non configurato')
    slides, urls = prepare_images(slides, wait_live=True)
    if len(urls) == 1:
        print('Facebook: pubblico foto "%s" (%s)'
              % (short(slides[0]['titolo'], 45), urls[0]))
        pub = api('POST', '%s/%s/photos' % (FB, FB_PAGE_ID),
                  {'url': urls[0], 'caption': caption,
                   'access_token': FB_PAGE_TOKEN})
        return pub.get('post_id') or pub.get('id')
    fbids = []
    for c, u in zip(slides, urls):
        r = api('POST', '%s/%s/photos' % (FB, FB_PAGE_ID),
                {'url': u, 'published': 'false', 'access_token': FB_PAGE_TOKEN})
        print('Facebook: foto non pubblicata %s per "%s"'
              % (r.get('id'), short(c['titolo'], 45)))
        if not r.get('id'):
            raise ApiError('Facebook: /photos senza id: %s' % r)
        fbids.append(r['id'])
    attached = json.dumps([{'media_fbid': fid} for fid in fbids])
    pub = api('POST', '%s/%s/feed' % (FB, FB_PAGE_ID),
              {'message': caption, 'attached_media': attached,
               'access_token': FB_PAGE_TOKEN})
    return pub.get('id')


def pick_slides(errori, offerte, done, limit):
    """Slide per un social: errori prima, poi offerte; solo quelle non ancora
    pubblicate SU QUEL social e con immagine pubblica."""
    slides = []
    for c in errori + offerte:
        if c['id'] in done:
            continue
        if public_image_url(c['img']):
            slides.append(c)
        if len(slides) >= limit:
            break
    return slides


def main():
    cards = load_cards()
    try:
        state = json.load(open(STATE))
    except Exception:
        state = {'instagram': [], 'threads': [], 'facebook': []}
    done_ig = set(state.get('instagram', []))
    done_th = set(state.get('threads', []))
    done_fb = set(state.get('facebook', []))
    errori = [c for c in cards['errori_oggi']]
    # Modalita' solo-errori: forzata da ERRORS_ONLY/--errors-only fuori
    # dalle corse su push. Su push di index.html decide full_publish_due:
    # se il carosello completo di oggi e' gia' uscito (o non sono ancora
    # le 09:00) pubblica solo i nuovi errori; se l'avvio programmato
    # delle 09:00 e' saltato, la prima corsa su push dopo le 09:00
    # pubblica il carosello completo (errori + offerte piu' scontate).
    # (Il workflow imposta ERRORS_ONLY=1 su ogni push: qui viene ignorato
    # perche' la decisione spetta a full_publish_due.)
    if os.environ.get('GITHUB_EVENT_NAME') == 'push':
        errors_only = not full_publish_due(state)
    else:
        errors_only = ERRORS_ONLY
    offerte = [] if errors_only else sorted(cards['offerte'], key=lambda c: -c['pct'])
    if errors_only:
        print('Modalita\' solo-errori: pubblico solo gli errori di prezzo '
              'di oggi (%d in griglia).' % len(errori))
    # Carosello completo una volta al giorno PER PIATTAFORMA: se Instagram
    # fallisce (es. limite richieste) ma Threads/Facebook sono usciti, la
    # corsa successiva riprova solo Instagram e non ripubblica sugli altri
    # social le schede successive in classifica.
    oggi = _now_rome().date().isoformat()
    per_piattaforma = state.get('last_full_publish_by_platform') or {}
    def offerte_per(nome):
        if errors_only or per_piattaforma.get(nome) == oggi:
            return []
        return offerte
    # Pool largo: il filtro immagini puo' scartare molte slide (dimensioni/
    # ratio fuori dai limiti Instagram); prepare_images tiene le prime
    # MAX_SLIDES valide. Con pool = MAX_SLIDES, il 17/12/2026 restava una
    # sola slide valida e Threads/Facebook fallivano a vuoto.
    pool = MAX_SLIDES * 3
    slides_ig = pick_slides(errori, offerte_per('instagram'), done_ig, pool)
    slides_th = pick_slides(errori, offerte_per('threads'), done_th, pool)
    slides_fb = pick_slides(errori, offerte_per('facebook'), done_fb, pool)
    if not slides_ig and not slides_th and not slides_fb:
        print('Nessuna scheda nuova per i social.')
        if not errors_only and '--prepare-only' not in sys.argv and not DRY:
            state['last_full_publish'] = _now_rome().isoformat(timespec='seconds')
            json.dump(state, open(STATE, 'w'), indent=1)
        return 0
    if '--prepare-only' in sys.argv:
        # Solo generazione immagini con prezzo (step del workflow prima
        # del commit+push di img/social/): niente Meta, niente stato.
        tutte = {c['id']: c for c in slides_ig + slides_th + slides_fb}
        prep, urls = prepare_images(list(tutte.values()), limit=MAX_SLIDES * 3)
        print('Immagini con prezzo pronte: %d' % len(prep))
        for c, u in zip(prep, urls):
            print('- %s | %s' % (short(c['titolo'], 45), u))
        return 0
    if DRY:
        for nome, slides in (('INSTAGRAM', slides_ig), ('THREADS', slides_th),
                             ('FACEBOOK', slides_fb)):
            prep, urls = prepare_images(slides)
            ha_errori = any(c['errore'] for c in prep)
            if nome == 'INSTAGRAM':
                txt = ig_caption(prep, ha_errori)
            elif nome == 'THREADS':
                txt = th_text(prep, ha_errori)
            else:
                txt = fb_caption(prep, ha_errori)
            print('--- %s: %d slide ---' % (nome, len(prep)))
            for c, u in zip(prep, urls):
                print('- %s | %s | %s | %s' % (c['titolo'], c['prezzo'], c['sconto'], u))
            print('--- %s immagini con prezzo (locali, senza push) ---' % nome)
            for c, u in zip(prep, urls):
                print('- %s -> %s' % (os.path.join(SOCIAL_IMG_DIR, u.rsplit('/', 1)[-1]), u))
            print('--- %s testo (%d caratteri) ---\n%s' % (nome, len(txt), txt))
            if nome == 'FACEBOOK' and not FB_PAGE_TOKEN:
                print('--- FACEBOOK: saltato in una corsa vera perche\' '
                      'FB_PAGE_TOKEN non configurato (vedi '
                      'tools/SOCIAL_SETUP.md passo 6) ---')
        print('DRY RUN: niente pubblicato.')
        return 0
    if not IG_USER_TOKEN and not IG_PAGE_TOKEN and not TH_TOKEN and not FB_PAGE_TOKEN:
        print('Token social non configurati (IG_USER_TOKEN / THREADS_ACCESS_TOKEN / FB_PAGE_TOKEN): niente da fare.')
        print('Vedi tools/SOCIAL_SETUP.md per la configurazione.')
        return 0
    risultati, falliti = {}, False
    if (IG_USER_TOKEN or IG_PAGE_TOKEN) and slides_ig:
        try:
            # Prepara qui (filtra le slide non valide e genera/riusa le
            # immagini con prezzo) cosi' la didascalia elenca solo le
            # slide che verranno davvero pubblicate; publish_instagram
            # riusa i file e aspetta che gli URL siano live su Pages.
            slides_ig_ok, _ = prepare_images(slides_ig)
            pid = publish_instagram(slides_ig_ok, ig_caption(slides_ig_ok, any(c['errore'] for c in slides_ig_ok)))
            risultati['instagram'] = 'pubblicato %s' % pid
            state['instagram'] = sorted(done_ig | {c['id'] for c in slides_ig_ok})
        except ApiError as e:
            risultati['instagram'] = 'ERRORE: %s' % e
            print('::error::Instagram: %s' % e)
            falliti = True
    elif not slides_ig:
        risultati['instagram'] = 'niente di nuovo'
    else:
        risultati['instagram'] = 'saltato (token non configurato)'
    if TH_TOKEN and slides_th:
        try:
            slides_th_ok, _ = prepare_images(slides_th)
            pid = publish_threads(slides_th_ok, th_text(slides_th_ok, any(c['errore'] for c in slides_th_ok)))
            risultati['threads'] = 'pubblicato %s' % pid
            state['threads'] = sorted(done_th | {c['id'] for c in slides_th_ok})
        except ApiError as e:
            risultati['threads'] = 'ERRORE: %s' % e
            print('::error::Threads: %s' % e)
            falliti = True
    elif not slides_th:
        risultati['threads'] = 'niente di nuovo'
    else:
        risultati['threads'] = 'saltato (token non configurato)'
    if FB_PAGE_TOKEN and slides_fb:
        try:
            slides_fb_ok, _ = prepare_images(slides_fb)
            pid = publish_facebook(slides_fb_ok, fb_caption(slides_fb_ok, any(c['errore'] for c in slides_fb_ok)))
            risultati['facebook'] = 'pubblicato %s' % pid
            state['facebook'] = sorted(done_fb | {c['id'] for c in slides_fb_ok})
        except ApiError as e:
            risultati['facebook'] = 'ERRORE: %s' % e
            print('::error::Facebook: %s' % e)
            falliti = True
    elif not slides_fb:
        risultati['facebook'] = 'niente di nuovo'
    else:
        risultati['facebook'] = ('saltato (FB_PAGE_TOKEN non configurato: '
                                 'vedi tools/SOCIAL_SETUP.md passo 6)')
    if not errors_only:
        # Registra le piattaforme il cui carosello di oggi e' uscito (o non
        # aveva niente di nuovo), anche se un'altra e' fallita: cosi' la
        # riprova riguarda solo la piattaforma mancante.
        for nome, slides in (('instagram', slides_ig), ('threads', slides_th),
                             ('facebook', slides_fb)):
            if not slides or risultati.get(nome, '').startswith('pubblicato'):
                per_piattaforma[nome] = oggi
        state['last_full_publish_by_platform'] = per_piattaforma
        if not falliti:
            state['last_full_publish'] = _now_rome().isoformat(timespec='seconds')
    json.dump(state, open(STATE, 'w'), indent=1)
    salva_stato_su_github()
    for k, v in risultati.items():
        print('%s: %s' % (k.capitalize(), v))
    return 1 if falliti else 0


def salva_stato_su_github():
    """Committa tools/social_state.json da dentro lo script (solo in
    GitHub Actions, con le credenziali persistite da actions/checkout).
    Serve perche' se una piattaforma fallisce lo script esce con errore
    e lo step di salvataggio del workflow viene saltato: senza questo,
    le uscite gia' avvenute non vengono registrate e la corsa
    successiva le ripubblica (duplicati Instagram/Threads 2026-12-16).
    Lo step del workflow resta come rete di sicurezza (no-op se lo
    stato e' gia' committato)."""
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        return
    def git(*args):
        return subprocess.run(['git'] + list(args), cwd=ROOT,
                              capture_output=True, text=True)
    if not git('status', '--porcelain', 'tools/social_state.json').stdout.strip():
        return
    git('config', 'user.name', 'offertespaziali-bot')
    git('config', 'user.email', 'actions@users.noreply.github.com')
    git('add', 'tools/social_state.json')
    if git('commit', '-m', 'Social: schede pubblicate').returncode != 0:
        print('ATTENZIONE: commit dello stato social fallito')
        return
    for _ in range(3):
        if git('push', 'origin', 'HEAD:main').returncode == 0:
            print('Stato social salvato su GitHub.')
            return
        git('pull', '--rebase', '--autostash', 'origin', 'main')
        time.sleep(5)
    print('ATTENZIONE: push dello stato social fallito dopo 3 tentativi')


if __name__ == '__main__':
    sys.exit(main())
