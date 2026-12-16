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
STORICO_MAX = 100   # salvataggi precedenti tenuti nel file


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


def testo_percentuali(percentuali, precedente=None, autore=None, eccezioni=None):
    """Contenuto del file da salvare: percentuali maggiori di 0 ed eccezioni, chi le ha salvate e
    lo storico dei salvataggi (il più recente per primo), a cui si aggiunge `precedente`."""
    pulite = {p: _numero(v) for p, v in sorted(percentuali.items()) if v and float(v) > 0}
    storico = []
    if precedente and precedente.get("aggiornato"):
        voce = {k: precedente[k] for k in ("aggiornato", "da", "percentuali", "eccezioni") if precedente.get(k)}
        voce.setdefault("percentuali", {})
        storico = [voce, *precedente.get("storico", [])][:STORICO_MAX]
    contenuto = {"percentuali": pulite}
    if pulisci_eccezioni(eccezioni):
        contenuto["eccezioni"] = pulisci_eccezioni(eccezioni)
    contenuto["aggiornato"] = datetime.now(ROMA).strftime("%d/%m/%Y alle %H:%M")
    if autore:
        contenuto["da"] = autore
    contenuto["storico"] = storico
    return json.dumps(contenuto, ensure_ascii=False, indent=2) + "\n"


def _t(v):
    return f"{float(v):,.1f}".rstrip("0").rstrip(".") + " t"


def differenze(nuova, vecchia, nomi=None):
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


def dati_agenti(dati, percentuali, cfg, dettaglio=False, eccezioni=None):
    """Dati per la pagina degli agenti, dal formato di src.pagina.prepara_dati (online/dati.json).
    dettaglio=False (scelta del 04/12): senza tipo e imballo; con True le righe tipo/imballo,
    per quando si deciderà di mostrarle.
    Nelle città con più magazzini (Ravenna) il totale della città si ripartisce sui magazzini
    in proporzione al loro disponibile positivo (richiesta del 16/12: dettaglio per magazzino
    quando l'agente sceglie Ravenna); la riga ha allora c = colonna del magazzino. Nelle città
    con un solo magazzino c = città, e il nome del magazzino non arriva alla pagina."""
    zone = citta(cfg)
    eccezioni = eccezioni or {}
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
        positive = [(tic, v) for tic, v in voci if v > 0]
        base = sum(v for _, v in positive)
        primo = min((ordine[(p, *tic, z)] for tic, _ in voci), default=ordine_prodotto.get(p, 0))
        if base <= 0:   # nessuna riga positiva (eccezione): una riga sola, non ripartita
            righe.append({"p": p, "t": "", "i": "", "z": z, "k": primo, "c": z,
                          "m": "Non ripartito" if z in multi else z, "disp": totale})
            continue
        # il totale si ripartisce sulle righe positive; le negative non compaiono
        quote = [(tic, round(v / base * totale, 1)) for tic, v in positive]
        # l'arrotondamento non deve spostare il totale: la differenza va sulla riga più grande
        scarto = round(totale - sum(q for _, q in quote), 1)
        if scarto:
            n = max(range(len(quote)), key=lambda j: quote[j][1])
            quote[n] = (quote[n][0], round(quote[n][1] + scarto, 1))
        for (t, i, c), disp in quote:
            if disp > 0:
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
        "prodotti": [{"id": p["id"], "nome": p["nome"]} for p in dati["prodotti"] if p["id"] in con_righe],
        "righe": righe,
        "storico": [],
        "agenti": True,
        "dettaglio": dettaglio,
        "online": True,
        "live": True,
    }
