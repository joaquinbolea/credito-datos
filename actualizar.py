"""Guarda el cierre de cada rueda (data912) y la curva UST del Tesoro. Lo corre GitHub Actions; no necesita claves ni instalar nada.
datos/ust.json          {date, curve:[[años, %]], hist:{fecha: curve}}
datos/cierres_AAAA.json {fecha: {hora, q:{especie:[bid, ask, último, volumen]}}}"""
import datetime as D, json, os, re, sys, time, urllib.request

AQUI = os.environ.get("DATOS") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos")
ART = D.timezone(D.timedelta(hours=-3))
PLAZOS = {"1MONTH": 1/12, "2MONTH": 2/12, "3MONTH": .25, "4MONTH": 4/12, "6MONTH": .5, "1YEAR": 1, "2YEAR": 2, "3YEAR": 3,
          "5YEAR": 5, "7YEAR": 7, "10YEAR": 10, "20YEAR": 20, "30YEAR": 30}

def bajar(url):
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r:
                return r.read().decode("utf-8")
        except Exception as e:
            if i == 3: raise
            print("reintento:", url[:60], e); time.sleep(10 * (i + 1))

def leer(n):
    p = os.path.join(AQUI, n)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}

def grabar(n, x):
    os.makedirs(AQUI, exist_ok=True); p = os.path.join(AQUI, n)
    with open(p + ".tmp", "w", encoding="utf-8") as f: json.dump(x, f, separators=(",", ":"), sort_keys=True)
    os.replace(p + ".tmp", p)

def curvas(xml):
    out = {}
    for e in re.findall(r"<m:properties>(.*?)</m:properties>", xml, re.S):
        f = re.search(r"NEW_DATE[^>]*>(\d{4}-\d\d-\d\d)", e)
        c = [[round(a, 4), float(m[1])] for k, a in PLAZOS.items() if (m := re.search(r"<d:BC_" + k + r"\b[^>]*>([\d.]+)<", e))]
        if f and len(c) >= 10: out[f[1]] = c
    return out

def ust(hoy):
    x = leer("ust.json"); h = x.get("hist", {}); antes = json.dumps(h, sort_keys=True)
    for m in sorted({hoy.strftime("%Y%m"), (hoy.replace(day=1) - D.timedelta(1)).strftime("%Y%m")}):
        h.update(curvas(bajar("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
                              "?data=daily_treasury_yield_curve&field_tdr_date_value_month=" + m)))
    if not h: raise RuntimeError("el Tesoro no devolvió curvas")
    u = max(h)
    if json.dumps(h, sort_keys=True) != antes: grabar("ust.json", {"date": u, "curve": h[u], "hist": h})
    print("UST:", u, len(h), "días")

def cierres(ahora):
    if ahora.weekday() > 4 or ahora.hour < 15: print("fuera de horario: no guardo precios"); return
    q = {}
    for r in ("corp", "bonds"):
        for o in json.loads(bajar("https://data912.com/live/arg_" + r)):
            s = o.get("symbol") or ""; b, a, c, v = (o.get(k) or 0 for k in ("px_bid", "px_ask", "c", "v"))
            if s[-1:] in "DC" and len(s) >= 4 and ((b > 0 and a > 0) or v > 0): q[s] = [b, a, c, v]
    dos = lambda z: sum(1 for p in z.values() if p[0] > 0 and p[1] > 0)
    if dos(q) < 40: raise RuntimeError(f"sólo {dos(q)} especies con puntas: no guardo")
    dia = ahora.date().isoformat(); n = f"cierres_{ahora.year}.json"; H = leer(n)
    prev = {**leer(f"cierres_{ahora.year-1}.json"), **H}; ant = [d for d in prev if d < dia]
    if ant:   # feriado: el proveedor repite la rueda anterior
        p = prev[max(ant)]["q"]; com = [s for s in q if s in p and q[s][3] > 0]
        if com and sum(q[s][2:] == p[s][2:] for s in com) / len(com) > .9: print("precios iguales a la rueda anterior: feriado, no guardo"); return
    if dia in H and dos(q) < .8 * dos(H[dia]["q"]): print("menos puntas que la toma anterior: conservo la previa"); return
    H[dia] = {"hora": ahora.strftime("%H:%M"), "q": q}; grabar(n, H); print("cierre", dia, len(q), "especies,", dos(q), "con puntas")

if __name__ == "__main__":
    ahora = D.datetime.now(ART); mal = []
    for f, x in ((ust, ahora.date()), (cierres, ahora)):   # si una fuente falla, la otra se guarda igual
        try: f(x)
        except Exception as e: mal.append(f"{f.__name__}: {e}")
    if mal: print("ERROR", *mal, sep="\n"); sys.exit(1)       # en rojo: GitHub avisa por mail
