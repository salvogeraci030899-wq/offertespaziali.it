#!/usr/bin/env python3
"""Pubblica sul canale Telegram le schede nuove di index.html (errori di prezzo di oggi e offerte migliori).

Usa solo la libreria standard. Variabili d'ambiente:
  TELEGRAM_BOT_TOKEN   token del bot (secret del repo)
  TELEGRAM_CHANNEL     canale, es. @offertespaziali (variabile del repo)
  SITE_URL             indirizzo del sito, per il pulsante "Tutte le offerte"
  MAX_OFFERTE          quante offerte (non errori) pubblicare per giro, predefinito 4
  DRY_RUN=1            stampa i messaggi senza inviarli
Lo stato delle schede gia' pubblicate sta in tools/telegram_state.json.
"""
import base64, hashlib, html, json, os, re, subprocess, sys, time, urllib.request, uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, 'index.html')
STATE = os.path.join(ROOT, 'tools', 'telegram_state.json')
TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '').strip()
CHANNEL = os.environ.get('TELEGRAM_CHANNEL', '').strip()
SITE = os.environ.get('SITE_URL', 'https://offertespaziali.it/').strip()
MAX_OFFERTE = int(os.environ.get('MAX_OFFERTE', '4'))
DRY = os.environ.get('DRY_RUN') == '1'


def text(s):
    s = re.sub(r'<[^>]+>', '', s or '')
    return html.unescape(s).replace('\xa0', ' ').strip()


def grid_cards(doc, grid_id):
    m = re.search(r'<div class="grid" id="%s">(.*?)\n\s*</div>\s*\n\s*(?:<button class="more-btn"|<div class="empty")' % re.escape(grid_id), doc, re.S)
    if not m:
        return []
    out = []
    for art in re.findall(r'<article class="card"(.*?)</article>', m.group(1), re.S):
        def first(pat):
            r = re.search(pat, art, re.S)
            return r.group(1) if r else ''
        img = html.unescape(first(r'<img src="([^"]+)"'))
        card = {
            'titolo': text(first(r'<h3>(.*?)</h3>')),
            'prezzo': text(first(r'class="price-new">(.*?)</span>')),
            'prima': text(first(r'class="price-old">(.*?)</span>')),
            'sconto': text(first(r'class="discount-bubble">(.*?)</span>')),
            'risparmio': text(first(r'class="save">(.*?)</span>')),
            'badge': [text(b) for b in re.findall(r'<span class="badge [^"]*">(.*?)</span>', art)],
            'link': html.unescape(first(r'<a class="btn-amazon" href="([^"]+)"')),
            'img': img,
        }
        card['id'] = hashlib.sha1((card['titolo'] + '|' + card['prezzo']).encode()).hexdigest()[:16]
        card['pct'] = int((re.search(r'(\d+)', card['sconto']) or re.search(r'(\d+)', '0')).group(1))
        out.append(card)
    return out


def site_meta(doc, name):
    m = re.search(r'<meta name="%s" content="([^"]*)"' % name, doc)
    return m.group(1).strip() if m else ''


TAG = ''
SHOW_PRICES = True


def with_tag(url):
    if not TAG or 'amazon.' not in url:
        return url
    from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
    u = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if k != 'tag'] + [('tag', TAG)]
    return urlunsplit((u.scheme, u.netloc, u.path, urlencode(q), u.fragment))


def caption(c, errore):
    head = '🚨 <b>ERRORE DI PREZZO</b>' if errore else '🛸 <b>OFFERTA DEL GIORNO</b>'
    lines = [head, '', '<b>%s</b>' % html.escape(c['titolo']), '']
    if SHOW_PRICES:
        price = '💶 <b>%s</b>' % html.escape(c['prezzo'])
        if c['prima']:
            price += '  <s>%s</s>' % html.escape(c['prima'])
        if c['sconto']:
            price += '  (%s)' % html.escape(c['sconto'])
        lines.append(price)
        if c['risparmio']:
            lines.append('✅ %s' % html.escape(c['risparmio']))
    else:
        lines.append('👉 Guarda il prezzo aggiornato su Amazon')
    if errore:
        lines += ['', '⏱ Gli errori di prezzo durano poco: verifica il prezzo su Amazon prima di comprare.']
    lines += ['', '🌐 <a href="%s">offertespaziali.it</a>' % html.escape(SITE)]
    if TAG:
        lines.append('<i>In qualità di Affiliato Amazon ricevo un guadagno dagli acquisti idonei.</i>')
    return '\n'.join(lines)[:1024]


def api(method, fields, files=None):
    url = 'https://api.telegram.org/bot%s/%s' % (TOKEN, method)
    if files:
        b = uuid.uuid4().hex
        body = b''
        for k, v in fields.items():
            body += ('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (b, k, v)).encode()
        for k, (name, data, ctype) in files.items():
            body += ('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\nContent-Type: %s\r\n\r\n' % (b, k, name, ctype)).encode() + data + b'\r\n'
        body += ('--%s--\r\n' % b).encode()
        req = urllib.request.Request(url, data=body, headers={'Content-Type': 'multipart/form-data; boundary=' + b})
    else:
        req = urllib.request.Request(url, data=json.dumps(fields).encode(), headers={'Content-Type': 'application/json'})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            info = json.loads(e.read() or b'{}')
            wait = (info.get('parameters') or {}).get('retry_after')
            if wait:
                time.sleep(int(wait) + 1)
                continue
            raise SystemExit('Telegram: %s %s' % (e.code, info.get('description')))
    raise SystemExit('Telegram: troppi tentativi')


def send(c, errore):
    markup = json.dumps({'inline_keyboard': [[{'text': 'Vedi su Amazon →', 'url': with_tag(c['link'])}],
                                              [{'text': '🛸 Tutte le offerte', 'url': SITE}]]})
    fields = {'chat_id': CHANNEL, 'caption': caption(c, errore), 'parse_mode': 'HTML', 'reply_markup': markup}
    if DRY:
        print('---\n' + fields['caption'] + '\n[' + c['link'] + ']')
        return
    img = c['img']
    if img.startswith('data:image'):
        api('sendPhoto', fields, {'photo': ('foto.jpg', base64.b64decode(img.split(',', 1)[1]), 'image/jpeg')})
    elif img.startswith('http'):
        fields['photo'] = img
        try:
            api('sendPhoto', fields)
        except SystemExit:
            # Telegram a volte non riesce a scaricare la foto dall'URL
            # (400 failed to get HTTP URL content, es. LG OLED 17/12/2026):
            # scaricala qui e caricala come file; se anche questo fallisce,
            # manda il solo testo. Il primo invio e' fallito, niente duplicati.
            del fields['photo']
            try:
                req = urllib.request.Request(
                    img, headers={'User-Agent': 'offertespaziali-telegram/1.0'})
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = r.read()
                api('sendPhoto', fields, {'photo': ('foto.jpg', data, 'image/jpeg')})
            except Exception:
                fields['text'] = fields.pop('caption')
                api('sendMessage', fields)
    elif img and os.path.exists(os.path.join(ROOT, img.split('?')[0])):
        data = open(os.path.join(ROOT, img.split('?')[0]), 'rb').read()
        api('sendPhoto', fields, {'photo': ('foto.jpg', data, 'image/jpeg')})
    else:
        fields['text'] = fields.pop('caption')
        api('sendMessage', fields)
    time.sleep(3)


def salva_stato_su_github():
    """Committa tools/telegram_state.json da dentro lo script (solo in
    GitHub Actions). Se un invio fallisce lo script esce con errore e
    lo step di salvataggio del workflow viene saltato: senza questo le
    schede gia' inviate non vengono registrate e la corsa successiva
    le ripubblica (duplicati). Lo step del workflow resta come rete di
    sicurezza (no-op se lo stato e' gia' committato)."""
    if os.environ.get('GITHUB_ACTIONS') != 'true' or DRY:
        return
    def git(*args):
        return subprocess.run(['git'] + list(args), cwd=ROOT,
                              capture_output=True, text=True)
    if not git('status', '--porcelain', 'tools/telegram_state.json').stdout.strip():
        return
    git('config', 'user.name', 'offertespaziali-bot')
    git('config', 'user.email', 'actions@users.noreply.github.com')
    git('add', 'tools/telegram_state.json')
    if git('commit', '-m', 'Telegram: schede pubblicate').returncode != 0:
        print('ATTENZIONE: commit dello stato Telegram fallito')
        return
    for _ in range(3):
        if git('push', 'origin', 'HEAD:main').returncode == 0:
            print('Stato Telegram salvato su GitHub.')
            return
        git('pull', '--rebase', '--autostash', 'origin', 'main')
        time.sleep(5)
    print('ATTENZIONE: push dello stato Telegram fallito dopo 3 tentativi')


def main():
    if not DRY and (not TOKEN or not CHANNEL):
        print('Manca TELEGRAM_BOT_TOKEN o TELEGRAM_CHANNEL: niente da fare.')
        return
    global TAG, SHOW_PRICES
    doc = open(INDEX, encoding='utf-8').read()
    TAG = site_meta(doc, 'amazon-tag')
    mode = site_meta(doc, 'price-mode') or 'auto'
    SHOW_PRICES = mode == 'show' or (mode == 'auto' and not TAG)
    try:
        state = json.load(open(STATE))
    except Exception:
        state = {'pubblicate': []}
    done = set(state.get('pubblicate', []))
    tutte_err = grid_cards(doc, 'grid-errori-oggi')
    tutte_off = grid_cards(doc, 'grid-main')
    errori = [c for c in tutte_err if c['id'] not in done]
    offerte = sorted([c for c in tutte_off if c['id'] not in done], key=lambda c: -c['pct'])[:MAX_OFFERTE]
    # tutte le schede presenti ora contano come gia' viste: alla prossima modifica del sito
    # (anche solo grafica) non vengono ripescate quelle vecchie, si pubblicano solo le nuove
    vista = {c['id'] for c in tutte_err + tutte_off}
    if not errori and not offerte:
        print('Nessuna scheda nuova.')
        if not DRY and not vista <= done:
            state['pubblicate'] = sorted(done | vista)[-3000:]
            json.dump(state, open(STATE, 'w'), indent=1)
            salva_stato_su_github()
        return
    def salva(completa=False):
        if not DRY:
            state['pubblicate'] = sorted(done | (vista if completa else set()))[-3000:]
            json.dump(state, open(STATE, 'w'), indent=1)
    # Una scheda che fallisce (es. foto rifiutata da Telegram) non deve
    # bloccare la coda a ogni giro: si registra l'errore, si continua con
    # le altre e la scheda resta in coda per il giro successivo.
    fallite = []
    for c, errore in [(c, True) for c in errori] + [(c, False) for c in offerte]:
        try:
            send(c, errore); done.add(c['id']); salva()
        except BaseException as e:
            fallite.append(c['id'])
            print('::error::Telegram scheda "%s" fallita: %s' % (c['titolo'][:60], e))
            salva(); salva_stato_su_github()
    if not DRY:
        state['pubblicate'] = sorted((done | vista) - set(fallite))[-3000:]
        json.dump(state, open(STATE, 'w'), indent=1)
    salva_stato_su_github()
    print('Pubblicate: %d errori, %d offerte, %d fallite'
          % (len(errori), len(offerte), len(fallite)))
    if fallite:
        raise SystemExit('Telegram: %d schede fallite (vedi annotazioni)' % len(fallite))


if __name__ == '__main__':
    main()
