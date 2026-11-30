#!/usr/bin/env python3
"""
Carga casos de demo recorriendo el proceso REAL (app local -> Bonita -> conector -> Sistema Nacional).

No inserta nada en la base ni habla con Bonita ni con el SN: llama a la API de la app local con la sesión de
cada rol (igual que la pantalla), así que Bonita y el SN procesan los casos como en vivo y el dashboard
queda con tiempos reales. Solo usa la librería estándar (no hace falta pip install).

Requisitos antes de correrlo:
  1. Seeds cargados: db/seed/01-reset-y-seed.sql (local) y el del Sistema Nacional (SEED_VERSION).
  2. Bonita con la organización RescueSync activa, el proceso desplegado y el conector rescuesync-nacional.
  3. Backend local levantado (--backend, por defecto http://localhost:8081) con el SN accesible desde Bonita.

Uso:
  python db/demo/cargar_casos_demo.py                 # todos los casos, 3 en paralelo
  python db/demo/cargar_casos_demo.py --listar        # lista los casos y no hace nada
  python db/demo/cargar_casos_demo.py --solo F1 F3    # solo esos casos
  python db/demo/cargar_casos_demo.py --paralelo 1 --ventana 90

Los casos F* terminan el proceso completo (alimentan el dashboard). Los X* dejan casos en estados
intermedios o en caminos alternativos (seguimiento, rechazo, sin recursos). Los D* dejan los casos pre-armados de la
demo (3, 6, 7a y 7b) esperando la decision del municipio. En la corrida completa se ejecutan al final, despues
de F* y X*, y todos juntos (tambien se pueden pedir solos: --solo D3 D6 D7A D7B).
"""
import argparse
import http.cookiejar
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

PASSWORD = "bpm"

MUNICIPALES = {"La Plata": "operador.laplata", "City Bell": "operador.citybell", "Berisso": "operador.berisso",
               "Lobos": "operador.lobos", "Quilmes": "operador.quilmes"}
COORDINADOR_DE = {"La Plata": "coord.norte", "City Bell": "coord.norte", "Berisso": "coord.sur",
                  "Lobos": "coord.region3", "Quilmes": "coord.region4"}
# clave corta -> (usuario de Bonita, texto con el que empieza la razón social)
ONGS = {"cruzroja": ("ong.cruzroja", "Cruz Roja"), "caritas": ("ong.caritas", "Cáritas"),
        "bomberos": ("ong.bomberos.1", "Bomberos"), "banco": ("ong.bancoalimentos.1", "Fundación Banco"),
        "techo": ("ong.techo.1", "Techo")}

ACTIVIDADES = [
    {"nombre": "Traslado de recursos", "descripcion": "Llevar lo comprometido a la zona afectada"},
    {"nombre": "Distribución", "descripcion": "Entrega a las familias alcanzadas"},
]

# Cada oferta: lista de aportes (ong, recurso, cantidad). La primera ONG de la lista es la que la registra.
CASOS = {
    "F1": dict(titulo="Asistencia alimentaria", descripcion="Anegamiento por desborde del arroyo; familias aisladas sin acceso a alimentos ni agua potable.", municipio="La Plata", gravedad="ALTA", zona="Altos de San Lorenzo",
               lote={"Raciones de alimento": 100, "Agua potable": 1000},
               ofertas=[[("banco", "Raciones de alimento", 100), ("banco", "Agua potable", 1000)]],
               editar_primera=True, decision="aceptar", ejecutar=True),
    "F2": dict(titulo="Refuerzo de atención médica", descripcion="Temporal con heridos leves y el centro de salud de la zona desbordado.", municipio="City Bell", gravedad="MEDIA", zona="Gonnet",
               lote={"Paramédicos": 8},
               ofertas=[[("cruzroja", "Paramédicos", 6), ("bomberos", "Paramédicos", 2)]],
               decision="aceptar", ejecutar=True),
    "F3": dict(titulo="Abrigo para familias evacuadas", descripcion="Crecida del río; familias evacuadas pasan la noche a la intemperie con bajas temperaturas.", municipio="Berisso", gravedad="CRITICA", zona="Isla Paulino",
               lote={"Frazadas": 100, "Carpas": 20},
               ofertas=[[("techo", "Frazadas", 100), ("techo", "Carpas", 20)]],
               decision="aceptar", ejecutar=True),
    "F4": dict(titulo="Asistencia alimentaria e higiene", descripcion="Caminos rurales inundados; parajes incomunicados sin provisiones ni elementos de higiene.", municipio="Lobos", gravedad="BAJA", zona="Zona Rural",
               lote={"Raciones de alimento": 80, "Kits de higiene": 100},
               ofertas=[[("caritas", "Raciones de alimento", 80), ("caritas", "Kits de higiene", 100)]],
               decision="aceptar", ejecutar=True),
    "F5": dict(titulo="Drenaje y energía de emergencia", descripcion="Inundación costera con sótanos anegados y corte de energía eléctrica en el barrio.", municipio="Quilmes", gravedad="ALTA", zona="Costanera",
               lote={"Bombas de agua": 3, "Generadores eléctricos": 1},
               ofertas=[[("bomberos", "Bombas de agua", 2), ("bomberos", "Generadores eléctricos", 1),
                         ("techo", "Bombas de agua", 1)]],
               decision="aceptar", ejecutar=True),
    "F6": dict(titulo="Atención sanitaria y salubridad", descripcion="Anegamiento con riesgo sanitario; se necesita atención médica y kits de higiene para los vecinos.", municipio="La Plata", gravedad="MEDIA", zona="Tolosa",
               lote={"Kits de higiene": 50, "Médicos": 2},
               ofertas=[[("cruzroja", "Kits de higiene", 50), ("cruzroja", "Médicos", 2)]],
               decision="aceptar", ejecutar=True),
    # Caminos alternativos y estados intermedios
    "X1": dict(titulo="Frazadas para evacuados", descripcion="Evacuación de familias por el desborde del canal; faltan frazadas en el centro de evacuación.", municipio="Berisso", gravedad="ALTA", zona="Barrio Obrero",
               lote={"Frazadas": 50},
               ofertas=[[("techo", "Frazadas", 50)]], decision="aceptar", ejecutar=False),
    "X2": dict(titulo="Carpas para refugio temporal", descripcion="Vientos fuertes dejaron viviendas sin techo; se necesita refugio temporal para las familias.", municipio="Lobos", gravedad="MEDIA", zona="Barrio Sur",
               lote={"Carpas": 30},
               ofertas=[[("techo", "Carpas", 30)]], decision="rechazar", ejecutar=False),
    "X3": dict(titulo="Kits de higiene para evacuados", descripcion="Inundación en Bernal Oeste; familias evacuadas sin elementos de higiene personal.", municipio="Quilmes", gravedad="BAJA", zona="Bernal Oeste",
               lote={"Kits de higiene": 50},
               ofertas=[[("techo", "Kits de higiene", 50)]], decision=None, ejecutar=False, espera="sin_recursos"),
    "X4": dict(titulo="Asistencia alimentaria", descripcion="Corte prolongado de servicios en Barrio Parque; familias que necesitan alimentos hasta que se normalice la zona.", municipio="City Bell", gravedad="BAJA", zona="Barrio Parque",
               lote={"Raciones de alimento": 30},
               ofertas=[], decision=None, ejecutar=False, espera="sin_ofertas"),
    # Casos pre-armados para la parte 2 de la demo (GUION-DEMO.md, seccion 5): se detienen con las ofertas ya
    # validadas por el SN, esperando la decision del municipio (nadie acepta ni rechaza).
    # D3 = caso 3 (cobertura parcial), D6 = caso 6 (rechazo), D7A y D7B = caso 7 (concurrencia por los medicos).
    # Correr D7A y D7B juntos (--paralelo 2 o mas) para que cierren al mismo tiempo.
    "D3": dict(titulo="Evacuación Barrio Norte", descripcion="Desborde de laguna en Barrio Norte; familias aisladas que necesitan ser evacuadas con botes de rescate.", municipio="Lobos", gravedad="MEDIA", zona="Barrio Norte",
               lote={"Botes de rescate": 10},
               ofertas=[[("bomberos", "Botes de rescate", 6)]], decision=None, ejecutar=False, espera="decision"),
    "D6": dict(titulo="Abrigo Villa Elisa", descripcion="Temporal que voló techos de viviendas en Villa Elisa; familias sin refugio.", municipio="City Bell", gravedad="MEDIA", zona="Villa Elisa",
               lote={"Carpas": 50},
               ofertas=[[("techo", "Carpas", 50)]], decision=None, ejecutar=False, espera="decision"),
    "D7A": dict(titulo="Refuerzo médico Barrio Centro", descripcion="Inundación con numerosos heridos en Barrio Centro; el hospital local necesita refuerzo de médicos.", municipio="Quilmes", gravedad="MEDIA", zona="Barrio Centro",
                lote={"Médicos": 6},
                ofertas=[[("cruzroja", "Médicos", 6)]], decision=None, ejecutar=False, espera="decision"),
    "D7B": dict(titulo="Refuerzo médico Barrio Sur", descripcion="Inundación con numerosos heridos en Barrio Sur; el hospital local necesita refuerzo de médicos.", municipio="Berisso", gravedad="MEDIA", zona="Barrio Sur",
                lote={"Médicos": 6},
                ofertas=[[("cruzroja", "Médicos", 6)]], decision=None, ejecutar=False, espera="decision"),
}

imprimir = threading.Lock()


def log(caso, msg):
    with imprimir:
        print(f"[{datetime.now():%H:%M:%S}] {caso:<3} {msg}", flush=True)


class ErrorApi(Exception):
    pass


class Sesion:
    """Cliente HTTP con cookies (JSESSIONID de la app local), una por usuario."""

    def __init__(self, backend, usuario):
        self.backend = backend.rstrip("/")
        self.usuario = usuario
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.datos = self.pedir("POST", "/api/auth/login", {"username": usuario, "password": PASSWORD})

    def pedir(self, metodo, ruta, cuerpo=None, ok_vacio=True):
        datos = None if cuerpo is None else json.dumps(cuerpo).encode()
        req = urllib.request.Request(self.backend + ruta, data=datos, method=metodo,
                                     headers={"Content-Type": "application/json", "Accept": "application/json"})
        try:
            with self.opener.open(req, timeout=60) as resp:
                texto = resp.read().decode()
                return json.loads(texto) if texto else None
        except urllib.error.HTTPError as e:
            raise ErrorApi(f"{metodo} {ruta} -> {e.code} {e.read().decode()[:300]}") from None
        except urllib.error.URLError as e:
            raise ErrorApi(f"{metodo} {ruta} -> sin conexión ({e.reason})") from None


def esperar(descripcion, condicion, timeout, paso=3):
    """Repite condicion() hasta que devuelva algo verdadero; lo devuelve. Falla al vencer el timeout."""
    limite = time.time() + timeout
    while time.time() < limite:
        valor = condicion()
        if valor:
            return valor
        time.sleep(paso)
    raise ErrorApi(f"Timeout esperando: {descripcion} ({timeout}s)")


class Contexto:
    def __init__(self, backend, ventana):
        self.backend = backend
        self.ventana = ventana
        self._lock = threading.Lock()
        self._catalogos = None

    def catalogos(self):
        with self._lock:
            if self._catalogos is None:
                s = Sesion(self.backend, ONGS["techo"][0])
                recursos = {r["nombre"]: r["id"] for r in s.pedir("GET", "/api/recursos")}
                ongs = {}
                for o in s.pedir("GET", "/api/ongs"):
                    for clave, (_, prefijo) in ONGS.items():
                        if o["razonSocial"].startswith(prefijo):
                            ongs[clave] = o["id"]
                self._catalogos = (recursos, ongs)
            return self._catalogos


def correr_caso(ctx, cid, c):
    recursos, ongs = ctx.catalogos()
    municipal = Sesion(ctx.backend, MUNICIPALES[c["municipio"]])
    coord = Sesion(ctx.backend, COORDINADOR_DE[c["municipio"]])

    # 1) Alta de emergencia (inicia el caso en Bonita)
    em = municipal.pedir("POST", "/api/emergencias", {
        "nivelGravedad": c["gravedad"], "zonaAfectada": c["zona"],
        "descripcion": f"[demo {cid}] {c['descripcion']}", "actividades": ACTIVIDADES})
    eid = em["id"]
    log(cid, f"emergencia {eid} registrada ({c['municipio']}, {c['gravedad']}), caso Bonita {em.get('bonitaCaseId')}")

    # 2) Lote y ventana de ofertas
    ahora = datetime.now().replace(microsecond=0)
    cierre = ahora + timedelta(seconds=ctx.ventana)
    lote = coord.pedir("POST", f"/api/emergencias/{eid}/lotes", {
        "titulo": f"[{cid}] {c['titulo']}",
        "fechaAperturaOfertas": ahora.isoformat(), "fechaCierreOfertas": cierre.isoformat(),
        "items": [{"recursoId": recursos[n], "cantidadRequerida": q} for n, q in c["lote"].items()]})
    lid = lote["id"]
    item_de = {i["recursoId"]: i["id"] for i in lote["items"]}
    log(cid, f"lote {lid} publicado; la ventana cierra a las {cierre:%H:%M:%S}")
    time.sleep(4)  # que el evento "Apertura de convocatoria" de Bonita avance

    # 3) Ofertas (una por cada lista de aportes)
    sesiones_ong = {}
    for aportes in c["ofertas"]:
        participantes = []
        for ong, _, _ in aportes:
            if ong not in participantes:
                participantes.append(ong)
        s = sesiones_ong.setdefault(participantes[0], Sesion(ctx.backend, ONGS[participantes[0]][0]))
        for p in participantes:
            sesiones_ong.setdefault(p, Sesion(ctx.backend, ONGS[p][0]))
        detalles = [{"itemLoteId": item_de[recursos[r]], "ongId": ongs[o], "cantidadOfrecida": q}
                    for o, r, q in aportes]
        oferta = s.pedir("POST", "/api/ofertas", {"loteId": lid, "ongIds": [ongs[p] for p in participantes],
                                                  "detalles": detalles})
        log(cid, f"oferta {oferta['id']} registrada por {s.usuario} ({len(participantes)} ONG)")
        if c.get("editar_primera"):
            # Versionado: se baja un poco la cantidad dentro de la ventana y queda la versión 2
            editados = [dict(d, cantidadOfrecida=max(1, d["cantidadOfrecida"] - 10)) for d in detalles]
            s.pedir("PUT", f"/api/ofertas/{oferta['id']}", {"detalles": editados})
            editados = [dict(d) for d in detalles]
            s.pedir("PUT", f"/api/ofertas/{oferta['id']}", {"detalles": editados})
            log(cid, f"oferta {oferta['id']} editada dos veces (historial con 3 versiones)")

    # 4) Vence la ventana -> Bonita pide las ofertas, valida en el SN y devuelve el control
    restante = max(0, (cierre - datetime.now()).total_seconds())
    log(cid, f"esperando el vencimiento de la ventana ({restante:.0f}s) y la validación en el SN")
    time.sleep(restante + 2)

    espera = c.get("espera")
    if espera == "sin_ofertas":
        time.sleep(20)
        log(cid, "ventana vencida sin ofertas: en Bonita el caso debe haber vuelto a 'Desglosar en Lotes'")
        return "sin ofertas (volvió a Desglosar)"
    if espera == "sin_recursos":
        esperar("camino sin recursos",
                lambda: municipal.pedir("GET", f"/api/emergencias/{eid}").get("sinRecursos"), 240)
        log(cid, "el SN no habilitó nada: lote cancelado y emergencia marcada para volver a registrarla")
        return "sin recursos (lote cancelado)"

    esperar("recursos habilitados por el SN",
            lambda: municipal.pedir("GET", f"/api/emergencias/{eid}/recursos-aceptados").get("puedeDecidir"), 240)
    log(cid, "el SN habilitó recursos; el municipio puede decidir")
    if espera == "decision":
        return "esperando la decisión del municipio"

    # 5) Decisión municipal
    if c["decision"] == "rechazar":
        municipal.pedir("POST", f"/api/emergencias/{eid}/decision-municipal", {"loteId": lid, "aceptar": False})
        log(cid, "el municipio rechazó el conjunto")
        return "rechazado por el municipio"
    municipal.pedir("POST", f"/api/emergencias/{eid}/decision-municipal", {"loteId": lid, "aceptar": True})
    log(cid, "el municipio aceptó; Bonita compromete los recursos en el SN")

    # 6) Ejecución: las ONG marcan sus actividades
    ong_ref = next(iter(sesiones_ong.values()))

    def despliegues():
        todos = {}
        for s in sesiones_ong.values():
            for d in s.pedir("GET", "/api/despliegues/mios") or []:
                if d["emergenciaId"] == eid:
                    todos[d["ofertaId"]] = (s, d)
        return todos or None

    adjudicadas = esperar("compromiso de recursos (Monitorear despliegue)", despliegues, 240)
    log(cid, f"adjudicadas: ofertas {sorted(adjudicadas)}; comienza la ejecución")
    if not c["ejecutar"]:
        return "en monitoreo (actividades pendientes)"
    for oferta_id, (s, d) in adjudicadas.items():
        for a in d["actividades"]:
            if not a["finalizada"]:
                s.pedir("POST", f"/api/ofertas/{oferta_id}/actividades/{a['actividadId']}/finalizacion")
        log(cid, f"oferta {oferta_id}: todas las actividades marcadas")

    # 7) Validación manual del cierre por el coordinador y liberación en el SN
    def cierre_listo():
        estado = coord.pedir("GET", f"/api/emergencias/{eid}/despliegue/cierre")
        return estado if estado["actividadesPendientes"] == 0 and estado["adjudicada"] else None

    esperar("monitoreo completo", cierre_listo, 120)
    limite = time.time() + 120
    while True:
        try:
            coord.pedir("POST", f"/api/emergencias/{eid}/despliegue/validacion",
                        {"descripcionCierre": f"Despliegue de la demo {cid} completado y verificado por el coordinador."})
            break
        except ErrorApi as e:  # la tarea de Bonita puede tardar unos segundos en estar lista
            if time.time() > limite:
                raise
            log(cid, f"la validación todavía no está lista, reintento ({str(e)[:80]})")
            time.sleep(4)
    log(cid, "cierre validado; Bonita libera los recursos en el SN")
    esperar("finalización del despliegue",
            lambda: coord.pedir("GET", f"/api/emergencias/{eid}/despliegue/cierre").get("finalizada"), 240)
    log(cid, "FINALIZADA")
    return "finalizada"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--backend", default="http://localhost:8081", help="URL del backend local")
    p.add_argument("--ventana", type=int, default=75, help="segundos que dura la ventana de ofertas de cada lote")
    p.add_argument("--paralelo", type=int, default=3, help="casos que corren a la vez")
    p.add_argument("--solo", nargs="+", metavar="ID", help="correr solo estos casos (ej. F1 X3)")
    p.add_argument("--listar", action="store_true", help="listar los casos y salir")
    a = p.parse_args()

    if a.listar:
        for cid, c in CASOS.items():
            print(f"{cid}  {c['titulo']:<36} {c['municipio']:<10} {c['gravedad']:<8} lote={c['lote']}")
        return 0
    elegidos = a.solo or list(CASOS)
    faltan = [c for c in elegidos if c not in CASOS]
    if faltan:
        print(f"Casos inexistentes: {faltan}. Usá --listar.")
        return 2

    ctx = Contexto(a.backend, a.ventana)
    try:
        ctx.catalogos()
    except ErrorApi as e:
        print(f"No pude conectarme / loguearme en {a.backend}: {e}")
        return 1

    resultados = {}

    def tarea(cid):
        try:
            resultados[cid] = correr_caso(ctx, cid, CASOS[cid])
        except Exception as e:  # noqa: BLE001 - se informa y se sigue con los demás
            resultados[cid] = f"ERROR: {e}"
            log(cid, f"ERROR: {e}")

    inicio = time.time()
    # Primero F* y X* (terminan y devuelven el stock); recien despues los D*, todos juntos: reservan stock
    # (medicos, carpas, botes) hasta que alguien decida, y 7a y 7b tienen que cerrar al mismo tiempo.
    primeros = [c for c in elegidos if not c.startswith("D")]
    pre_armados = [c for c in elegidos if c.startswith("D")]
    if primeros:
        with ThreadPoolExecutor(max_workers=max(1, a.paralelo)) as pool:
            list(pool.map(tarea, primeros))
    if pre_armados:
        with ThreadPoolExecutor(max_workers=len(pre_armados)) as pool:
            list(pool.map(tarea, pre_armados))

    print(f"\nResumen ({(time.time() - inicio) / 60:.1f} min):")
    for cid in elegidos:
        print(f"  {cid}  {CASOS[cid]['titulo']:<36} {resultados.get(cid)}")
    return 1 if any(str(v).startswith("ERROR") for v in resultados.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
