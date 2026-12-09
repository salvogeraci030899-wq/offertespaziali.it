#!/usr/bin/env python3
"""Pubblica ogni giorno su Instagram e Threads le schede nuove di index.html.

Un post al giorno, in carosello (fino a MAX_SLIDES foto): prima gli errori di
prezzo di oggi, poi le offerte piu' scontate. Niente pubblicazione su salvo.grc.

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
  SITE_URL             indirizzo del sito (predef. GitHub Pages)
  MAX_SLIDES           quante foto al massimo nel carosello (predef. 6)
  DRY_RUN=1            stampa slide e testi senza chiamare Meta
Lo stato delle schede gia' pubblicate sta in tools/social_state.json
(separato per Instagram e Threads: se un social fallisce, l'altro riprova
il giorno dopo).
"""
import json, os, re, struct, sys, time, urllib.error, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from site_cards import load_cards, public_image_url, SITE as DEFAULT_SITE

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, 'tools', 'social_state.json')
FB = 'https://graph.facebook.com/v26.0'
TH = 'https://graph.threads.net/v1.0'
SITE = os.environ.get('SITE_URL', DEFAULT_SITE).strip().rstrip('/') + '/'
SITE_SHORT = SITE.replace('https://', '').rstrip('/')
IG_USER_TOKEN = os.environ.get('IG_USER_TOKEN', '').strip()
IG_PAGE_TOKEN = os.environ.get('IG_PAGE_TOKEN', '').strip()
IG_USER_ID = os.environ.get('IG_USER_ID', '17841409260785197').strip()
IG_PAGE_ID = os.environ.get('IG_PAGE_ID', '61597598932469').strip()
IG_PAGE_NAME = 'Offerte Spaziali'
IG_USERNAME = os.environ.get('IG_USERNAME', 'offertespaziali.it').strip()
TH_TOKEN = os.environ.get('THREADS_ACCESS_TOKEN', '').strip()
TH_USER_ID = os.environ.get('THREADS_USER_ID', '').strip()
MAX_SLIDES = int(os.environ.get('MAX_SLIDES', '6'))
DRY = os.environ.get('DRY_RUN') == '1'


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
              '#offerte #erroridiprezzo #amazon #sconti']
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
    contenitore ERROR di Meta. In DRY_RUN non viene chiamata (la
    dry-run non fa nessuna chiamata HTTP, nemmeno alle immagini)."""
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
    slides = filter_slides(slides)
    urls = [public_image_url(c['img']) for c in slides]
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
    slides = filter_slides(slides)
    urls = [public_image_url(c['img']) for c in slides]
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
        state = {'instagram': [], 'threads': []}
    done_ig = set(state.get('instagram', []))
    done_th = set(state.get('threads', []))
    errori = [c for c in cards['errori_oggi']]
    offerte = sorted(cards['offerte'], key=lambda c: -c['pct'])
    slides_ig = pick_slides(errori, offerte, done_ig, MAX_SLIDES)
    slides_th = pick_slides(errori, offerte, done_th, MAX_SLIDES)
    if not slides_ig and not slides_th:
        print('Nessuna scheda nuova per i social.')
        return 0
    if DRY:
        for nome, slides in (('INSTAGRAM', slides_ig), ('THREADS', slides_th)):
            ha_errori = any(c['errore'] for c in slides)
            txt = ig_caption(slides, ha_errori) if nome == 'INSTAGRAM' else th_text(slides, ha_errori)
            print('--- %s: %d slide ---' % (nome, len(slides)))
            for c in slides:
                print('- %s | %s | %s | %s' % (c['titolo'], c['prezzo'], c['sconto'], public_image_url(c['img'])))
            print('--- %s testo (%d caratteri) ---\n%s' % (nome, len(txt), txt))
        print('DRY RUN: niente pubblicato.')
        return 0
    if not IG_USER_TOKEN and not IG_PAGE_TOKEN and not TH_TOKEN:
        print('Token social non configurati (IG_USER_TOKEN / THREADS_ACCESS_TOKEN): niente da fare.')
        print('Vedi tools/SOCIAL_SETUP.md per la configurazione.')
        return 0
    risultati, falliti = {}, False
    if (IG_USER_TOKEN or IG_PAGE_TOKEN) and slides_ig:
        try:
            pid = publish_instagram(slides_ig, ig_caption(slides_ig, any(c['errore'] for c in slides_ig)))
            risultati['instagram'] = 'pubblicato %s' % pid
            state['instagram'] = sorted(done_ig | {c['id'] for c in slides_ig})
        except ApiError as e:
            risultati['instagram'] = 'ERRORE: %s' % e
            falliti = True
    elif not slides_ig:
        risultati['instagram'] = 'niente di nuovo'
    else:
        risultati['instagram'] = 'saltato (token non configurato)'
    if TH_TOKEN and slides_th:
        try:
            pid = publish_threads(slides_th, th_text(slides_th, any(c['errore'] for c in slides_th)))
            risultati['threads'] = 'pubblicato %s' % pid
            state['threads'] = sorted(done_th | {c['id'] for c in slides_th})
        except ApiError as e:
            risultati['threads'] = 'ERRORE: %s' % e
            falliti = True
    elif not slides_th:
        risultati['threads'] = 'niente di nuovo'
    else:
        risultati['threads'] = 'saltato (token non configurato)'
    json.dump(state, open(STATE, 'w'), indent=1)
    for k, v in risultati.items():
        print('%s: %s' % (k.capitalize(), v))
    return 1 if falliti else 0


if __name__ == '__main__':
    sys.exit(main())
