#!/usr/bin/env python3
"""Pubblica sul canale il messaggio di benvenuto con i tasti e lo fissa in alto.

Variabili: TELEGRAM_BOT_TOKEN, TELEGRAM_CHANNEL (es. @offertespaziali_it), SITE_URL, GROUP_URL.
Si avvia a mano da Actions → "Telegram: benvenuto e tasti".
"""
import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import telegram_post as tp  # riusa api() e le impostazioni

SITE = tp.SITE.rstrip('/') + '/'
GROUP = os.environ.get('GROUP_URL', 'https://t.me/offertespaziali_it_chat')

TESTO = """🛸 <b>Benvenuto su offertespaziali.it!</b>

Ogni giorno troviamo per te su Amazon.it:
🚨 <b>errori di prezzo</b>, da prendere al volo
🔥 <b>offerte del giorno</b> e offerte lampo
📉 <b>minimi storici</b> e coupon

Qui sul canale arrivano le offerte migliori appena escono, con foto, prezzo e sconto. Sul sito trovi il catalogo completo con filtri e ricerca.

💬 Domande, consigli o un affare da segnalare? Scrivi nel gruppo.

⚠️ I prezzi su Amazon cambiano spesso: verifica sempre il prezzo prima di comprare. Gli errori di prezzo possono essere corretti o annullati da Amazon.

🔔 Attiva le notifiche del canale per non perdere gli errori di prezzo."""

TASTI = {'inline_keyboard': [
    [{'text': '🛸 Apri il sito', 'url': SITE}],
    [{'text': '🔥 Offerte del giorno', 'url': SITE + '#offerte'}, {'text': '🚨 Errori di prezzo', 'url': SITE + '#errori'}],
    [{'text': '💬 Entra nel gruppo', 'url': GROUP}],
    [{'text': '📲 Installa l\'app sul telefono', 'url': SITE + '#opzioni'}],
]}


def main():
    if not tp.TOKEN or not tp.CHANNEL:
        raise SystemExit('Manca TELEGRAM_BOT_TOKEN o TELEGRAM_CHANNEL.')
    foto = os.path.join(tp.ROOT, 'og.jpg')
    campi = {'chat_id': tp.CHANNEL, 'caption': TESTO, 'parse_mode': 'HTML', 'reply_markup': json.dumps(TASTI)}
    if tp.DRY:
        print(TESTO); print(json.dumps(TASTI, ensure_ascii=False, indent=1)); return
    r = tp.api('sendPhoto', campi, {'photo': ('offertespaziali.jpg', open(foto, 'rb').read(), 'image/jpeg')})
    mid = r['result']['message_id']
    print('Messaggio di benvenuto pubblicato:', mid)
    try:
        tp.api('pinChatMessage', {'chat_id': tp.CHANNEL, 'message_id': mid, 'disable_notification': True})
        print('Fissato in alto.')
    except SystemExit as e:
        print('Non sono riuscito a fissarlo (serve il permesso "Fissa messaggi" o "Modifica messaggi"):', e)


if __name__ == '__main__':
    main()
