#!/usr/bin/env python3
"""Synchronisation des copies Claude des sites d'événements d'Henri avec leurs sites publics (GitHub Pages).

Chaque site existe en deux exemplaires :
  - le site public (dépôt GitHub, branche main) : celui des invités, qui reçoit en direct réponses, photos et messages ;
  - la copie Claude (artefact) : même page, plus un « habillage » propre à Claude (bandeau, bouton
    « Rafraîchir maintenant », photos recopiées en fichiers locaux, relevé de secours).
Ce script reconstruit la copie Claude à partir de la dernière version publique, en réappliquant l'habillage
qu'il retrouve lui-même dans la copie actuelle, puis y joint les dernières photos du relevé automatique
(branche « releve » du dépôt 20ANSSEINE). Il ne publie rien : il prépare des fichiers et un plan.

Usage : python3 synchro_copies_claude.py <dossier de travail>
  <travail>/actuel/<clé>/index.html  page actuelle de la copie Claude (lue par la tâche planifiée)
  <travail>/actuel/<clé>/files.json  liste des fichiers de la copie (résultat de list_files : path + sha256),
                                      avec si possible « updated_at » (date de dernière publication de la copie)
Sortie :
  <travail>/sortie/<clé>/...          uniquement les fichiers nouveaux ou modifiés
  <travail>/sortie/plan.json          par site : artefact, fichiers à publier, versions, remarques
"""
import difflib, hashlib, json, os, re, shutil, subprocess, sys

COMPTE = 'perezhenricontact-a11y'
RELEVE = '20ANSSEINE'          # dépôt qui porte la branche « releve »
SITES = [
    {'cle': 'seine20', 'nom': '20 ans sur la Seine', 'slug': '8344a5e3-3acd-4160-9f85-1cfac7262316', 'depot': '20ANSSEINE'},
    {'cle': 'casa60', 'nom': 'De Casablanca au cochonnet', 'slug': '961e5487-57a0-4c0a-b406-e96c732d0efb', 'depot': '60ANSSIXTIESPMHP'},
    {'cle': 'evasion', 'nom': "L'Évasion — séminaire FORMAPELEC", 'slug': '7212ac70-0f7b-4a64-9e51-1a97eb6ddafa', 'depot': 'EVASION2026'},
]
MEDIAS = ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.svg', '.ico', '.mp3', '.mp4', '.webm', '.mov', '.m4v', '.json')
EXCLUS = re.compile(r'(^|/)(\.|outils/|serveur/|__pycache__/)|README|\.gitkeep$|\.(py|pyc|gs|yml|md|txt)$')
STRUCT = re.compile(r'^\s*(<!doctype[^>]*>|<html[^>]*>|</?head>|</?body>|</html>|<meta charset[^>]*>|'
                    r'<meta name="viewport"[^>]*>|<title>.*</title>|<link rel="(icon|apple-touch-icon)"[^>]*>)\s*$', re.I)
MARQUE = re.compile(r'\n?<!-- copie Claude : ([\w.-]+)@([0-9a-f]{7,40}) -->\s*$')


def git(*a, **k):
    return subprocess.check_output(['git'] + list(a), text=True, **k)


def sha(octets):
    return hashlib.sha256(octets).hexdigest()


def cloner(travail, depot):
    d = os.path.join(travail, 'depots', depot)
    if not os.path.isdir(os.path.join(d, '.git')):
        os.makedirs(os.path.dirname(d), exist_ok=True)
        subprocess.check_call(['git', 'clone', '-q', '--filter=blob:none', 'https://github.com/%s/%s.git' % (COMPTE, depot), d])
    return d


def base_probable(depot, actuel, avant=None):
    """Version publique sur laquelle la copie actuelle a été bâtie : parmi celles antérieures à la dernière
    publication de la copie (si on la connaît), celle qui en diffère le moins."""
    meilleur = None
    for h in git('-C', depot, 'log', '--format=%H', '-n', '60', *(['--before=' + avant] if avant else []), '--', 'index.html').split():
        try:
            b = git('-C', depot, 'show', h + ':index.html').splitlines()
        except subprocess.CalledProcessError:
            continue
        n = sum(1 for l in difflib.unified_diff(b, actuel, n=0, lineterm='') if l[:1] in '+-')
        if meilleur is None or n < meilleur[0]:
            meilleur = (n, h)
    return meilleur[1]


def habillage(base, actuel):
    """Différences propres à Claude entre la version publique de départ et la copie : ajouts purs, et remplacements
    de lignes de structure (doctype, head, body, title, icônes). Les autres écarts (données périmées) sont ignorés :
    c'est la version publique qui fait foi."""
    ops, ignores = [], []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, base, actuel, autojunk=False).get_opcodes():
        if tag == 'equal':
            continue
        supprimees = base[i1:i2]
        if tag == 'insert' or all(STRUCT.match(l) or not l.strip() for l in supprimees):
            ops.append((i1, i2, actuel[j1:j2]))
        else:
            ignores.append((i1, i2, actuel[j1:j2]))
    return ops, ignores


def correspondances(base, nouveau):
    c = {}
    for a, b, n in difflib.SequenceMatcher(None, base, nouveau, autojunk=False).get_matching_blocks():
        for k in range(n):
            c[a + k] = b + k
    return c


def appliquer(base, nouveau, ops):
    correspondance = correspondances(base, nouveau)
    modifs = []
    for i1, i2, lignes in ops:
        if i1 == i2:                      # ajout pur : on se cale sur la ligne voisine
            if i1 > 0 and (i1 - 1) in correspondance:
                p = correspondance[i1 - 1] + 1
            elif i1 in correspondance:
                p = correspondance[i1]
            elif i1 >= len(base):
                p = len(nouveau)
            else:
                raise ValueError('point d\'ancrage introuvable pour l\'ajout : %r' % (lignes[:1],))
            modifs.append((p, p, lignes))
        else:
            js = [correspondance.get(i) for i in range(i1, i2)]
            if None in js or js != list(range(js[0], js[0] + len(js))):
                # ligne de structure déjà absente de la nouvelle version : on se contente d'ajouter
                if i1 > 0 and (i1 - 1) in correspondance and lignes:
                    p = correspondance[i1 - 1] + 1
                    modifs.append((p, p, lignes))
                    continue
                if lignes:
                    raise ValueError('lignes de structure introuvables : %r' % (base[i1:i2][:2],))
                continue
            modifs.append((js[0], js[-1] + 1, lignes))
    sortie = list(nouveau)
    for a, b, lignes in sorted(modifs, key=lambda m: (m[0], m[1]), reverse=True):
        sortie[a:b] = lignes
    return sortie


def photos_casa(html, releve, fichiers):
    """Casablanca : recopie dans releve/ les photos publiées et complète la table PHOTOS_LOCALES de la page."""
    m = re.search(r'const PHOTOS_LOCALES = (\{.*?\});', html)
    if not m:
        return html, ['table PHOTOS_LOCALES absente : photos non ajoutées']
    table = json.loads(m.group(1))
    for f in sorted(os.listdir(os.path.join(releve, 'casa60'))):
        cle = f[:-4]
        chemin = table.setdefault(cle, 'releve/' + f)
        if chemin == 'releve/' + f:
            fichiers[chemin] = open(os.path.join(releve, 'casa60', f), 'rb').read()
    return html[:m.start(1)] + json.dumps(table, ensure_ascii=False) + html[m.end(1):], []


def secours_casa(html, releve):
    """Casablanca : rafraîchit le « relevé de secours » de la copie (ce qu'elle affiche à l'ouverture, avant toute lecture en direct)
    à partir du relevé public tenu à jour toutes les 30 minutes sur la branche releve (casa60-public.json)."""
    import datetime, unicodedata
    f = os.path.join(releve, 'casa60-public.json')
    m = re.search(r'  const SECOURS = (\{.*\});\n', html)
    t = re.search(r'const PHOTOS_LOCALES = (\{.*?\});', html)
    if not (os.path.exists(f) and m and t):
        return html, ['relevé de secours non rafraîchi (relevé public ou bloc SECOURS absent)']
    d = json.load(open(f, encoding='utf-8'))
    table = json.loads(t.group(1))
    def cle(x):
        x = ''.join(c for c in unicodedata.normalize('NFD', str(x)) if unicodedata.category(c) != 'Mn').lower()
        return re.sub(r'[^a-z0-9]+', '-', x).strip('-')
    loc = lambda a, b: table.get(cle(a + ' ' + str(b)[:1]), '')
    ident = lambda u: (re.search(r'id=([^&]+)', str(u or '')) or [None, None])[1]
    ids = {ident(p[2]): loc(p[0], p[1]) for p in d.get('photos', []) if len(p) > 2}
    for r in d.get('reponses', []):
        if len(r) > 8:
            r[7] = loc(r[0], r[1]) if r[7] else ''
            r[8] = ''
    d['photos'] = [[p[0], p[1], loc(p[0], p[1])] for p in d.get('photos', []) if len(p) > 2 and loc(p[0], p[1])]
    d['defi'] = [{'src': ids[ident(x.get('src'))], 'cap': x.get('cap', '')} for x in (d.get('defi') or []) if ids.get(ident(x.get('src')))]
    try:
        quand = datetime.datetime.fromisoformat(git('-C', releve, 'log', '-1', '--format=%cI', '--', 'casa60-public.json').strip())
    except Exception:
        quand = datetime.datetime.fromtimestamp(os.path.getmtime(f), datetime.timezone.utc)
    d['ok'] = True
    d['maj'] = quand.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
    try:
        from zoneinfo import ZoneInfo
        q = quand.astimezone(ZoneInfo('Europe/Paris'))
    except Exception:
        q = quand
    texte = json.dumps(d, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    html = html[:m.start(1)] + texte + html[m.end(1):]
    e = re.search(r"mj\.textContent = '(Relevé du [^']+)';", html)
    if e:
        html = html[:e.start(1)] + 'Relevé du %s à %d h %02d · « Rafraîchir maintenant » lit les réponses en direct' % (q.strftime('%d/%m/%Y'), q.hour, q.minute) + html[e.end(1):]
    return html, []


def scripts_invalides(html):
    """Garde-fou : vérifie avec node (s'il est installé) que chaque script de la page reconstruite se lit sans erreur.
    Rend le message d'erreur, ou '' si tout va bien. Exemple vécu le 05/12/2026 : un bloc ajouté à la main dans la copie,
    puis repris par le site public, se retrouvait en double (« Identifier ... has already been declared »)."""
    import shutil, tempfile
    if not shutil.which('node'):
        return ''
    f = tempfile.NamedTemporaryFile('w', suffix='.html', delete=False, encoding='utf-8')
    f.write(html)
    f.close()
    code = ("const fs=require('fs');const h=fs.readFileSync(process.argv[1],'utf8');"
            "const re=/<script(?![^>]*src)[^>]*>([\\s\\S]*?)<\\/script>/g;let m;"
            "while((m=re.exec(h))){if(/json/.test(m[0].slice(0,60)))continue;try{new Function(m[1])}catch(e){console.log(e.message);break}}")
    try:
        return subprocess.run(['node', '-e', code, f.name], capture_output=True, text=True, timeout=60).stdout.strip()[:200]
    except Exception:
        return ''
    finally:
        os.unlink(f.name)


def synchroniser(travail, site, releve):
    cle, notes = site['cle'], []
    dossier_actuel = os.path.join(travail, 'actuel', cle)
    actuel_txt = open(os.path.join(dossier_actuel, 'index.html'), encoding='utf-8').read()
    liste = json.load(open(os.path.join(dossier_actuel, 'files.json'), encoding='utf-8'))
    actuels = {f['path']: f.get('sha256') for f in liste['files']}
    depot = cloner(travail, site['depot'])
    tete = git('-C', depot, 'rev-parse', 'HEAD').strip()
    m = MARQUE.search(actuel_txt)
    if m:
        actuel_txt = actuel_txt[:m.start()]
    actuel = actuel_txt.splitlines()
    try:
        base_sha = git('-C', depot, 'rev-parse', '--verify', '-q', m.group(2) + '^{commit}').strip() if m else ''
    except subprocess.CalledProcessError:
        base_sha = ''
    if not base_sha:
        base_sha = base_probable(depot, actuel, liste.get('updated_at'))
    base = git('-C', depot, 'show', base_sha + ':index.html').splitlines()
    nouveau = open(os.path.join(depot, 'index.html'), encoding='utf-8').read().splitlines()
    ops, ignores = habillage(base, actuel)
    # Écart de contenu : si le site public n'a pas touché ces lignes depuis, c'est la copie Claude qui a pris de
    # l'avance (modification faite dans Claude seulement). On ne l'écrase pas : on s'arrête et on le signale.
    corr = correspondances(base, nouveau)
    texte_nouveau = set(nouveau)
    for i1, i2, lignes in ignores:
        intact = all(i in corr for i in range(i1, i2))
        absentes = [l for l in lignes if l.strip() and l not in texte_nouveau]
        if intact and absentes:
            raise ValueError('la copie Claude contient des modifications absentes du site public (à reporter d\'abord '
                             'sur GitHub) : ' + ' | '.join(l.strip()[:90] for l in absentes[:3]))
    if ignores:
        notes.append('%d passage(s) périmé(s) de l\'ancienne copie remplacé(s) par la version publique' % len(ignores))
    html = '\n'.join(appliquer(base, nouveau, ops))
    # contrôle : chaque ajout propre à Claude doit se retrouver dans la nouvelle page
    for _, _, lignes in ops:
        for l in lignes:
            if l.strip() and l not in html:
                raise ValueError('habillage incomplet après reconstruction : %r' % l[:80])
    fichiers = {}
    if cle == 'casa60':
        html, n = photos_casa(html, releve, fichiers)
        html, n2 = secours_casa(html, releve)
        n = n + n2
        notes += n
    if cle == 'evasion':
        r = os.path.join(releve, 'evasion')
        if os.path.exists(os.path.join(r, 'releve.json')):
            fichiers['releve.json'] = open(os.path.join(r, 'releve.json'), 'rb').read()
            for sous in ('direct', 'souvenirs'):
                for f in (sorted(os.listdir(os.path.join(r, sous))) if os.path.isdir(os.path.join(r, sous)) else []):
                    fichiers['img/%s/%s' % (sous, f)] = open(os.path.join(r, sous, f), 'rb').read()
        else:
            notes.append('relevé L\'Évasion absent : portraits non mis à jour')
    html = html.rstrip('\n') + '\n<!-- copie Claude : %s@%s -->' % (site['depot'], tete[:12])
    fichiers['index.html'] = html.encode('utf-8')
    # fichiers du site public : ceux que la copie a déjà, et les nouveaux médias
    for chemin in git('-C', depot, 'ls-files').splitlines():
        if chemin == 'index.html' or EXCLUS.search(chemin):
            continue
        if chemin in actuels or (chemin.lower().endswith(MEDIAS) and chemin.count('/') >= 1):
            fichiers.setdefault(chemin, open(os.path.join(depot, chemin), 'rb').read())
    pb = scripts_invalides(html)
    if pb:
        return {'site': site['nom'], 'slug': site['slug'], 'erreur': 'page reconstruite invalide, rien à publier : ' + pb, 'a_publier': []}
    a_publier = []
    for chemin, octets in sorted(fichiers.items()):
        if chemin == 'index.html':
            # on ne republie la page que si son contenu change ou si elle a été bâtie sur une autre version publique
            if MARQUE.sub('', html).rstrip('\n') == actuel_txt.rstrip('\n') and m and tete.startswith(m.group(2)):
                continue
        elif len(re.sub(r'[^0-9a-f]', '', str(actuels.get(chemin) or ''))) >= 16 and sha(octets).startswith(re.sub(r'[^0-9a-f]', '', str(actuels[chemin]))):
            # empreinte identique (la liste des fichiers d'un artefact ne donne parfois que le début de l'empreinte)
            continue
        dest = os.path.join(travail, 'sortie', cle, chemin)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        open(dest, 'wb').write(octets)
        a_publier.append({'as': chemin, 'path': os.path.abspath(dest)})
    return {'site': site['nom'], 'slug': site['slug'], 'depot': site['depot'], 'version_publique': tete[:12],
            'base_de_la_copie': base_sha[:12], 'a_publier': a_publier, 'remarques': notes}


def main(travail):
    releve = os.path.join(travail, 'releve')
    if not os.path.isdir(releve):
        subprocess.check_call(['git', 'clone', '-q', '--depth', '1', '--branch', 'releve',
                               'https://github.com/%s/%s.git' % (COMPTE, RELEVE), releve])
    shutil.rmtree(os.path.join(travail, 'sortie'), ignore_errors=True)
    os.makedirs(os.path.join(travail, 'sortie'))
    plan = []
    for site in SITES:
        if not os.path.exists(os.path.join(travail, 'actuel', site['cle'], 'index.html')):
            plan.append({'site': site['nom'], 'slug': site['slug'], 'erreur': 'copie actuelle non fournie', 'a_publier': []})
            continue
        try:
            plan.append(synchroniser(travail, site, releve))
        except Exception as e:  # noqa — un site en échec n'empêche pas les autres
            plan.append({'site': site['nom'], 'slug': site['slug'], 'erreur': str(e)[:300], 'a_publier': []})
    json.dump(plan, open(os.path.join(travail, 'sortie', 'plan.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    for p in plan:
        if p.get('erreur'):
            print('%s : ÉCHEC — %s' % (p['site'], p['erreur']))
        else:
            print('%s : %d fichier(s) à publier (public %s)%s' % (p['site'], len(p['a_publier']), p['version_publique'],
                  ' — ' + ' ; '.join(p['remarques']) if p['remarques'] else ''))


if __name__ == '__main__':
    main(sys.argv[1])
