#!/usr/bin/env python3
"""Rinnova i token social prima che scadano e aggiorna i Secret GitHub.

Eseguito dal workflow .github/workflows/social-refresh.yml (ogni domenica,
piu' avvio manuale). Senza intervento di Salvatore, finche' i token sono
ancora validi e il PAT GitHub non e' scaduto/revocato.

Cosa rinnova:
  IG_USER_TOKEN (Facebook, long-lived, ~60 giorni):
    GET graph.facebook.com/oauth/access_token
      ?grant_type=fb_exchange_token&client_id=APP_ID&client_secret=APP_SECRET
      &fb_exchange_token=<token attuale>
    Il token vecchio resta valido fino alla sua scadenza originale, quindi
    il rinnovo non interrompe le pubblicazioni. Il token viene verificato
    con GET /{IG_USER_ID}?fields=username usando il token stesso: se lo
    username e' offertespaziali.it, il token e' buono e viene salvato.
    ATTENZIONE: il token e' generato via Facebook Login for Business, quindi
    e' un token "business-scoped" legato direttamente all'account Instagram:
    /me/accounts NON e' il percorso giusto per lui e restituisce 0 Pagine
    (atteso, non un errore). Per questo IG_PAGE_TOKEN NON serve piu' in
    questo flusso: se non si riesce a derivarlo, il rinnovo NON fallisce;
    la pubblicazione usa direttamente IG_USER_TOKEN + IG_USER_ID (vedi
    tools/social_post.py).
  Facebook: la pubblicazione usa un Page access token (Secret
    FB_PAGE_TOKEN, vedi tools/SOCIAL_SETUP.md passo 6). Un Page token
    ricavato da un token utente long-lived non scade, quindi il passo 6
    e' una tantum e NON serve un rinnovo settimanale. Questo script ci
    prova comunque: se /me/accounts (con il token IG rinnovato)
    restituisce una Pagina, salva il suo Page token anche come
    FB_PAGE_TOKEN. Con il token attuale (business-scoped, Facebook
    Login for Business) /me/accounts restituisce 0 Pagine: e' atteso,
    FB_PAGE_TOKEN resta come creato a mano al passo 6 e il rinnovo non
    fallisce per questo.
  THREADS_ACCESS_TOKEN (Threads, long-lived, ~60 giorni):
    GET graph.threads.net/refresh_access_token
      ?grant_type=th_refresh_token&access_token=<token attuale>
    Il token deve avere almeno 24 ore: il giro settimanale lo garantisce.
    Se il token e' gia' scaduto il rinnovo e' impossibile: serve una nuova
    autorizzazione di Salvatore (vedi tools/SOCIAL_SETUP.md).

Come aggiorna i Secret: con la GitHub CLI (gh), gia' presente sui runner,
autenticata dal PAT GH_SECRETS_PAT (Secret del repo). Il GITHUB_TOKEN del
workflow NON puo' gestire i Secret: serve per forza il PAT.
Ogni token nuovo viene verificato con una chiamata API prima di
sovrascrivere il Secret: se la verifica fallisce, il Secret resta quello
vecchio e il job fallisce in modo visibile.

Variabili d'ambiente:
  META_APP_ID, META_APP_SECRET   app Meta "Offerte Spaziali"
  IG_USER_TOKEN                  token utente Facebook attuale
  THREADS_ACCESS_TOKEN           token Threads attuale
  GH_SECRETS_PAT                 PAT GitHub (fine-grained, solo questo repo,
                                 Secrets lettura+scrittura, senza scadenza)
  GITHUB_REPOSITORY              owner/repo (nei workflow arriva da sola)
  IG_USERNAME                    predef. offertespaziali.it
  IG_USER_ID                     id Instagram (predef. 17841409260785197)
  IG_PAGE_ID                     id Pagina Facebook (predef. 61597598932469)
  DRY_RUN=1                      verifica e stampa, non aggiorna Secret

Se /me/accounts restituisce 0 Pagine e' atteso: il token e' business-scoped
(Facebook Login for Business) e non vede le Pagine. Lo script NON cerca piu'
la Pagina per rinnovare: verifica il token con GET /{IG_USER_ID}?fields=username
e prova a derivare IG_PAGE_TOKEN solo come extra facoltativo (log diagnostico
stampa quante Pagine trova /me/accounts e i loro nomi, mai i token); se non
ci riesce, stampa che IG_PAGE_TOKEN resta vuoto ma non blocca nulla.
Se GH_SECRETS_PAT manca, lo scambio e la verifica avvengono comunque: lo
script lo segnala all'inizio e alla fine con un errore DISTINTO
("verificato ma non salvato"), senza confonderlo con un fallimento di
verifica; i token esistenti non vengono toccati.
"""
import json, os, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

FB = 'https://graph.facebook.com/v26.0'
TH = 'https://graph.threads.net'
REPO = os.environ.get('GITHUB_REPOSITORY', 'salvogeraci030899-wq/offertespaziali.it')
APP_ID = os.environ.get('META_APP_ID', '').strip()
APP_SECRET = os.environ.get('META_APP_SECRET', '').strip()
IG_TOKEN = os.environ.get('IG_USER_TOKEN', '').strip()
TH_TOKEN = os.environ.get('THREADS_ACCESS_TOKEN', '').strip()
PAT = os.environ.get('GH_SECRETS_PAT', '').strip()
IG_USERNAME = os.environ.get('IG_USERNAME', 'offertespaziali.it').strip()
IG_USER_ID = os.environ.get('IG_USER_ID', '17841409260785197').strip()
IG_PAGE_ID = os.environ.get('IG_PAGE_ID', '61597598932469').strip()
IG_PAGE_NAME = 'Offerte Spaziali'
DRY = os.environ.get('DRY_RUN') == '1'


class Fail(Exception):
    pass


def api(method, url, params=None):
    data = None
    headers = {'User-Agent': 'offertespaziali-refresh/1.0'}
    if method == 'POST':
        data = urllib.parse.urlencode(params or {}).encode()
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
    elif params:
        url += ('&' if '?' in url else '?') + urllib.parse.urlencode(params)
    try:
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b'{}')
    except urllib.error.HTTPError as e:
        try:
            info = json.loads(e.read() or b'{}')
        except Exception:
            info = {}
        err = (info.get('error') or {})
        raise Fail('%s %s' % (e.code, err.get('message', info)))


def set_secret(name, value):
    """Aggiorna un Secret del repo con gh. In DRY_RUN stampa solo."""
    if DRY:
        print('[dry-run] Secret %s: aggiornerei con un nuovo valore (%d caratteri)' % (name, len(value)))
        return
    if not PAT:
        raise Fail('manca GH_SECRETS_PAT: non posso aggiornare i Secret (il GITHUB_TOKEN non puo\')')
    env = dict(os.environ, GH_TOKEN=PAT)
    # Il valore passa su stdin: 'gh secret set' lo legge da stdin quando
    # non si passa --body. Il flag --body-file non esiste sulle versioni
    # di gh dei runner GitHub Actions (run #6: "unknown flag: --body-file"),
    # e stdin evita anche di lasciare il token in un file temporaneo.
    r = subprocess.run(['gh', 'secret', 'set', name, '--repo', REPO],
                       input=value, capture_output=True, text=True, env=env)
    if r.returncode != 0:
        raise Fail('gh secret set %s: %s' % (name, r.stderr.strip()))
    print('Secret %s aggiornato.' % name)


def verify_ig_token(token):
    """Verifica che il token (business-scoped) appartenga all'IG atteso.

    GET /{IG_USER_ID}?fields=username con il token stesso; se fallisce,
    prova GET /me?fields=id,username. Ritorna True solo se lo username
    (o l'id) corrisponde. Stampa solo nomi/ID, MAI token."""
    try:
        me = api('GET', '%s/%s' % (FB, IG_USER_ID),
                 {'fields': 'username', 'access_token': token})
        ok = me.get('username') == IG_USERNAME
        print('Instagram: verifica IG id %s -> username %s (%s)'
              % (IG_USER_ID, me.get('username'), 'ok' if ok else 'NON CORRISPONDE'))
        return ok
    except Fail as e:
        print('Instagram: verifica GET /%s fallita: %s (provo /me)' % (IG_USER_ID, e))
    try:
        me = api('GET', '%s/me' % FB,
                 {'fields': 'id,username', 'access_token': token})
        ok = me.get('username') == IG_USERNAME or str(me.get('id')) == IG_USER_ID
        print('Instagram: verifica /me -> id %s, username %s (%s)'
              % (me.get('id'), me.get('username'), 'ok' if ok else 'NON CORRISPONDE'))
        return ok
    except Fail as e:
        print('Instagram: verifica /me fallita: %s' % e)
        return False


def try_derive_page_token(token):
    """Extra facoltativo: prova a derivare IG_PAGE_TOKEN da /me/accounts.

    Con un token business-scoped /me/accounts restituisce 0 Pagine: e'
    atteso e NON e' un errore. Ritorna il Page token se trovato, altrimenti
    None. Non solleva mai: il chiamante non deve fallire per questo."""
    try:
        acc = api('GET', '%s/me/accounts' % FB, {
            'fields': 'name,instagram_business_account{id,username},access_token',
            'limit': '100', 'access_token': token})
    except Fail as e:
        print('Instagram: /me/accounts non leggibile (%s): atteso con token '
              'business-scoped, IG_PAGE_TOKEN resta vuoto.' % e)
        return None
    pages = acc.get('data', [])
    print('Instagram: /me/accounts trova %d Pagine (0 atteso con token '
          'business-scoped).' % len(pages))
    for p in pages:
        ig = p.get('instagram_business_account') or {}
        print('Instagram: Pagina "%s" (id %s), IG collegato: %s'
              % (p.get('name'), p.get('id'), ig.get('username') or 'nessuno'))
        if ig.get('username') == IG_USERNAME and p.get('access_token'):
            return p.get('access_token')
    for p in pages:
        if (p.get('name') or '').strip().lower() == IG_PAGE_NAME.lower() and p.get('access_token'):
            return p.get('access_token')
    if IG_PAGE_ID:
        for p in pages:
            if str(p.get('id')) == IG_PAGE_ID and p.get('access_token'):
                return p.get('access_token')
    print('Instagram: IG_PAGE_TOKEN non derivabile: resta vuoto, ma NON '
          'blocca la pubblicazione (usa IG_USER_TOKEN + IG_USER_ID).')
    return None


def refresh_instagram():
    """Rinnova IG_USER_TOKEN (e, se possibile, IG_PAGE_TOKEN).

    Flusso: fb_exchange_token -> debug_token (permessi) -> verifica
    username IG con il token stesso. IG_PAGE_TOKEN e' solo un extra
    facoltativo: se non derivabile, il rinnovo va avanti lo stesso.
    Se GH_SECRETS_PAT manca, scambio e verifica avvengono comunque, ma il
    nuovo token NON puo' essere salvato: lo script fallisce con un errore
    distinto ("verificato ma non salvato"), non confondibile con una
    verifica fallita. Ritorna i giorni di validita'."""
    if not IG_TOKEN:
        print('Instagram: IG_USER_TOKEN non configurato, salto.')
        return None
    if not APP_ID or not APP_SECRET:
        raise Fail('Instagram: mancano META_APP_ID o META_APP_SECRET')
    r = api('GET', '%s/oauth/access_token' % FB, {
        'grant_type': 'fb_exchange_token', 'client_id': APP_ID,
        'client_secret': APP_SECRET, 'fb_exchange_token': IG_TOKEN})
    new_token = r.get('access_token')
    if not new_token:
        raise Fail('Instagram: fb_exchange_token senza access_token: %s' % r)
    giorni = int(r.get('expires_in', 0)) // 86400
    # Verifica: debug_token (permessi) + username IG con il token stesso.
    dbg = api('GET', '%s/debug_token' % FB, {
        'input_token': new_token, 'access_token': '%s|%s' % (APP_ID, APP_SECRET)})
    d = dbg.get('data') or {}
    if not d.get('is_valid'):
        raise Fail('Instagram: token rinnovato non valido secondo debug_token: %s' % dbg)
    scopes = set(d.get('scopes') or [])
    mancanti = {'instagram_basic', 'instagram_content_publish', 'pages_show_list'} - scopes
    if mancanti:
        raise Fail('Instagram: al token mancano i permessi %s: rigeneralo con quei permessi' % sorted(mancanti))
    if not verify_ig_token(new_token):
        raise Fail('Instagram: token rinnovato non verificato come %s '
                   '(GET /%s o /me non corrispondono)' % (IG_USERNAME, IG_USER_ID))
    page_token = try_derive_page_token(new_token)
    if not DRY and not PAT:
        raise Fail('Instagram: token rinnovato e VERIFICATO (valido circa %d giorni, '
                   'username %s) MA NON SALVATO: manca GH_SECRETS_PAT, quindi il '
                   'Secret IG_USER_TOKEN resta quello vecchio. Crea il Secret '
                   'GH_SECRETS_PAT (passo 5) e rilancia: la verifica non e\' '
                   'fallita, manca solo il salvataggio.' % (giorni, IG_USERNAME))
    set_secret('IG_USER_TOKEN', new_token)
    if page_token:
        set_secret('IG_PAGE_TOKEN', page_token)
        # Stesso Page token: vale anche per pubblicare sulla Pagina
        # Facebook (Secret FB_PAGE_TOKEN, passo 6). Se /me/accounts non
        # restituisce Pagine (token business-scoped), FB_PAGE_TOKEN resta
        # quello creato a mano e non viene toccato.
        set_secret('FB_PAGE_TOKEN', page_token)
        print('Instagram: token rinnovato, valido circa %d giorni; IG id %s; '
              'IG_PAGE_TOKEN derivato e salvato; FB_PAGE_TOKEN derivato e '
              'salvato (stesso Page token).' % (giorni, IG_USER_ID))
    else:
        print('Instagram: token rinnovato, valido circa %d giorni; IG id %s; '
              'IG_PAGE_TOKEN resta vuoto (non serve: la pubblicazione usa '
              'IG_USER_TOKEN + IG_USER_ID). FB_PAGE_TOKEN non derivabile da '
              'questo token (business-scoped): resta quello creato a mano '
              'al passo 6, vedi tools/SOCIAL_SETUP.md.' % (giorni, IG_USER_ID))
    return giorni


def refresh_threads():
    """Rinnova THREADS_ACCESS_TOKEN. Ritorna i giorni di validita'."""
    if not TH_TOKEN:
        print('Threads: THREADS_ACCESS_TOKEN non configurato, salto.')
        return None
    r = api('GET', '%s/refresh_access_token' % TH, {
        'grant_type': 'th_refresh_token', 'access_token': TH_TOKEN})
    new_token = r.get('access_token')
    if not new_token:
        raise Fail('Threads: refresh senza access_token: %s' % r)
    giorni = int(r.get('expires_in', 0)) // 86400
    me = api('GET', '%s/v1.0/me' % TH, {'fields': 'id,username', 'access_token': new_token})
    if not me.get('id'):
        raise Fail('Threads: token rinnovato non valido (GET /me senza id): %s' % me)
    set_secret('THREADS_ACCESS_TOKEN', new_token)
    print('Threads: token rinnovato, valido circa %d giorni; utente %s.' % (giorni, me.get('username')))
    return giorni


def main():
    if not IG_TOKEN and not TH_TOKEN:
        print('Nessun token social configurato: niente da fare.')
        return 0
    if not DRY and not PAT:
        print('ATTENZIONE: GH_SECRETS_PAT non configurato: i Secret non potranno '
              'essere aggiornati (il rinnovo dei token in memoria avverra\' comunque, '
              'ma non verra\' salvato). Crea il Secret GH_SECRETS_PAT, vedi '
              'tools/SOCIAL_SETUP.md passo 5.')
    try:
        refresh_instagram()
        refresh_threads()
    except Fail as e:
        print('RINNOVO FALLITO: %s' % e)
        if 'NON SALVATO' not in str(e):
            print('Se il token era gia\' scaduto, il rinnovo automatico non puo\' recuperarlo:')
            print('serve una nuova autorizzazione di Salvatore, vedi tools/SOCIAL_SETUP.md.')
        return 1
    print('Rinnovo completato.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
