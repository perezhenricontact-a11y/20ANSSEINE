#!/usr/bin/env python3
"""Relevé automatique des photos publiées (20 ans sur la Seine, De Casablanca au cochonnet et séminaire L'Évasion).

Lit les deux applications Web publiques (les mêmes que les sites), télécharge une vignette de chaque photo
dont la publication est autorisée et range le tout dans le dossier donné (branche « releve » du dépôt).
Aucune donnée privée : ni e-mail, ni téléphone, ni réponse détaillée. Prénom et initiale seulement.
"""
import json, os, re, sys, unicodedata, urllib.request

S20 = 'https://script.google.com/macros/s/AKfycbxjaGQ052N2GCbuNTWya7bgRKs0fUXOK5NubatUm2C6dcphM-uMsP1EWfXLh_LKhL7K/exec'
C60 = 'https://script.google.com/macros/s/AKfycbwQDL-PFspsg7rDw2DOaBLAxYGfSlllPCx__I4PM2E1zd9b4-PnovGeCX2jKmpCDwNmFw/exec?action=public'
# Séminaire FORMAPELEC « L'Évasion » (dépôt EVASION2026) : portraits envoyés et inscrits au concours de fléchettes
EV = 'https://script.google.com/macros/s/AKfycbxJYdbe-s6pZ6D90csvvSL902pIOd4Ud0C6HDzCzEUguEtFnY6PONCCc_UMoA7K4eVS/exec?action=liste'
UA = {'User-Agent': 'Mozilla/5.0 (releve-photos)'}


def lire(url, binaire=False):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
        d = r.read()
        return (d, r.headers.get('Content-Type', '')) if binaire else d.decode('utf-8')


def slug(t):
    t = unicodedata.normalize('NFD', str(t or ''))
    t = ''.join(c for c in t if unicodedata.category(c) != 'Mn').lower()
    return re.sub(r'[^a-z0-9]+', '-', t).strip('-')


def id_drive(url):
    m = re.search(r'(?:/d/|id=)([-\w]{20,})', str(url or ''))
    return m.group(1) if m else ''


def vignette(ident, chemin):
    """Télécharge une vignette JPEG (320 px) de la photo Drive ; renvoie True si le fichier est écrit."""
    for u in ('https://lh3.googleusercontent.com/d/%s=w320-rj' % ident,
              'https://lh3.googleusercontent.com/d/%s=w320' % ident,
              'https://drive.google.com/thumbnail?id=%s&sz=w320' % ident):
        try:
            d, ct = lire(u, True)
            if ct.startswith('image/') and len(d) > 500:
                os.makedirs(os.path.dirname(chemin), exist_ok=True)
                ancien = open(chemin, 'rb').read() if os.path.exists(chemin) else b''
                if d != ancien:
                    open(chemin, 'wb').write(d)
                return True
        except Exception as e:  # noqa
            print('  échec', u.split('=')[0][:60], e)
    return False


def image(url, chemin, largeur=640):
    """Copie locale d'une photo : lien Drive (vignette), adresse web ou image intégrée (data:). True si le fichier est écrit."""
    import base64
    url = str(url or '')
    d = None
    try:
        if url.startswith('data:image'):
            d = base64.b64decode(url.split(',', 1)[1])
        elif id_drive(url):
            ident = id_drive(url)
            for u in ('https://lh3.googleusercontent.com/d/%s=w%d-rj' % (ident, largeur),
                      'https://drive.google.com/thumbnail?id=%s&sz=w%d' % (ident, largeur)):
                try:
                    o, ct = lire(u, True)
                    if ct.startswith('image/') and len(o) > 500:
                        d = o
                        break
                except Exception as e:  # noqa
                    print('  échec', u[:60], e)
        elif url.startswith('http'):
            o, ct = lire(url, True)
            if ct.startswith('image/') and len(o) > 500:
                d = o
    except Exception as e:  # noqa
        print('  image illisible', url[:60], e)
    if not d:
        return False
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    if not os.path.exists(chemin) or open(chemin, 'rb').read() != d:
        open(chemin, 'wb').write(d)
    return True


def evasion(dossier):
    """Relevé du séminaire L'Évasion, au format du fichier releve.json de la copie privée (Claude) du site :
    evasion/releve.json (chemins img/direct/…) et evasion/direct/<clé>.jpg. Prénom et initiale seulement."""
    d = json.loads(lire(EV + '&t=1'))
    if not d.get('ok') or not isinstance(d.get('photos'), dict):
        raise ValueError('réponse inattendue')
    rep = os.path.join(dossier, 'evasion', 'direct')
    photos, gardes = {}, set()
    for qui, url in d['photos'].items():
        nom = slug(qui.replace('|', ' ')) + '.jpg'
        if image(url, os.path.join(rep, nom), 1600):   # taille d'envoi (1200 px au plus) : sert aussi de sauvegarde
            photos[qui] = 'img/direct/' + nom
            gardes.add(nom)
    for nom in (os.listdir(rep) if os.path.isdir(rep) else []):
        if nom not in gardes:
            os.remove(os.path.join(rep, nom))
    recents = [dict(r, url=photos[r['qui']]) for r in d.get('recents', []) if r.get('qui') in photos]
    f = os.path.join(dossier, 'evasion', 'releve.json')
    ancien = json.load(open(f, encoding='utf-8')) if os.path.exists(f) else {}
    # dates d'envoi : le service ne donne que les quatre dernières, on garde donc celles déjà relevées
    # tant que la photo n'a pas changé (même identifiant Drive)
    ids = {q: id_drive(d['photos'][q]) for q in photos}
    vus = {r['qui']: r['date'] for r in d.get('recents', []) if r.get('qui') in photos and r.get('date')}
    dates = {q: v for q, v in ancien.get('dates', {}).items() if q in ids and ancien.get('ids', {}).get(q) == ids[q]}
    dates.update(vus)
    # souvenirs partagés : photos en pleine taille d'envoi, image fixe pour les vidéos
    rs, souvenirs = os.path.join(dossier, 'evasion', 'souvenirs'), ancien.get('souvenirs', [])
    try:
        e = json.loads(lire(EV.replace('action=liste', 'action=souvenirs') + '&t=1'))
        if e.get('ok') and isinstance(e.get('souvenirs'), list):
            souvenirs, gs = [], set()
            for x in e['souvenirs']:
                nom = re.sub(r'[^-\w]', '', str(x.get('id', ''))) + '.jpg'
                if nom != '.jpg' and image('https://lh3.googleusercontent.com/d/%s' % x['id'], os.path.join(rs, nom), 1600):
                    souvenirs.append(dict(x, url='img/souvenirs/' + nom))
                    gs.add(nom)
            for nom in (os.listdir(rs) if os.path.isdir(rs) else []):
                if nom not in gs:
                    os.remove(os.path.join(rs, nom))
    except Exception as x:  # noqa — on garde les souvenirs du relevé précédent
        print("L'Évasion : souvenirs non relevés :", x)
    sortie = {'ok': True, 'photos': photos, 'recents': recents, 'fleches': d.get('fleches', []), 'plus': d.get('plus', []),
              'ids': ids, 'dates': dates, 'souvenirs': souvenirs}
    # la date ne change que si le contenu change (pas d'enregistrement inutile toutes les 30 minutes)
    sortie['maj'] = ancien.get('maj') if ancien and {k: v for k, v in ancien.items() if k != 'maj'} == sortie else \
        __import__('datetime').datetime.now(__import__('datetime').timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
    json.dump(sortie, open(f, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print("L'Évasion : %d portraits, %d souvenirs, %d inscrits aux fléchettes" % (len(photos), len(souvenirs), len(sortie['fleches'])))


def main(dossier):
    try:
        evasion(dossier)
    except Exception as e:  # noqa — le relevé des deux fêtes continue quoi qu'il arrive
        print("L'Évasion : relevé impossible :", e)
    etat = {'seine20': [], 'casa60': []}
    # ---- 20 ans sur la Seine
    d = json.loads(lire(S20 + '?t=1'))
    for o in d.get('invites', []):
        ligne = {'cle': slug(o.get('cle')), 'statut': o.get('statut', 'attente')}
        for champ in ('avecVient', 'avecPrenom', 'quand', 'quandAcc', 'recu'):   # champs publics, les mêmes que sur le site
            if o.get(champ) not in (None, ''):
                ligne[champ] = o[champ]
        for champ, suffixe in (('photo', ''), ('photoDuo', '-duo'), ('photoAvec', '-avec')):
            ident = id_drive(o.get(champ))
            if ident:
                f = 'seine20/%s%s.jpg' % (ligne['cle'], suffixe)
                if vignette(ident, os.path.join(dossier, f)):
                    ligne[champ] = f
        etat['seine20'].append(ligne)
    # ---- De Casablanca au cochonnet
    d = json.loads(lire(C60 + '&t=1'))
    # relevé public complet des 60 ans, tel que le site le lit (prénoms et initiales, réponses, photos publiées), sans l'heure de lecture
    # pour ne rien enregistrer quand rien n'a changé : il sert de « relevé de secours » aux copies Claude du site (outils/synchro_copies_claude.py)
    try:
        json.dump({k: v for k, v in d.items() if k != 'maj'}, open(os.path.join(dossier, 'casa60-public.json'), 'w', encoding='utf-8'), ensure_ascii=False, sort_keys=True)
    except Exception as e:  # noqa — le relevé des photos continue quoi qu'il arrive
        print('Relevé public des 60 ans non enregistré :', e)
    vus = set()
    for p in d.get('photos', []):
        cle = slug('%s %s' % (p[0], p[1]))
        ident = id_drive(p[2])
        if not ident or cle in vus:
            continue
        vus.add(cle)
        f = 'casa60/%s.jpg' % cle
        if vignette(ident, os.path.join(dossier, f)):
            etat['casa60'].append({'cle': cle, 'photo': f})
    # réponses publiques de Casablanca (prénom et initiale, présence, nombre d'accompagnants, date) : pour les compteurs des pages de gestion
    etat['casa60_reponses'] = [{'cle': slug('%s %s' % (r[0], str(r[1]).replace('.', ''))), 'statut': r[2], 'acc': r[4], 'recu': r[9] if len(r) > 9 else ''} for r in d.get('reponses', [])]
    # ---- ménage : on retire les vignettes qui ne sont plus publiées
    gardes = {l[c] for l in etat['seine20'] for c in ('photo', 'photoDuo', 'photoAvec') if c in l} | {l['photo'] for l in etat['casa60']}
    for sous in ('seine20', 'casa60'):
        rep = os.path.join(dossier, sous)
        for nom in (os.listdir(rep) if os.path.isdir(rep) else []):
            if '%s/%s' % (sous, nom) not in gardes:
                os.remove(os.path.join(rep, nom))
    json.dump(etat, open(os.path.join(dossier, 'photos.json'), 'w'), ensure_ascii=False, indent=1, sort_keys=True)
    print('20 ans : %d photos · Casablanca : %d photos' % (sum(1 for l in etat['seine20'] if 'photo' in l or 'photoDuo' in l), len(etat['casa60'])))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '_releve')
