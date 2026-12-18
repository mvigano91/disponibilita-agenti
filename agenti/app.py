"""App "Disponibilità magazzino agenti" (Streamlit Community Cloud, separata dall'app interna).

Mostra agli agenti solo una percentuale della disponibilità vera, per prodotto, nelle tre
città (conti deposito esclusi), e solo la vista "Disponibile". Le percentuali si decidono
nell'app interna (tab "Percentuali agenti") e stanno in online/percentuali_agenti.json.

Il calcolo si fa qui sul server (src/agenti.py): nella pagina arrivano solo i numeri già ridotti.

Dove sta: il codice vive nel repo privato; `python pubblica_agenti.py` ne copia solo i file
necessari in un repo PUBBLICO (senza dati), da cui gira l'app pubblica su Streamlit (il piano
gratuito ha una sola app privata, già usata dall'app interna). Di conseguenza:
- i dati NON stanno qui: con `github_token` + `repo_dati` nei secrets l'app legge
  online/dati.json e online/percentuali_agenti.json dal repo privato, con l'API di GitHub
  (token di sola lettura); senza (in locale) li legge dalla cartella del progetto;
- l'accesso è protetto da `password_agenti` nei secrets (chiesta prima di leggere i dati).

Avvio in locale:  streamlit run agenti/app.py --server.port 8512
"""
import base64
import hmac
import json
import sys
import urllib.request
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

QUI = Path(__file__).resolve().parent
RADICE = QUI.parent
sys.path.insert(0, str(RADICE))  # per importare src/ anche quando si avvia da qui

# Dopo un push Streamlit Cloud riesegue questo file nuovo ma tiene in memoria i moduli di src/
# (e online/) vecchi: un nome nuovo importato qui sotto darebbe ImportError (successo il 16/12).
# Si ricaricano i moduli del progetto cambiati su disco da quando sono stati caricati, prima le
# dipendenze (ordine inverso di importazione).
def _ricarica_moduli_cambiati():
    import importlib
    import os
    import time
    nostri = [(n, m) for n, m in list(sys.modules.items())
              if n.split(".")[0] in ("src", "online") and getattr(m, "__file__", None)]
    for nome, modulo in reversed(nostri):
        try:
            # senza il segno (caricato prima di questo codice): età ignota, si ricarica una volta
            if os.path.getmtime(modulo.__file__) > getattr(modulo, "_caricato_il", 0):
                importlib.reload(modulo)
                modulo._caricato_il = time.time()
        except Exception:
            pass   # mai bloccare l'app per questo


_ricarica_moduli_cambiati()


from src.agenti import (dati_agenti, eccezioni_da, nascosti_da, non_vendita_da, percentuali_da,  # noqa: E402
                        ripartizione_da)

DATI_JSON = "online/dati.json"
PERCENTUALI_JSON = "online/percentuali_agenti.json"
# I contatti (nomi e telefoni dei colleghi) stanno nel repo privato, non qui: questo file va nel
# repo PUBBLICO. Si cambiano in online/contatti_agenti.json, senza ripubblicare l'app.
CONTATTI_JSON = "online/contatti_agenti.json"
MODELLO = RADICE / "templates" / "pagina.html"
LOGO = RADICE / "templates" / "logo.png"
SEGNAPOSTO = "/*__DATI__*/null"   # lo stesso di src/pagina.py
# Le città mostrate agli agenti (i conti deposito no): stesso formato della config dell'app interna
CFG = {"zone": {"RAVENNA": "Ravenna", "ORISTANO": "Oristano", "SAVONA": "Savona"}, "zona_raggruppata": None}

st.set_page_config(page_title="Disponibilità magazzino agenti", page_icon="📦", layout="wide")
st.markdown("""<style>
  #MainMenu, footer, header[data-testid="stHeader"] { visibility: hidden; height: 0; }
  .block-container { padding: 0.6rem 0.5rem 0 !important; max-width: 1180px; }
  .stApp { background: #f6f4f2; }
  @media (prefers-color-scheme: dark) { .stApp { background: #161211; } }
  /* la pagina occupa lo schermo e scorre al suo interno: un solo scorrimento, anche da telefono */
  iframe { height: calc(100dvh - 1.2rem) !important; }
</style>""", unsafe_allow_html=True)


def segreto(nome):
    try:
        return st.secrets.get(nome)
    except Exception:  # nessun file di secrets (in locale)
        return None


password = segreto("password_agenti")
if password and not st.session_state.get("entrato"):
    st.markdown("### Disponibilità magazzino agenti")
    with st.form("accesso"):
        scritta = st.text_input("Password", type="password")
        if st.form_submit_button("Entra"):
            if hmac.compare_digest(scritta.encode(), str(password).encode()):
                st.session_state.entrato = True
                st.rerun()
            st.error("Password errata.")
    st.stop()


@st.cache_data(ttl=60, show_spinner=False)   # al più un minuto di ritardo sui dati nuovi
def da_github(percorso, repo, token):
    richiesta = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/contents/{percorso}?ref=master",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github.raw+json"})
    with urllib.request.urlopen(richiesta, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def leggi(percorso):
    """Il file JSON: dal repo privato su GitHub (app pubblica) o dalla cartella del progetto."""
    token, repo = segreto("github_token"), segreto("repo_dati")
    if token and repo:
        return da_github(percorso, repo, token)
    file = RADICE / percorso
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else None


try:
    dati, file_pct = leggi(DATI_JSON), leggi(PERCENTUALI_JSON) or {}
except Exception:
    st.error("Dati non raggiungibili in questo momento. Riprova tra qualche minuto.")
    st.stop()
if not dati:
    st.error("Nessun dato disponibile al momento.")
    st.stop()

pagina = dati_agenti(dati, percentuali_da(file_pct), CFG, eccezioni=eccezioni_da(file_pct),
                     ripartizione=ripartizione_da(file_pct), nascosti=nascosti_da(file_pct),
                     non_vendita=non_vendita_da(file_pct))
try:   # senza contatti la pagina funziona lo stesso
    pagina["contatti"] = (leggi(CONTATTI_JSON) or {}).get("contatti", [])
except Exception:
    pagina["contatti"] = []
modello = MODELLO.read_text(encoding="utf-8")
if LOGO.exists():  # logo incorporato: la pagina resta un unico file autonomo
    modello = modello.replace("__LOGO__", "data:image/png;base64," + base64.b64encode(LOGO.read_bytes()).decode())
js = json.dumps(pagina, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
# L'altezza vera la fissa il CSS sopra (tutto lo schermo); questa vale solo come ripiego
components.html(modello.replace(SEGNAPOSTO, js), height=900, scrolling=True)
