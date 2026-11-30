#!/usr/bin/env python3
"""Prepara GUION-DEMO mediante la API real, sin borrar datos ni simular estados.

Desde cualquier carpeta: python Proyecto/db/demo/preparar_demo.py
Requiere los catalogos cargados y backend, Bonita y SN levantados.
Puede repetirse con la misma --tanda para retomar. --verificar solo consulta.
"""
import argparse
import copy
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cargar_casos_demo as base

PROYECTO = Path(__file__).resolve().parents[2]
ZONA = timezone(timedelta(hours=-3))


def ahora():
    return datetime.now(ZONA).replace(tzinfo=None, microsecond=0)


def configuracion():
    datos = {}
    for linea in (PROYECTO / '.env').read_text(encoding='utf-8-sig').splitlines():
        if '=' in linea and not linea.lstrip().startswith('#'):
            clave, valor = linea.split('=', 1)
            datos[clave.strip()] = valor.strip().strip('"').strip("'")
    return datos


def casos():
    resultado = copy.deepcopy(base.CASOS)
    resultado.update({
        'M3': dict(titulo='Cobertura parcial: 6 de 10 botes', municipio='Lobos', gravedad='MEDIA',
                   zona='Barrio Norte', lote={'Botes de rescate': 10},
                   ofertas=[[('bomberos', 'Botes de rescate', 6)]], decision=None, ejecutar=False),
        'M6': dict(titulo='Pendiente de rechazo y reformulacion', municipio='City Bell', gravedad='MEDIA',
                   zona='Villa Elisa', lote={'Carpas': 50},
                   ofertas=[[('techo', 'Carpas', 50)]], decision=None, ejecutar=False),
        'M7a': dict(titulo='Concurrencia A: medicos', municipio='Quilmes', gravedad='MEDIA',
                    zona='Barrio Centro', lote={'Médicos': 6},
                    ofertas=[[('cruzroja', 'Médicos', 6)]], decision=None, ejecutar=False),
        'M7b': dict(titulo='Concurrencia B: medicos', municipio='Berisso', gravedad='MEDIA',
                    zona='Barrio Sur', lote={'Médicos': 6},
                    ofertas=[[('cruzroja', 'Médicos', 6)]], decision=None, ejecutar=False),
        'V': dict(titulo='Prueba de stock: intentar ofrecer 7 botes', municipio='La Plata', gravedad='BAJA',
                  zona='Zona de prueba de stock', lote={'Botes de rescate': 7},
                  ofertas=[], decision=None, ejecutar=False, abierta=True),
    })
    return resultado


class Preparacion:
    def __init__(self, args, cfg):
        self.args, self.cfg = args, cfg
        self.sesiones = {}
        self.recursos, self.ongs = {}, {}
        self.resumen = {}

    def sesion(self, usuario):
        # Se crean todas antes de iniciar los hilos: ninguna sesion se comparte
        # entre dos escenarios que se ejecutan simultaneamente.
        return base.Sesion(self.args.backend, usuario)

    def preflight(self):
        print('Comprobando usuarios, catalogos, Bonita y Sistema Nacional...', flush=True)
        for usuario in [*base.MUNICIPALES.values(), *set(base.COORDINADOR_DE.values()),
                        *(u for u, _ in base.ONGS.values()), 'auditor.nacional']:
            self.sesiones[usuario] = base.Sesion(self.args.backend, usuario)
        catalogos = self.sesiones[base.ONGS['techo'][0]]
        self.recursos = {r['nombre']: r['id'] for r in catalogos.pedir('GET', '/api/recursos')}
        ongs_locales = catalogos.pedir('GET', '/api/ongs')
        for ong in ongs_locales:
            for clave, (_, prefijo) in base.ONGS.items():
                if ong['razonSocial'].startswith(prefijo):
                    self.ongs[clave] = ong['id']
        requeridos = {r for c in casos().values() for r in c['lote']}
        if not requeridos <= self.recursos.keys() or set(self.ongs) != set(base.ONGS):
            raise base.ErrorApi('Falta el catalogo de demo. Carga db/seed/01-reset-y-seed.sql en una base vacia.')

        bonita = self.cfg.get('BONITA_BASE_URL', 'http://localhost:8080/bonita').replace(
            'host.docker.internal', 'localhost').rstrip('/')
        cliente = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        cuerpo = urllib.parse.urlencode({'username': 'auditor.nacional', 'password': base.PASSWORD,
                                        'redirect': 'false'}).encode()
        with cliente.open(bonita + '/loginservice', cuerpo, timeout=30) as respuesta:
            respuesta.read()
        consulta = urllib.parse.urlencode([('p', 0), ('c', 100), ('f', 'name=Sistema P1'),
                                          ('f', 'activationState=ENABLED')])
        with cliente.open(bonita + '/API/bpm/process?' + consulta, timeout=30) as respuesta:
            procesos = json.load(respuesta)
        if len(procesos) != 1:
            raise base.ErrorApi('Debe existir exactamente un Sistema P1 habilitado en Bonita.')
        with cliente.open(bonita + '/API/bpm/processParameter/' + str(procesos[0]['id']) + '/RUTA_ENV',
                          timeout=30) as respuesta:
            ruta = json.load(respuesta).get('value', '')
        if not ruta or Path(ruta).resolve() != (PROYECTO / '.env').resolve():
            raise base.ErrorApi('Configura RUTA_ENV en Bonita con ' + (PROYECTO / '.env').as_posix())

        nacional = self.cfg.get('NACIONAL_BASE_URL', '').rstrip('/')
        if not nacional:
            raise base.ErrorApi('Falta NACIONAL_BASE_URL en Proyecto/.env.')
        login = json.dumps({'username': self.cfg.get('NACIONAL_USERNAME', 'bonita'),
                            'password': self.cfg.get('NACIONAL_PASSWORD', '')}).encode()
        peticion = urllib.request.Request(nacional + '/login', data=login,
                                         headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(peticion, timeout=60) as respuesta:
            token = json.load(respuesta)['token']
        peticion = urllib.request.Request(nacional + '/ongs', headers={'Authorization': 'Bearer ' + token})
        with urllib.request.urlopen(peticion, timeout=30) as respuesta:
            ongs_sn = json.load(respuesta)
        if {o['codigo'] for o in ongs_locales} != {o['codigo'] for o in ongs_sn}:
            raise base.ErrorApi('Los codigos de las ONG locales no coinciden con los del Sistema Nacional.')
        peticion = urllib.request.Request(nacional + '/recursos', headers={'Authorization': 'Bearer ' + token})
        with urllib.request.urlopen(peticion, timeout=30) as respuesta:
            recursos_sn = {r['nombre']: r['id'] for r in json.load(respuesta)}
        if self.recursos != recursos_sn:
            raise base.ErrorApi('Los nombres o IDs de recursos locales y nacionales no coinciden.')
        ids = urllib.parse.urlencode([('ongIds', o['id']) for o in ongs_sn])
        peticion = urllib.request.Request(nacional + '/ongs/inventario?' + ids,
                                         headers={'Authorization': 'Bearer ' + token})
        with urllib.request.urlopen(peticion, timeout=30) as respuesta:
            inventario = json.load(respuesta)
        filas = [r for ong in inventario for r in ong['recursos']]
        if len(ongs_sn) != 5 or len(filas) != 19:
            raise base.ErrorApi('El SN no tiene las 5 ONG y los 19 items del seed de demo.')
        # Solo lecturas al SN: las ofertas y reservas siempre las gestiona Bonita.
        print(f'Preflight OK. SN: {nacional}, {len(filas)} items de inventario.', flush=True)

    def preparar(self, cid, c, cierre_comun=None):
        municipal = self.sesion(base.MUNICIPALES[c['municipio']])
        coord = self.sesion(base.COORDINADOR_DE[c['municipio']])
        descripcion = f"[demo {self.args.tanda} {cid}] {c['titulo']} en {c['zona']}"
        existentes = [e for e in municipal.pedir('GET', '/api/emergencias/mias')
                      if e['descripcion'] == descripcion]
        if len(existentes) > 1:
            raise base.ErrorApi(f'{cid}: hay emergencias duplicadas para esta tanda; revisalas antes de continuar.')
        if not existentes:
            if self.args.verificar:
                raise base.ErrorApi(f'{cid}: falta cargar el escenario.')
            em = municipal.pedir('POST', '/api/emergencias', {
                'nivelGravedad': c['gravedad'], 'zonaAfectada': c['zona'],
                'descripcion': descripcion, 'actividades': base.ACTIVIDADES})
            em = municipal.pedir('GET', f"/api/emergencias/{em['id']}")
        else:
            em = existentes[0]
        eid = em['id']
        if not em.get('loteId'):
            if self.args.verificar:
                raise base.ErrorApi(f'{cid}: emergencia {eid} sin lote.')
            inicio = ahora()
            cierre = inicio + timedelta(hours=48) if c.get('abierta') else (
                cierre_comun or inicio + timedelta(seconds=self.args.ventana))
            lote = coord.pedir('POST', f'/api/emergencias/{eid}/lotes', {
                'titulo': f"[{self.args.tanda} {cid}] {c['titulo']}",
                'fechaAperturaOfertas': inicio.isoformat(), 'fechaCierreOfertas': cierre.isoformat(),
                'items': [{'recursoId': self.recursos[r], 'cantidadRequerida': q} for r, q in c['lote'].items()]})
        else:
            lote = coord.pedir('GET', f"/api/lotes/{em['loteId']}")
        lid = lote['id']
        self.resumen[cid] = {'emergenciaId': eid, 'loteId': lid,
                             'municipio': c['municipio'], 'titulo': c['titulo']}
        self.completar(cid, c, em, lote, municipal, coord)
        base.log(cid, f"OK: emergencia {eid}, lote {lid}: {self.resumen[cid]['estado']}")

    def completar(self, cid, c, em, lote, municipal, coord):
        eid, lid = em['id'], lote['id']
        ruta = f'/api/emergencias/{eid}'
        self.resumen[cid]['estado'] = 'pendiente'
        if em.get('estadoLote') == 'FINALIZADO' and c.get('ejecutar'):
            self.resumen[cid]['estado'] = 'finalizada'
            return
        s_ongs = {o: self.sesion(base.ONGS[o][0]) for oferta in c['ofertas'] for o, _, _ in oferta}
        item_de = {i['recursoId']: i['id'] for i in lote['items']}
        for aportes in c['ofertas']:
            s = s_ongs[aportes[0][0]]
            ofertas = s.pedir('GET', f'/api/ofertas/mias?loteId={lid}')
            detalles = [{'itemLoteId': item_de[self.recursos[r]], 'ongId': self.ongs[o],
                         'cantidadOfrecida': q} for o, r, q in aportes]
            if len(ofertas) > 1 or any(o['estado'] == 'ELIMINADA' for o in ofertas):
                raise base.ErrorApi(f'{cid}: la oferta existente fue eliminada o hay ofertas duplicadas.')
            if ofertas:
                oferta = ofertas[0]
            else:
                if self.args.verificar or datetime.fromisoformat(lote['fechaCierreOfertas']) <= ahora():
                    raise base.ErrorApi(f'{cid}: faltan ofertas; si vencio la ventana, revisa el caso en Bonita.')
                oferta = s.pedir('POST', '/api/ofertas', {'loteId': lid,
                    'ongIds': sorted({self.ongs[o] for o, _, _ in aportes}), 'detalles': detalles})
            if c.get('editar_primera') and len(s.pedir('GET', f"/api/ofertas/{oferta['id']}/versiones")) < 3:
                if self.args.verificar or datetime.fromisoformat(lote['fechaCierreOfertas']) <= ahora():
                    raise base.ErrorApi(f'{cid}: falta el historial con dos ediciones.')
                s.pedir('PUT', f"/api/ofertas/{oferta['id']}", {'detalles': [
                    dict(d, cantidadOfrecida=max(1, d['cantidadOfrecida'] - 10)) for d in detalles]})
                s.pedir('PUT', f"/api/ofertas/{oferta['id']}", {'detalles': detalles})
        if c.get('abierta'):
            if datetime.fromisoformat(lote['fechaCierreOfertas']) <= ahora():
                raise base.ErrorApi(f'{cid}: vencio el lote para la prueba de stock; usa otra --tanda.')
            self.resumen[cid]['estado'] = 'convocatoria abierta para intentar ofrecer 7 botes'
            return
        if c.get('espera'):
            campo = 'sinRecursos' if c['espera'] == 'sin_recursos' else 'loteVencidoSinOfertas'
            self.esperar(cid, lambda: municipal.pedir('GET', ruta).get(campo))
            self.resumen[cid]['estado'] = c['espera']
            return
        recursos = self.esperar(cid, lambda: self.decision_lista(municipal.pedir('GET', ruta + '/recursos-aceptados')))
        decision = c['decision']
        if decision is None:
            if recursos['decision'] is not None or recursos['confirmada']:
                raise base.ErrorApi(f'{cid}: ya se tomo una decision; el guion necesita este caso pendiente.')
            cantidades = {r['nombre']: r['cantidad'] for r in recursos['recursos']}
            self.resumen[cid].update(estado='esperando decision municipal', cantidades=cantidades)
            if cid == 'M3' and cantidades.get('Botes de rescate') != 6:
                raise base.ErrorApi('M3: se esperaban exactamente 6 botes habilitados de 10.')
            if cid == 'M6' and cantidades.get('Carpas') != 50:
                raise base.ErrorApi('M6: se esperaban 50 carpas habilitadas.')
            return
        aceptar = decision == 'aceptar'
        if recursos['decision'] is not None and recursos['decision'] != aceptar:
            raise base.ErrorApi(f'{cid}: la decision existente contradice el escenario.')
        if not recursos['confirmada']:
            if self.args.verificar:
                raise base.ErrorApi(f'{cid}: falta confirmar la decision municipal.')
            municipal.pedir('POST', ruta + '/decision-municipal', {'loteId': lid, 'aceptar': aceptar})
            self.esperar(cid, lambda: municipal.pedir('GET', ruta + '/recursos-aceptados')['confirmada'])
        if not aceptar:
            self.esperar(cid, lambda: municipal.pedir('GET', ruta).get('requiereActualizacion'))
            self.resumen[cid]['estado'] = 'rechazada'
            return
        if not c['ejecutar']:
            despliegues = self.esperar(cid, lambda: self.despliegues(s_ongs, eid))
            if any(a['finalizada'] for _, d in despliegues.values() for a in d['actividades']):
                raise base.ErrorApi(f'{cid}: se avanzaron actividades que deben quedar pendientes.')
            self.resumen[cid]['estado'] = 'en monitoreo, actividades pendientes'
            return
        adjudicadas = self.esperar(cid, lambda: self.despliegues(s_ongs, eid))
        for s, despliegue in adjudicadas.values():
            for actividad in despliegue['actividades']:
                if not actividad['finalizada']:
                    if self.args.verificar:
                        raise base.ErrorApi(f'{cid}: actividades pendientes.')
                    s.pedir('POST', f"/api/ofertas/{despliegue['ofertaId']}/actividades/{actividad['actividadId']}/finalizacion")
        if self.args.verificar:
            raise base.ErrorApi(f'{cid}: el despliegue todavia no esta finalizado.')
        limite = time.monotonic() + 180
        while True:
            try:
                coord.pedir('POST', ruta + '/despliegue/validacion', {
                    'descripcionCierre': f'Despliegue de demo {cid} completado y verificado por el coordinador.'})
                break
            except base.ErrorApi as error:
                if not any(codigo in str(error) for codigo in ['-> 409 ', '-> 502 ']) or time.monotonic() >= limite:
                    raise
                time.sleep(3)
        self.esperar(cid, lambda: coord.pedir('GET', ruta + '/despliegue/cierre').get('finalizada'))
        self.resumen[cid]['estado'] = 'finalizada'

    @staticmethod
    def decision_lista(resultado):
        return resultado if resultado['puedeDecidir'] or resultado['confirmada'] else None

    @staticmethod
    def despliegues(sesiones, eid):
        encontrados = {}
        for s in sesiones.values():
            for d in s.pedir('GET', '/api/despliegues/mios'):
                if d['emergenciaId'] == eid:
                    encontrados[d['ofertaId']] = (s, d)
        return encontrados

    def esperar(self, cid, condicion):
        if self.args.verificar:
            valor = condicion()
            if not valor:
                raise base.ErrorApi(f'{cid}: el escenario aun no esta en el estado esperado.')
            return valor
        return base.esperar(cid, condicion, self.args.ventana + 300)

    def ejecutar(self):
        self.preflight()
        catalogo = casos()
        # F6 debe liberar sus 2 medicos antes de preparar la competencia por 8.
        tandas = [['F1', 'F2', 'F3'], ['F4', 'F5', 'F6'],
                  ['X1', 'X2', 'X3'], ['X4', 'M3', 'M6'], ['V'], ['M7a', 'M7b']]
        for tanda in tandas:
            cierre = ahora() + timedelta(seconds=self.args.ventana)
            with ThreadPoolExecutor(max_workers=3) as pool:
                futuros = [pool.submit(self.preparar, cid, catalogo[cid], cierre) for cid in tanda]
                errores = []
                for cid, futuro in zip(tanda, futuros):
                    try:
                        futuro.result()
                    except Exception as error:
                        errores.append(f'{cid}: {error}')
                if errores:
                    raise base.ErrorApi('\n'.join(errores))
        medicos = sorted(self.resumen[c]['cantidades'].get('Médicos', 0) for c in ['M7a', 'M7b'])
        if medicos != [2, 6]:
            raise base.ErrorApi(f'Concurrencia: se esperaban 2 y 6 medicos; se obtuvieron {medicos}. Revisa las reservas anteriores del SN.')
        auditor = self.sesiones['auditor.nacional']
        for endpoint in ['ongs/ofertas', 'etapas/tiempos', 'etapas/ranking',
                         'tiempos/validacion-nacional', 'tiempos/emergencias-finalizadas',
                         'emergencias/seguimiento', 'recursos/necesidad']:
            datos = auditor.pedir('GET', '/api/dashboard/' + endpoint)
            if not datos or isinstance(datos, dict) and not datos.get('cantidad'):
                raise base.ErrorApi('Dashboard sin datos: ' + endpoint)
        print('Verificacion OK: seis casos finalizados, bifurcaciones, concurrencia 6/2 y dashboard con datos.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backend')
    parser.add_argument('--ventana', type=int, default=90, help='Segundos por ventana (minimo 60)')
    parser.add_argument('--tanda', default=ahora().strftime('%Y%m%d'))
    parser.add_argument('--verificar', action='store_true', help='Solo consultas; no crea ni avanza casos')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_-]+', args.tanda):
        parser.error('--tanda admite solo letras, numeros, guion y guion bajo')
    if args.ventana < 60:
        parser.error('--ventana debe ser de al menos 60 segundos')
    cfg = configuracion()
    args.backend = args.backend or 'http://localhost:' + cfg.get('BACKEND_PORT', '8081')
    preparacion = Preparacion(args, cfg)
    try:
        preparacion.ejecutar()
        return 0
    except (base.ErrorApi, OSError, ValueError, KeyError) as error:
        print(f'Preparacion incompleta: {error}', file=sys.stderr)
        print('Corregi la causa y repeti el mismo comando y --tanda para retomar.', file=sys.stderr)
        return 1
    finally:
        if preparacion.resumen:
            destino = PROYECTO / 'db/demo' / f'.preparacion-{args.tanda}.json'
            destino.write_text(json.dumps(preparacion.resumen, ensure_ascii=False, indent=2), encoding='utf-8')
            print('Resumen de los casos: ' + str(destino), flush=True)


if __name__ == '__main__':
    bloqueo = PROYECTO / 'db/demo/.preparacion.lock'
    try:
        descriptor = os.open(bloqueo, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        sys.exit('Ya hay una preparacion en curso. Si fue interrumpida, elimina db/demo/.preparacion.lock.')
    try:
        os.close(descriptor)
        sys.exit(main())
    finally:
        bloqueo.unlink(missing_ok=True)
