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
    il rinnovo non interrompe le pubblicazioni. Poi deriva di nuovo il
    Page token (IG_PAGE_TOKEN) da /me/accounts: i Page token non scadono.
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

Se /me/accounts non restituisce l'instagram_business_account (capita anche
con Pagina e Instagram collegati), lo script ripiega sulla Pagina per nome
"Offerte Spaziali" o per ID (IG_PAGE_ID) e verifica l'IG id con
GET /{ig-id}?fields=username. Il log diagnostico stampa quante Pagine
trova /me/accounts e i loro nomi, mai i token.
Se GH_SECRETS_PAT manca, i Secret non possono essere aggiornati: lo script
lo segnala all'inizio e fallisce solo quando prova a scriverli, senza
toccare i token esistenti.
"""
import json, os, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request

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
    fd, path = tempfile.mkstemp(prefix='gh-secret-')
    try:
        os.write(fd, value.encode())
        os.close(fd)
        env = dict(os.environ, GH_TOKEN=PAT)
        r = subprocess.run(['gh', 'secret', 'set', name, '--repo', REPO, '--body-file', path],
                           capture_output=True, text=True, env=env)
        if r.returncode != 0:
            raise Fail('gh secret set %s: %s' % (name, r.stderr.strip()))
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    print('Secret %s aggiornato.' % name)


def find_page_and_ig(token):
    """Trova Pagina + account Instagram con /me/accounts, con fallback.

    Il match normale e' per username dell'instagram_business_account, ma
    in produzione /me/accounts a volte non restituisce il campo
    instagram_business_account anche se Pagina e Instagram sono collegati
    (verificato in Business Suite in entrambe le direzioni). Fallback, in
    ordine: 1) Pagina per nome in /me/accounts; 2) Pagina per ID
    (IG_PAGE_ID) con GET /{page-id}. L'IG id viene verificato con
    GET /{ig-id}?fields=username. Ritorna (page_token, ig_id).
    Stampa solo nomi/ID, MAI token."""
    acc = api('GET', '%s/me/accounts' % FB, {
        'fields': 'name,instagram_business_account{id,username},access_token',
        'limit': '100', 'access_token': token})
    pages = acc.get('data', [])
    print('Instagram: /me/accounts trova %d Pagine.' % len(pages))
    for p in pages:
        ig = p.get('instagram_business_account') or {}
        print('Instagram: Pagina "%s" (id %s), IG collegato: %s'
              % (p.get('name'), p.get('id'), ig.get('username') or 'nessuno'))
    for page in pages:
        ig = page.get('instagram_business_account') or {}
        if ig.get('username') == IG_USERNAME:
            return page.get('access_token'), ig.get('id')
    # Fallback 1: Pagina per nome nella lista (il suo access_token c'e' gia').
    for page in pages:
        if (page.get('name') or '').strip().lower() == IG_PAGE_NAME.lower():
            print('Instagram: fallback per nome Pagina "%s".' % IG_PAGE_NAME)
            return page.get('access_token'), IG_USER_ID
    # Fallback 2: Pagina per ID, diretta.
    if IG_PAGE_ID:
        print('Instagram: fallback per ID Pagina %s.' % IG_PAGE_ID)
        page = api('GET', '%s/%s' % (FB, IG_PAGE_ID), {
            'fields': 'name,instagram_business_account{id,username},access_token',
            'access_token': token})
        ig = page.get('instagram_business_account') or {}
        if page.get('access_token'):
            return page.get('access_token'), ig.get('id') or IG_USER_ID
    return None, None


def verify_ig_id(page_token, ig_id):
    """Verifica che l'IG id sia davvero l'account atteso (username)."""
    if not ig_id:
        return False
    try:
        me = api('GET', '%s/%s' % (FB, ig_id),
                 {'fields': 'username', 'access_token': page_token})
    except Fail as e:
        print('Instagram: verifica IG id %s fallita: %s' % (ig_id, e))
        return False
    ok = me.get('username') == IG_USERNAME
    print('Instagram: verifica IG id %s -> username %s (%s)'
          % (ig_id, me.get('username'), 'ok' if ok else 'NON CORRISPONDE'))
    return ok


def refresh_instagram():
    """Rinnova IG_USER_TOKEN e ri-deriva IG_PAGE_TOKEN. Ritorna (giorni, page_ok)."""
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
    # Verifica: debug_token + /me/accounts (trova Pagina e account Instagram).
    dbg = api('GET', '%s/debug_token' % FB, {
        'input_token': new_token, 'access_token': '%s|%s' % (APP_ID, APP_SECRET)})
    d = dbg.get('data') or {}
    if not d.get('is_valid'):
        raise Fail('Instagram: token rinnovato non valido secondo debug_token: %s' % dbg)
    scopes = set(d.get('scopes') or [])
    mancanti = {'instagram_basic', 'instagram_content_publish', 'pages_show_list'} - scopes
    if mancanti:
        raise Fail('Instagram: al token mancano i permessi %s: rigeneralo con quei permessi' % sorted(mancanti))
    page_token, ig_id = find_page_and_ig(new_token)
    if not page_token:
        raise Fail('Instagram: nessuna Pagina con Instagram %s dopo il rinnovo '
                   '(niente match per username, nome Pagina "%s" o ID %s)'
                   % (IG_USERNAME, IG_PAGE_NAME, IG_PAGE_ID))
    if not verify_ig_id(page_token, ig_id):
        raise Fail('Instagram: IG id %s non verificato come %s: '
                   'controlla il collegamento Pagina-Instagram' % (ig_id, IG_USERNAME))
    set_secret('IG_USER_TOKEN', new_token)
    set_secret('IG_PAGE_TOKEN', page_token)
    print('Instagram: token rinnovato, valido circa %d giorni; IG id %s.' % (giorni, ig_id))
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
        print('Se il token era gia\' scaduto, il rinnovo automatico non puo\' recuperarlo:')
        print('serve una nuova autorizzazione di Salvatore, vedi tools/SOCIAL_SETUP.md.')
        return 1
    print('Rinnovo completato.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
