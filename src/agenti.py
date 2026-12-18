"""Disponibilità per gli agenti: solo una percentuale della quantità vera, per prodotto.

Le percentuali si decidono nell'app interna (tab "Percentuali agenti") e stanno in
online/percentuali_agenti.json:
    {"percentuali": {"UREA": 50, ...}, "eccezioni": {"UREA": {"Ravenna": 400}}, "aggiornato": "...",
     "da": "...", "storico": [...]}
Un prodotto senza percentuale vale 0% e agli agenti non compare. Per prodotto e città si
mostra la percentuale del disponibile netto (mai negativo). Le eccezioni (decise nel popup
"Anteprima agenti") sostituiscono quel calcolo con una quantità scritta a mano, anche più alta
del disponibile vero (l'app lo segnala, non lo impedisce: scelta del 04/12). Le eccezioni
restano anche quando arrivano dati nuovi.
Per ora senza dettaglio tipo/imballo (se un giorno lo si vuole: dati_agenti(..., dettaglio=True),
che ripartisce il totale sulle righe positive).

Il calcolo si fa qui, sul server: nella pagina degli agenti arrivano solo i numeri già
ridotti, per città (Ravenna, Oristano, Savona; conti deposito esclusi) e, nelle città con più
magazzini (Ravenna), per magazzino (dal 16/12). Mai le quantità vere, la merce in arrivo, il
venduto o lo storico: tutto ciò che sta nella pagina è leggibile dal browser.
"""
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

# Niente src.config qui: questo file va anche nel repo pubblico dell'app agenti (pubblica_agenti.py),
# che non ha config.yaml. La cartella del progetto si ricava da qui.
RADICE = Path(__file__).resolve().parent.parent
PERCENTUALI = RADICE / "online" / "percentuali_agenti.json"
PERCENTUALI_REPO = "online/percentuali_agenti.json"   # lo stesso file, come percorso nel repo GitHub
ROMA = ZoneInfo("Europe/Rome")
# Salvataggi precedenti tenuti nel file: tutti (dal 16/12), perché servono a ricostruire giorno per
# giorno cosa hanno visto gli agenti (storico_mostrato). Pochi byte per salvataggio.
STORICO_MAX = None


def leggi_file_percentuali():
    """Il file intero (vedi sopra); vuoto se manca o è illeggibile."""
    try:
        return json.loads(PERCENTUALI.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def percentuali_da(file):
    """{id prodotto: percentuale} dal contenuto del file (dict)."""
    return {p: float(v) for p, v in (file or {}).get("percentuali", {}).items()}


def eccezioni_da(file):
    """{id prodotto: {città: ton scritte a mano}} dal contenuto del file (dict)."""
    return {p: {z: float(v) for z, v in c.items()} for p, c in (file or {}).get("eccezioni", {}).items()}


def ripartizione_da(file):
    """{id prodotto: {colonna magazzino: percentuale}} dal contenuto del file (dict): come si divide
    tra i magazzini il totale di una città con più magazzini (Ravenna), deciso a mano nel popup.
    Senza: in proporzione al disponibile vero di ciascun magazzino."""
    return {p: {m: float(v) for m, v in c.items()} for p, c in (file or {}).get("ripartizione", {}).items()}


def nascosti_da(file):
    """{id prodotto} nascosti agli agenti con il tick "Nascondi" (richiesta del 18/12): non compaiono
    qualunque sia la percentuale, che resta salvata e torna valida togliendo il tick."""
    return set((file or {}).get("nascosti", []))


def leggi_nascosti():
    return nascosti_da(leggi_file_percentuali())


def non_vendita_da(file):
    """{id prodotto: {città}} "non in vendita" in quella città (pulsante "Non disp." nel popup, 18/12):
    agli agenti la cella compare, ma grigio chiaro, barrata e con ⛔ (c'è, ma lì non la si vuole
    vendere). Nel file: {"non_in_vendita": {"DAP": ["Oristano"]}}."""
    nv = (file or {}).get("non_in_vendita") or {}
    if not isinstance(nv, dict):   # formato per prodotto, provato e scartato il 18/12
        return {}
    return {p: set(c) for p, c in nv.items() if c}


def leggi_non_vendita():
    return non_vendita_da(leggi_file_percentuali())


def pulisci_ripartizione(ripartizione):
    """Solo le ripartizioni valide: percentuali >= 0 che sommano 100 (le altre si scartano)."""
    pulite = {}
    for p in sorted(ripartizione or {}):
        c = {m: _numero(max(float(v), 0.0)) for m, v in sorted(ripartizione[p].items()) if v is not None}
        c = {m: v for m, v in c.items() if v > 0}
        if c and abs(sum(c.values()) - 100) < 0.05:
            pulite[p] = c
    return pulite


def leggi_ripartizione():
    return ripartizione_da(leggi_file_percentuali())


def leggi_percentuali():
    """{id prodotto: percentuale}."""
    return percentuali_da(leggi_file_percentuali())


def leggi_eccezioni():
    return eccezioni_da(leggi_file_percentuali())


def _numero(v):
    v = round(float(v), 1)
    return int(v) if v == int(v) else v


def pulisci_eccezioni(eccezioni):
    """Solo i valori validi (numeri >= 0), ordinati per prodotto e città."""
    pulite = {}
    for p in sorted(eccezioni or {}):
        c = {z: _numero(max(float(v), 0.0)) for z, v in sorted(eccezioni[p].items()) if v is not None}
        if c:
            pulite[p] = c
    return pulite


def testo_percentuali(percentuali, precedente=None, autore=None, eccezioni=None, ripartizione=None, nascosti=None,
                      non_vendita=None):
    """Contenuto del file da salvare: percentuali maggiori di 0, eccezioni e ripartizioni, chi le ha salvate e
    lo storico dei salvataggi (il più recente per primo), a cui si aggiunge `precedente`."""
    pulite = {p: _numero(v) for p, v in sorted(percentuali.items()) if v and float(v) > 0}
    storico = []
    if precedente and precedente.get("aggiornato"):
        voce = {k: precedente[k] for k in ("aggiornato", "da", "percentuali", "eccezioni", "ripartizione", "nascosti",
                                       "non_in_vendita")
                if precedente.get(k)}
        voce.setdefault("percentuali", {})
        storico = [voce, *precedente.get("storico", [])][:STORICO_MAX]
    contenuto = {"percentuali": pulite}
    if pulisci_eccezioni(eccezioni):
        contenuto["eccezioni"] = pulisci_eccezioni(eccezioni)
    if pulisci_ripartizione(ripartizione):
        contenuto["ripartizione"] = pulisci_ripartizione(ripartizione)
    if nascosti:
        contenuto["nascosti"] = sorted(nascosti)
    nv = {p: sorted(c) for p, c in sorted((non_vendita or {}).items()) if c}
    if nv:
        contenuto["non_in_vendita"] = nv
    contenuto["aggiornato"] = datetime.now(ROMA).strftime("%d/%m/%Y alle %H:%M")
    if autore:
        contenuto["da"] = autore
    contenuto["storico"] = storico
    return json.dumps(contenuto, ensure_ascii=False, indent=2) + "\n"


def unisci(base, mia, loro):
    """Due salvataggi partiti dalla stessa versione `base` (file come dict): `mia` (quello che si
    sta salvando) e `loro` (salvato nel frattempo da un altro, già nel file). Si parte da `loro` e si
    rimettono solo le cose che `mia` ha cambiato rispetto a `base`, prodotto per prodotto, per
    percentuale, valori a mano, ripartizione e nascosti: così nessuno dei due perde le sue modifiche
    (se tutti e due hanno cambiato la stessa cosa vale `mia`, l'ultimo salvataggio).
    Restituisce (percentuali, eccezioni, ripartizione, nascosti, non in vendita)."""
    def parti(f):
        return [{p: v for p, v in percentuali_da(f).items() if v > 0}, eccezioni_da(f), ripartizione_da(f),
                {p: True for p in nascosti_da(f)},
                {p: tuple(sorted(c)) for p, c in non_vendita_da(f).items()}]
    risultato = []
    for b, m, l in zip(parti(base), parti(mia), parti(loro)):
        r = dict(l)
        for p in set(b) | set(m):
            if m.get(p) != b.get(p):
                if p in m:
                    r[p] = m[p]
                else:
                    r.pop(p, None)
        risultato.append(r)
    pct, ecc, rip, nasc, nv = risultato
    return pct, ecc, rip, set(nasc), {p: set(c) for p, c in nv.items()}


def _t(v):
    return f"{float(v):,.1f}".rstrip("0").rstrip(".") + " t"


def _quote(c, etichette):
    return " · ".join(f"{etichette.get(m, m)} {float(v):g}%" for m, v in c.items())


def differenze(nuova, vecchia, nomi=None, etichette=None):
    """Cosa è cambiato da `vecchia` a `nuova` (due versioni del file: percentuali + eccezioni),
    in frasi brevi per lo storico. Con vecchia=None: la prima configurazione, per intero."""
    nomi = nomi or {}
    nome = lambda p: nomi.get(p, p)  # noqa: E731
    pct = lambda v: f"{float(v):g}%"  # noqa: E731
    np_, vp = nuova.get("percentuali") or {}, (vecchia or {}).get("percentuali") or {}
    righe = []
    for p in sorted(set(np_) | set(vp), key=nome):
        a, b = vp.get(p, 0), np_.get(p, 0)
        if a != b:
            righe.append(f"{nome(p)}: {pct(a)} → {pct(b)}")
    ne, ve = nuova.get("eccezioni") or {}, (vecchia or {}).get("eccezioni") or {}
    for p in sorted(set(ne) | set(ve), key=nome):
        for z in sorted(set(ne.get(p, {})) | set(ve.get(p, {}))):
            a, b = ve.get(p, {}).get(z), ne.get(p, {}).get(z)
            if a == b:
                continue
            if a is None:
                righe.append(f"{nome(p)} {z}: a mano {_t(b)}")
            elif b is None:
                righe.append(f"{nome(p)} {z}: tolto il valore a mano ({_t(a)}), torna alla percentuale")
            else:
                righe.append(f"{nome(p)} {z}: a mano {_t(a)} → {_t(b)}")
    etichette = etichette or {}
    nr, vr = nuova.get("ripartizione") or {}, (vecchia or {}).get("ripartizione") or {}
    for p in sorted(set(nr) | set(vr), key=nome):
        a, b = vr.get(p), nr.get(p)
        if a == b:
            continue
        if b is None:
            righe.append(f"{nome(p)}: tolta la ripartizione tra i magazzini, torna in proporzione al disponibile")
        else:
            righe.append(f"{nome(p)}: ripartizione tra i magazzini {_quote(b, etichette)}")
    nn, vn = set(nuova.get("nascosti") or []), set((vecchia or {}).get("nascosti") or [])
    for p in sorted(nn ^ vn, key=nome):
        righe.append(f"{nome(p)}: nascosto agli agenti" if p in nn else f"{nome(p)}: di nuovo visibile agli agenti")
    nv, vv = non_vendita_da(nuova), non_vendita_da(vecchia)
    for p in sorted(set(nv) | set(vv), key=nome):
        for z in sorted(nv.get(p, set()) ^ vv.get(p, set())):
            righe.append(f"{nome(p)} {z}: non in vendita (agli agenti barrato)" if z in nv.get(p, set())
                         else f"{nome(p)} {z}: di nuovo in vendita")
    return righe


def citta(cfg):
    """Le zone mostrate agli agenti: tutte tranne i conti deposito."""
    return [z for z in cfg["zone"].values() if z != cfg["zona_raggruppata"]]


def totali_reali(dati, cfg):
    """{id prodotto: disponibile vero nelle città degli agenti} (per la tab delle percentuali)."""
    zone = set(citta(cfg))
    tot = {}
    for r in dati["righe"]:
        if r["z"] in zone:
            tot[r["p"]] = tot.get(r["p"], 0.0) + r["disp"]
    return tot


def netti_per_citta(dati, cfg):
    """{(id prodotto, città): disponibile vero netto}."""
    zone = set(citta(cfg))
    netti = {}
    for r in dati["righe"]:
        if r["z"] in zone:
            netti[(r["p"], r["z"])] = netti.get((r["p"], r["z"]), 0.0) + r["disp"]
    return netti


def ridotto(valore, percentuale):
    """Quantità mostrata agli agenti: percentuale del vero, mai negativa, a un decimale."""
    return round(max(valore, 0.0) * percentuale / 100, 1)


def con_eccezione(eccezione):
    """Quantità scritta a mano: vale così com'è, anche oltre il disponibile vero (scelta del
    04/12: l'app lo segnala, non lo impedisce); solo mai negativa."""
    return round(max(float(eccezione), 0.0), 1)


def oltre_il_disponibile(dati, cfg, eccezioni):
    """{id prodotto} con almeno una cella scritta a mano più alta del disponibile vero."""
    netti = netti_per_citta(dati, cfg)
    return {p for p, c in eccezioni.items() for z, v in c.items() if v > max(netti.get((p, z), 0.0), 0.0) + 0.05}


def _parti(totale, pesi):
    """[(chiave, quota)] di `totale` in proporzione ai pesi (> 0), a un decimale, quote a zero
    tolte. L'arrotondamento non deve spostare il totale: la differenza va sulla quota più grande."""
    base = sum(v for _, v in pesi)
    if base <= 0:
        return []
    quote = [(k, round(v / base * totale, 1)) for k, v in pesi]
    scarto = round(totale - sum(q for _, q in quote), 1)
    if scarto:
        n = max(range(len(quote)), key=lambda j: quote[j][1])
        quote[n] = (quote[n][0], round(quote[n][1] + scarto, 1))
    return [(k, q) for k, q in quote if q > 0]


def magazzini_citta(dati, cfg):
    """{città: [(colonna, etichetta)]} delle città degli agenti con più magazzini (Ravenna),
    nell'ordine della pagina interna."""
    zone = set(citta(cfg))
    per = {}
    for c in dati.get("colonne", []):
        if c.get("zona") in zone:
            per.setdefault(c["zona"], []).append((c["id"], c["label"]))
    return {z: cc for z, cc in per.items() if len(cc) > 1}


def netti_per_magazzino(dati, cfg):
    """{(id prodotto, colonna magazzino): disponibile vero netto}, città degli agenti."""
    zone = set(citta(cfg))
    netti = {}
    for r in dati["righe"]:
        if r["z"] in zone:
            netti[(r["p"], r["c"])] = netti.get((r["p"], r["c"]), 0.0) + r["disp"]
    return netti


def _quando(testo):
    """"14/12/2026 alle 10:20" → datetime (None se illeggibile)."""
    try:
        return datetime.strptime(testo, "%d/%m/%Y alle %H:%M")
    except (TypeError, ValueError):
        return None


# Da quando gli agenti vedono Ravenna divisa per magazzino (prima solo il totale della città)
DIVISIONE_MAGAZZINI_DAL = "2026-12-16"


def storico_mostrato(dati, file, cfg, prodotto=None):
    """Giorno per giorno: disponibile vero e quanto hanno visto gli agenti, per porto e, nelle
    città con più magazzini (Ravenna), anche per magazzino.
    [{"d": "2026-12-14", "p": prodotto, "z": città, "c": None | colonna magazzino,
      "vero": t, "mostrato": t | None}]   (c=None: la riga della città intera)
    Il vero è lo storico della pagina (netto, foglio di quel giorno); il mostrato si ricostruisce
    con le impostazioni salvate in vigore a fine giornata (percentuale, valore a mano, divisione
    tra i magazzini), con lo stesso calcolo dell'app agenti: è ciò che vedevano, giorno per giorno.
    None prima del primo salvataggio (l'app agenti non c'era) e, per i magazzini, prima di
    DIVISIONE_MAGAZZINI_DAL (gli agenti vedevano solo la città)."""
    versioni = []
    for v in [file or {}, *(file or {}).get("storico", [])]:
        q = _quando(v.get("aggiornato"))
        if q:
            nasc = nascosti_da(v)
            versioni.append((q, {p: x for p, x in percentuali_da(v).items() if p not in nasc},
                             {p: c for p, c in eccezioni_da(v).items() if p not in nasc}, ripartizione_da(v)))
    versioni.sort(key=lambda x: x[0])
    zone = set(citta(cfg))

    def in_vigore(d):
        fine = datetime.strptime(d, "%Y-%m-%d").replace(hour=23, minute=59)
        valide = [v for v in versioni if v[0] <= fine]
        return valide[-1] if valide else None

    per_mag = {}   # (d, p, z) -> [(colonna, vero)]
    for s in dati.get("storico_magazzini", []):
        if s["z"] in zone and prodotto in (None, s["p"]):
            per_mag.setdefault((s["d"], s["p"], s["z"]), []).append((s["c"], s["v"]))
    serie = []
    for s in dati.get("storico", []):
        if s["z"] not in zone or prodotto not in (None, s["p"]):
            continue
        d, p, z = s["d"], s["p"], s["z"]
        imp = in_vigore(d)
        mostrato = None
        if imp:
            _, pct, ecc, _ = imp
            mostrato = (con_eccezione(ecc[p][z]) if z in ecc.get(p, {}) else ridotto(s["v"], pct.get(p, 0)))
        serie.append({"d": d, "p": p, "z": z, "c": None, "vero": round(s["v"], 1), "mostrato": mostrato})
        mags = per_mag.get((d, p, z), [])
        if not mags:
            continue
        quote = {}
        if mostrato is not None and d >= DIVISIONE_MAGAZZINI_DAL:
            mano = {m: q for m, q in imp[3].get(p, {}).items() if m in {c for c, _ in mags}}
            pesi = list(mano.items()) if mano else [(c, v) for c, v in mags if v > 0]
            quote = dict(_parti(mostrato, pesi))
        for c, v in mags:
            serie.append({"d": d, "p": p, "z": z, "c": c, "vero": round(v, 1),
                          "mostrato": (quote.get(c, 0.0) if mostrato is not None and d >= DIVISIONE_MAGAZZINI_DAL
                                       else None)})
    return sorted(serie, key=lambda x: (x["p"], x["d"], x["z"], x["c"] or ""))


def dati_agenti(dati, percentuali, cfg, dettaglio=False, eccezioni=None, ripartizione=None, nascosti=None,
                non_vendita=None):
    """Dati per la pagina degli agenti, dal formato di src.pagina.prepara_dati (online/dati.json).
    dettaglio=False (scelta del 04/12): senza tipo e imballo; con True le righe tipo/imballo,
    per quando si deciderà di mostrarle.
    Nelle città con più magazzini (Ravenna) il totale della città si ripartisce sui magazzini
    in proporzione al loro disponibile positivo (richiesta del 16/12: dettaglio per magazzino
    quando l'agente sceglie Ravenna), oppure con le percentuali per magazzino decise a mano nel
    popup (`ripartizione`, anche verso un magazzino oggi vuoto: segnalato, non impedito); la riga
    ha allora c = colonna del magazzino. Nelle città
    con un solo magazzino c = città, e il nome del magazzino non arriva alla pagina."""
    zone = citta(cfg)
    nascosti = set(nascosti or ())   # tick "Nascondi": come 0% e senza valori a mano
    percentuali = {p: v for p, v in percentuali.items() if p not in nascosti}
    eccezioni = {p: c for p, c in (eccezioni or {}).items() if p not in nascosti}
    ripartizione = ripartizione or {}
    etichette = {c["id"]: c["label"] for c in dati.get("colonne", [])}
    magazzini = {}   # città -> colonne dei magazzini, nell'ordine dei dati
    for r in dati["righe"]:
        if r["z"] in zone and r["c"] not in magazzini.setdefault(r["z"], []):
            magazzini[r["z"]].append(r["c"])
    ordine_col = {c["id"]: n for n, c in enumerate(dati.get("colonne", []))}
    for z in magazzini:
        magazzini[z].sort(key=lambda c: ordine_col.get(c, len(ordine_col)))
    multi = {z for z, cc in magazzini.items() if len(cc) > 1}

    somme, ordine = {}, {}
    for r in dati["righe"]:
        if r["z"] not in zone or (percentuali.get(r["p"], 0) <= 0 and r["p"] not in eccezioni):
            continue
        chiave = (r["p"], r["t"] if dettaglio else "", r["i"] if dettaglio else "", r["c"], r["z"])
        somme[chiave] = somme.get(chiave, 0.0) + r["disp"]
        ordine[chiave] = min(ordine.get(chiave, r["k"]), r["k"])

    # Per prodotto e città il totale agenti è la percentuale del NETTO (prudente: un tipo/imballo
    # o un magazzino venduto oltre la giacenza riduce anche gli altri), o l'eccezione scritta a mano.
    per_citta = {}
    for (p, t, i, c, z), v in somme.items():
        per_citta.setdefault((p, z), []).append(((t, i, c), v))
    # un'eccezione vale anche dove oggi non c'è merce (può superare il disponibile)
    for p, cc in eccezioni.items():
        for z in cc:
            if z in zone:
                per_citta.setdefault((p, z), [])
    ordine_prodotto = {p["id"]: n for n, p in enumerate(dati["prodotti"])}
    righe = []

    def aggiungi(p, t, i, c, z, k, disp):
        col = c if z in multi else z
        righe.append({"p": p, "t": t, "i": i, "z": z, "k": k, "c": col,
                      "m": etichette.get(c, c) if z in multi else z, "disp": disp})

    for (p, z), voci in per_citta.items():
        netto = sum(v for _, v in voci)
        if z in eccezioni.get(p, {}):
            totale = con_eccezione(eccezioni[p][z])
        else:
            totale = ridotto(netto, percentuali.get(p, 0))
        if totale <= 0:
            continue
        quote_mano = {m: q for m, q in ripartizione.get(p, {}).items() if m in magazzini.get(z, [])}
        if z in multi and quote_mano:
            # prima tra i magazzini con le percentuali decise a mano, poi (con il dettaglio) sulle
            # righe tipo/imballo positive di ciascun magazzino
            primo = min((ordine[(p, *tic, z)] for tic, _ in voci), default=ordine_prodotto.get(p, 0))
            for m, q in _parti(totale, [(m, q) for m, q in quote_mano.items() if q > 0]):
                pos = [((t, i), v) for (t, i, c), v in voci if c == m and v > 0]
                if not dettaglio or not pos:
                    aggiungi(p, "", "", m, z, primo, q)
                    continue
                for (t, i), disp in _parti(q, pos):
                    aggiungi(p, t, i, m, z, ordine[(p, t, i, m, z)], disp)
            continue
        positive = [(tic, v) for tic, v in voci if v > 0]
        base = sum(v for _, v in positive)
        primo = min((ordine[(p, *tic, z)] for tic, _ in voci), default=ordine_prodotto.get(p, 0))
        if base <= 0:   # nessuna riga positiva (eccezione): una riga sola, non ripartita
            righe.append({"p": p, "t": "", "i": "", "z": z, "k": primo, "c": z,
                          "m": "Non ripartito" if z in multi else z, "disp": totale})
            continue
        # il totale si ripartisce sulle righe positive; le negative non compaiono
        for (t, i, c), disp in _parti(totale, positive):
            aggiungi(p, t, i, c, z, ordine[(p, t, i, c, z)], disp)
    con_righe = {r["p"] for r in righe}
    colonne_magazzini = []
    for z in zone:
        if z in multi:
            usate = {r["c"] for r in righe if r["z"] == z}
            colonne_magazzini += [{"id": c, "label": etichette.get(c, c), "zona": z}
                                  for c in magazzini[z] if c in usate]
            if z in usate:   # eccezioni senza merce: colonna "Non ripartito"
                colonne_magazzini.append({"id": z, "label": "Non ripartito", "zona": z})
    return {
        "generato": dati["generato"],
        "data": dati["data"],
        "zone": zone,
        "colonne": [{"id": z, "label": z, "zona": z} for z in zone],
        "colonne_magazzini": colonne_magazzini,
        # "nv": città dove il prodotto non è in vendita, la pagina le mostra grige e barrate
        "prodotti": [{"id": p["id"], "nome": p["nome"],
                      **({"nv": nv} if (nv := [z for z in zone if z in (non_vendita or {}).get(p["id"], ())]) else {})}
                     for p in dati["prodotti"] if p["id"] in con_righe],
        "righe": righe,
        "storico": [],
        "agenti": True,
        "dettaglio": dettaglio,
        "online": True,
        "live": True,
    }
