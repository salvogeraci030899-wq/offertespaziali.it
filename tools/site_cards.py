#!/usr/bin/env python3
"""Lettura delle schede di index.html, condivisa dagli script social/Telegram.

Stessa logica di tools/telegram_post.py (regex sulle tre griglie), senza
dipendenze esterne. Ogni scheda ha: titolo, prezzo, prima, sconto, risparmio,
badge, link, img, id (stabile: sha1 di titolo+prezzo), pct (sconto %), cats.
"""
import hashlib, html, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, 'index.html')
SITE = 'https://offertespaziali.it/'
IMG_SITE = 'https://salvogeraci030899-wq.github.io/offertespaziali.it/'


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
            'cats': text(first(r'data-cats="([^"]*)"')),
        }
        card['id'] = hashlib.sha1((card['titolo'] + '|' + card['prezzo']).encode()).hexdigest()[:16]
        card['pct'] = int((re.search(r'(\d+)', card['sconto']) or re.search(r'(\d+)', '0')).group(1))
        card['errore'] = 'errori' in card['cats'].split()
        out.append(card)
    return out


def load_cards():
    doc = open(INDEX, encoding='utf-8').read()
    return {
        'errori_oggi': grid_cards(doc, 'grid-errori-oggi'),
        'offerte': grid_cards(doc, 'grid-main'),
        'errori_ieri': grid_cards(doc, 'grid-errori-ieri'),
    }


def public_image_url(img, site=IMG_SITE):
    """URL pubblico dell'immagine, come lo vede Meta. None se inutilizzabile.

    Meta scarica l'immagine dai propri server: serve un URL https pubblico.
    Le immagini locali in img/ sono pubbliche su GitHub Pages; base64 no.
    """
    if not img:
        return None
    img = img.strip()
    if img.startswith('http://') or img.startswith('https://'):
        return img
    if img.startswith('data:'):
        return None
    if img.startswith('img/'):
        return site.rstrip('/') + '/' + img
    return None
