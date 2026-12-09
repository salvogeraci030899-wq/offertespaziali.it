#!/usr/bin/env python3
"""Imposta profilo del bot, descrizioni e foto di canale e gruppo, e fissa le regole nel gruppo.

Il bot deve essere amministratore del canale e del gruppo con il permesso "Modifica info"
(e "Fissa messaggi" nel gruppo). Ogni passo che fallisce viene scritto nel log e si va avanti.
"""
import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import telegram_post as tp

SITE = tp.SITE.rstrip('/') + '/'
CANALE = tp.CHANNEL or '@offertespaziali_it'
GRUPPO = os.environ.get('TELEGRAM_GROUP', '@offertespaziali_it_chat')
ICONA = os.path.join(tp.ROOT, 'icon-512.png')

BOT_NOME = 'offertespaziali.it'
BOT_BREVE = "Il bot di offertespaziali.it: pubblica errori di prezzo e offerte Amazon sul canale @offertespaziali_it."
BOT_DESCRIZIONE = ("🛸 Sono il bot di offertespaziali.it.\n"
                   "Ogni giorno pubblico sul canale @offertespaziali_it errori di prezzo, offerte lampo e minimi storici di Amazon.it.\n"
                   "Tocca «Offerte» qui sotto per aprire il catalogo completo con filtri e ricerca.")
DESC_CANALE = ("🛸 Errori di prezzo, offerte lampo e minimi storici su Amazon.it, controllati ogni giorno.\n"
               "🔔 Attiva le notifiche per non perdere gli errori.\n"
               "🌐 offertespaziali.it · 💬 @offertespaziali_it_chat")
DESC_GRUPPO = ("💬 La community di offertespaziali.it: segnala affari, fai domande, commenta le offerte del canale @offertespaziali_it.\n"
               "🌐 " + SITE)
REGOLE = """📌 <b>Regole del gruppo offertespaziali.it</b>

1. Solo offerte e prodotti: segnala affari con link e prezzo.
2. Niente spam, pubblicità di altri canali o link affiliati personali.
3. Rispetto per tutti: niente insulti o polemiche.
4. Gli errori di prezzo possono essere annullati da Amazon: verifica sempre prima di comprare.
5. Niente richieste di referral, codici sconto personali o vendite private.

Chi non rispetta le regole viene rimosso. Buoni affari! 🛸"""


def passo(nome, metodo, campi, files=None):
    try:
        r = tp.api(metodo, campi, files)
        print('OK  ', nome)
        return r
    except SystemExit as e:
        print('NO  ', nome, '→', e)
        return None


def main():
    if not tp.TOKEN:
        raise SystemExit('Manca TELEGRAM_BOT_TOKEN.')
    foto = lambda: {'photo': ('offertespaziali.png', open(ICONA, 'rb').read(), 'image/png')}
    passo('nome del bot', 'setMyName', {'name': BOT_NOME})
    passo('descrizione breve del bot', 'setMyShortDescription', {'short_description': BOT_BREVE})
    passo('descrizione del bot', 'setMyDescription', {'description': BOT_DESCRIZIONE})
    passo('tasto Menu del bot → sito', 'setChatMenuButton',
          {'menu_button': {'type': 'web_app', 'text': 'Offerte', 'web_app': {'url': SITE}}})
    passo('descrizione del canale', 'setChatDescription', {'chat_id': CANALE, 'description': DESC_CANALE})
    passo('foto del canale', 'setChatPhoto', {'chat_id': CANALE}, foto())
    passo('descrizione del gruppo', 'setChatDescription', {'chat_id': GRUPPO, 'description': DESC_GRUPPO})
    passo('foto del gruppo', 'setChatPhoto', {'chat_id': GRUPPO}, foto())
    r = passo('regole nel gruppo', 'sendMessage', {'chat_id': GRUPPO, 'text': REGOLE, 'parse_mode': 'HTML'})
    if r:
        passo('regole fissate in alto', 'pinChatMessage',
              {'chat_id': GRUPPO, 'message_id': r['result']['message_id'], 'disable_notification': True})


if __name__ == '__main__':
    main()
