# Guion de la demo final (30 min): qué cargar en cada caso y quién hace qué

La demo tiene **dos partes**:
1. **Camino feliz completo (0:00 a 22:30):** un solo caso, en vivo, de principio a fin: alta, lote, ofertas, vencimiento,
   validación en el SN, aceptación, compromiso, ejecución, cierre y liberación.
2. **Bifurcaciones (22:30 a 29:00):** los caminos alternativos, sobre casos que se dejan preparados antes.

Cada integrante habla **en un solo bloque seguido**, sin alternar: Sofía, Facundo, Juan, Javier y Teo, en ese orden. Al final de
su bloque cada uno muestra su consulta del dashboard (mientras tanto el caso sigue su curso en Bonita, así que no corta el
camino feliz). El que maneja la pantalla hace los clics y el que habla le va diciendo qué hacer.

Preparación de bases, Bonita y script: ver `RescueSync - Preparar y reiniciar la demo.txt` del Escritorio y `CASOS-DEMO.md`.

Usuarios (clave `bpm`): municipal `operador.laplata|citybell|berisso|lobos|quilmes` · coordinador `coord.norte` (La Plata y
City Bell), `coord.sur` (Berisso), `coord.region3` (Lobos), `coord.region4` (Quilmes) · ONG `ong.cruzroja`, `ong.caritas`,
`ong.bomberos.1`, `ong.bancoalimentos.1`, `ong.techo.1` · auditor `auditor.nacional`.

Stock con el que se cuenta (igual en el local y en el SN): Cruz Roja (paramédicos 20, frazadas 200, kits 500, médicos 8),
Cáritas (raciones 1000, frazadas 150, agua 20000, kits 800), Bomberos (paramédicos 10, bombas 8, botes 6, generadores 5),
Banco de Alimentos (raciones 1500, agua 30000), Techo (frazadas 300, bombas 4, carpas 100, generadores 3, kits 200).
**Ojo:** después de correr el script, Techo tiene 50 frazadas comprometidas por X1 (le quedan 250 libres).

URL del SN: `https://sistema-nacional-api-wqib.onrender.com` (en `Proyecto/.env`, `NACIONAL_BASE_URL` tiene que apuntar ahí,
no a `localhost:8082`, salvo que el SN local esté levantado: si no, "Obtener ofertas" falla en el login al SN).

---

## 1. Cuadro del equipo

Maneja la pantalla (comparte y navega siguiendo al que habla): **______________**

La evaluación es individual: además de su bloque, cada uno tiene que poder responder sobre todo (BPMN, web, API cloud,
concurrencia, integración y base de datos).

| Orden | Integrante | Bloque | Tema fuerte para las preguntas |
|---|---|---|---|
| 1 | **Sofía Rodriguez** | Camino feliz, inicio: alta de la emergencia (municipio) y publicación del lote con su ventana (coordinador). Consulta "ONG por ofertas" | Formularios por rol, RBAC, notificaciones, timer de la ventana |
| 2 | **Facundo García Zárate** | Camino feliz, ofertas: individual con edición, consorcio, validación de stock, historial y auditoría. Consulta "Tiempos y ranking de etapas" | Ofertas parciales y conjuntas, versionado, base local |
| 3 | **Juan Glassman** | Camino feliz, Bonita y SN: vencimiento del timer, validación por niveles, aceptación municipal, compromiso y concurrencia. Consulta "Tiempo hasta la validación nacional" | Orquestación (solo Bonita llama al SN), conector, JWT, locking en PostgreSQL |
| 4 | **Javier Ballesteros** | Camino feliz, cierre: actividades, validación manual, liberación y "Fin Proyecto". Consulta "Seguimiento y duración de emergencias" | Despliegue y cierre, idempotencia, integración Bonita-backend, dashboard con Bonita |
| 5 | **Teo Barrena** | Bifurcaciones: cobertura parcial, reabrir, rechazo y reformulación, sin recursos. Consulta "Recursos por necesidad". Cierre de la demo | Compuertas del BPMN, caminos alternativos, lotes |

---

## 2. Minuto a minuto

| Min | Habla | Qué se hace | Qué se ve en Bonita |
|---|---|---|---|
| **Parte 1: camino feliz (caso 1)** | | | |
| 0:00 a 5:00 | **Sofía** | Alta de la emergencia y publicación del lote con ventana de **8 min**. Consulta "ONG por ofertas" | Nace el caso, "Registrar emergencia", "Desglosar en Lotes", empieza el timer "Ventana de recepción de ofertas" |
| 5:00 a 11:00 | **Facundo** | Oferta individual con edición, consorcio, error por stock, historial y auditoría. Consulta "Tiempos y ranking de etapas" | El caso espera en el timer |
| 11:00 a 17:30 | **Juan** | Vence el timer, validación en el SN por niveles, aceptación municipal, compromiso. Concurrencia (caso 7). Consulta "Tiempo hasta la validación nacional" | "Obtener ofertas", compuertas, "Validar en el Sistema Nacional", "Ver ofertas validadas", "Registrar compromiso y bloqueo", "Monitorear despliegue" |
| 17:30 a 22:30 | **Javier** | Las ONG marcan las actividades, validación manual del cierre, liberación, "Fin Proyecto". Consulta "Seguimiento y duración de emergencias" | Sale del bucle de "Monitorear despliegue", "Validar estado despliegue", "Informar finalización", "Fin Proyecto" |
| **Parte 2: bifurcaciones** | | | |
| 22:30 a 29:00 | **Teo** | Cobertura parcial (caso 3), reabrir (caso 5), rechazo y reformulación (caso 6), sin recursos (caso 4). Consulta "Recursos por necesidad" | Cada compuerta que se desvía del camino feliz |
| 29:00 a 30:00 | **Teo** | Cierre y preguntas | |

**Por qué la ventana es de 8 minutos:** Sofía publica cerca del minuto 3:00, así que cierra cerca del 11:00. La convocatoria queda
abierta todo el bloque de Facundo y vence justo cuando arranca Juan. La validación tarda ~1 minuto: Juan lo cubre explicando lo
que hace Bonita. Render tiene que estar despierto desde antes.

---

## 3. Parte 1: camino feliz, bloque por bloque

### Sofía: inicio del proceso (0:00 a 5:00)

| Paso | Usuario | Qué cargar / mostrar |
|---|---|---|
| Alta de la emergencia | `operador.laplata` | Gravedad **ALTA** · Zona **Barrio Los Hornos** · Descripción "Inundación por desborde del arroyo; 300 familias afectadas y calles cortadas." · Actividad 1 "Traslado de recursos" · Actividad 2 "Distribución". Mostrar en Bonita que nació el caso y pasó al Centro Coordinador |
| Publicación del lote | `coord.norte` | Mostrar la notificación de la emergencia nueva. Título "Inundación Los Hornos: respuesta inicial" · Apertura **ahora** · Cierre **ahora + 8 min** · Ítems: **Raciones de alimento 600** y **Paramédicos 25**. Mostrar el timer en Bonita |
| Consulta | `auditor.nacional` | **ONG por ofertas**: quién participó en más ofertas; una oferta conjunta cuenta para cada participante |

Qué decir: cada usuario tiene un solo rol y ve solo sus pantallas; el login es contra Bonita. La ventana de ofertas la maneja un
timer de Bonita, no la aplicación.

### Facundo: las ofertas (5:00 a 11:00)

| Paso | Usuario | Qué cargar / mostrar |
|---|---|---|
| Oferta individual | `ong.bancoalimentos.1` | Raciones **500**, después **editarla a 600**. Mostrar el stock de la ONG al ofertar |
| Oferta en consorcio | `ong.cruzroja` | ONG participantes Cruz Roja y Bomberos. Paramédicos: Cruz Roja **20** y Bomberos **10** (30 ofrecidos para 25 pedidos) |
| Validación de stock | `ong.bomberos.1` | Intentar ofrecer **7** botes en otro lote activo (tiene 6): da error |
| Historial y auditoría | `ong.bancoalimentos.1` y `auditor.nacional` | Historial de la oferta (CREACIÓN y EDICIÓN, con usuario y diferencias). El auditor ve todas las ofertas, también las eliminadas |
| Consulta | `auditor.nacional` | **Tiempos y ranking de etapas**: duración promedio de cada tarea de Bonita y cuál es el cuello de botella |

Qué decir: las ofertas viven **solo en la base local**; el SN no guarda borradores. Las ofertas se cargan **antes** de que venza
la ventana (cerca del minuto 11).

### Juan: Bonita y el Sistema Nacional (11:00 a 17:30)

| Paso | Usuario | Qué cargar / mostrar |
|---|---|---|
| Vencimiento del timer | Portal de Bonita | "Obtener ofertas" (el conector pide el consolidado a la app con un token de integración), "¿Tiene 1 o más ofertas?" por "Sí", "Enviar ofertas", "Token rechazado", "Validar en el Sistema Nacional" |
| Mientras valida | SN | Swagger del SN y el conector dentro de la tarea de servicio: la web nunca llama al SN, solo Bonita con la cuenta `bonita` |
| Resultado por niveles | SN | Cruz Roja (especialista en SALUD) recibe **20**; Bomberos (apoyo) recibe **5** de 10. Raciones: 600. Cobertura 100 % |
| Aceptación | `operador.laplata` | Recursos habilitados consolidados, sin separar por ONG. **Aceptar**: reserva definitiva en el SN y notificación "Ofertas aceptadas por el municipio" a las ONG |
| Concurrencia (caso 7) | SN | Reservas de 7a y 7b: una recibió **6** y la otra **2** de los 8 médicos. El SN bloquea de a un lote (locking) y el stock nunca se asigna dos veces |
| Consulta | `auditor.nacional` | **Tiempo hasta la validación nacional**: desde que arranca el caso hasta la primera validación en el SN |

### Javier: ejecución y cierre (17:30 a 22:30)

| Paso | Usuario | Qué cargar / mostrar |
|---|---|---|
| Actividades | `ong.bancoalimentos.1` y `ong.cruzroja` | "Mis despliegues": marcar las 2 actividades de cada oferta adjudicada (en un consorcio basta con que una ONG la marque). Bonita sale del bucle de "Monitorear despliegue" |
| Validación manual | `coord.norte` | "Mis lotes", filtro **Pendientes de validación**. Mostrar que el botón se deshabilita con el motivo en rojo si la descripción es corta. Descripción "Despliegue completado y verificado por el coordinador." · Validar |
| Liberación y fin | SN y Bonita | El conector libera los recursos en el SN; stock devuelto, oferta y lote FINALIZADOS, notificación de cierre y el caso en "Fin Proyecto" |
| Consulta | `auditor.nacional` | **Seguimiento de emergencias y duración de las finalizadas**: cruza la base local con Bonita |

---

## 4. Parte 2: bifurcaciones (Teo, 22:30 a 30:00)

Todo sobre casos preparados antes (sección 5). Teo arranca con una frase: "ahora mostramos qué pasa cuando el flujo se desvía".

| Bifurcación | Caso | Usuario | Qué hacer | Compuerta en Bonita |
|---|---|---|---|---|
| **Continuar con cobertura parcial** | 3 | `operador.lobos` | El SN habilitó **6 de 10** botes. Aceptar: el flujo sigue a la adjudicación con lo disponible | "¿Quedan ofertas con recursos?" por "Sí" con cobertura parcial |
| **Reabrir la convocatoria** | 5 (X4) | `coord.norte` | La emergencia dice "La ventana del lote anterior venció sin ofertas". **Republicar con los mismos ítems** (Raciones de alimento 30) | "¿Tiene 1 o más ofertas?" por "No", vuelve a "Desglosar" |
| **Rechazo municipal** | 6 | `operador.citybell` | **Rechazar**: se liberan las reservas en el SN y la emergencia queda "requiere actualización". Actualizarla | "¿Acepta oferta?" por "No", vuelve a "Registrar emergencia" |
| **Reformular los lotes** | 6 | `coord.norte` | Publicar un lote con **otras cantidades y recursos**: **Carpas 30 y Frazadas 100** | Vuelve a correr el timer |
| **Sin recursos** | 4 (X3) | `operador.quilmes` | Mostrar el lote CANCELADO y la notificación: Techo tiene el stock de kits pero no la certificación en SALUD | "¿Quedan ofertas con recursos?" por "No", vuelve a "Registrar emergencia" |
| Consulta | | `auditor.nacional` | **Recursos por necesidad**: qué se pidió más en los lotes y cuánto hay disponible | |

Qué decir: el proceso **no tiene un único menú** con las tres decisiones de la cátedra (reabrir, reformular, continuar parcial).
Cada una sale de una compuerta distinta del BPMN. Preparar la respuesta de por qué se diseñó así.

---

## 5. Casos pre-armados (se preparan 20 min antes)

Los casos 4 y 5 los deja el script (`X3` y `X4`); a mano se arman el 3, el 6 y el 7. Se crean todos a la vez, con ventana de
**3 minutos**. Poner `[demo]` al inicio de la descripción para distinguirlos.

| Caso | Municipio / coordinador | Gravedad y zona | Lote | Oferta | Estado en que se deja | Lo usa |
|---|---|---|---|---|---|---|
| **3. Cobertura parcial** | `operador.lobos` / `coord.region3` | MEDIA, "Barrio Norte" | "Evacuación Barrio Norte": **Botes de rescate 10** | `ong.bomberos.1`: botes **6** | Esperando la decisión municipal | Teo |
| **4. Sin recursos** | Script (`X3`): `operador.quilmes` / `coord.region4` | BAJA | **Kits de higiene 50** | `ong.techo.1`: kits **50** | Lote CANCELADO | Teo |
| **5. Sin ofertas** | Script (`X4`): `operador.citybell` / `coord.norte` | BAJA | **Raciones de alimento 30** | Ninguna | Volvió a "Desglosar" | Teo |
| **6. Rechazo** | `operador.citybell` / `coord.norte` | MEDIA, "Villa Elisa" | "Abrigo Villa Elisa": **Carpas 50** | `ong.techo.1`: carpas **50** | Esperando la decisión municipal | Teo |
| **7a y 7b. Concurrencia** | 7a `operador.quilmes` y 7b `operador.berisso` | MEDIA, "Barrio Centro" y "Barrio Sur" | En cada una: **Médicos 6** (cierran en el mismo minuto) | `ong.cruzroja`: médicos **6** en cada una (tiene 8) | Esperando la decisión municipal en las dos | Juan |

Si el script no dejó X3 o X4, armarlos a mano igual que los otros. Todas llevan 1 o 2 actividades.

**Orden para armarlos rápido:** abrir varias ventanas, dar de alta las 4 emergencias (3, 6, 7a y 7b), publicar los 4 lotes juntos
(cierre = ahora + 3 min) y cargar las ofertas antes de que venza la ventana. En 5 minutos todos quedan esperando la decisión.

---

## 6. Dashboard

Requiere los casos finalizados que carga `cargar_casos_demo.py` (F1 a F6). Dejar una ventana logueada como `auditor.nacional`.
Cada uno muestra su consulta al final de su bloque:

| Quién | Consulta |
|---|---|
| Sofía | ONG por ofertas |
| Facundo | Tiempos y ranking de etapas |
| Juan | Tiempo hasta la validación nacional |
| Javier | Seguimiento de emergencias y duración de las finalizadas |
| Teo | Recursos por necesidad |

Sobran para mostrar si hay tiempo: ONG por recursos asignados, municipios por emergencias, tiempo de decisión municipal, de compromiso y de monitoreo.

---

## 7. Extras de un minuto (si sobra tiempo o preguntan)

- **Permisos:** una ONG entrando al dashboard recibe 403; sin sesión, 401.
- **Edición fuera de plazo:** editar una oferta con la ventana cerrada da error.
- **Competencia por niveles:** lote de **Frazadas 450** con ofertas, en este orden, de Cruz Roja 200, Cáritas 150 y Techo **250**
  (no 300: X1 del script le dejó 50 comprometidas). Techo (especialista en ABRIGO) recibe 250; después gana la oferta más antigua
  entre las de apoyo: Cruz Roja 200 y la de Cáritas no se aprueba.
- **Token vencido:** con `JWT_EXPIRATION_MINUTES=1` en el SN, la compuerta "Token rechazado" va por "Sí" y se renueva el JWT solo.

---

## 8. Checklist de estado antes de empezar (T menos 5 min)

- [ ] `NACIONAL_BASE_URL` del `.env` apuntando al SN que esté levantado (Render), y Render despierto (`/actuator/health`).
- [ ] Proceso de Bonita importado desde `Modelado/rescueSync-V1.20.bos`, con las dos compuertas corregidas ("¿Tiene 1 o más ofertas?" que lee el JSON y "Token rechazado" que
      renueva solo con 401). Sin eso, un lote sin ofertas se va al SN y queda en bucle. **Después de importar el `.bos`,
      volver a poner `RUTA_ENV`** (Configurar > Parámetros) con la ruta al `.env` de la máquina que presenta: el `.bos` trae la
      de otra computadora y "Obtener ofertas" falla con "No se encontro el .env indicado en RUTA_ENV".
- [ ] Backend con el arreglo de "reabrir" (lote vencido sin ofertas): reconstruir el contenedor o reiniciar desde IntelliJ.
- [ ] Seeds verificados (local 19 filas y 54814; SN 5 ONG, 19 ítems, 54814).
- [ ] Bonita con RescueSync activa y proceso desplegado. Script ejecutado: el dashboard muestra datos y existen X3 y X4.
- [ ] Casos 3, 6, 7a y 7b esperando la decisión municipal.
- [ ] Una ventana de navegador por rol, ya logueadas, y una con el Portal de Bonita.
- [ ] Hora del sistema correcta (la apertura del lote no puede quedar antes del minuto actual).
- [ ] Plan B: capturas o video del camino feliz.

## 9. Si algo falla en vivo

| Síntoma | Qué hacer |
|---|---|
| "Obtener ofertas" queda en `failed` en Bonita | El conector no llegó al SN (login) o a la app. Revisar `NACIONAL_BASE_URL` y que el backend esté en el puerto del `.env`. Mientras, Juan muestra el caso 7 |
| El SN no responde | Render estaba dormido: abrir `/actuator/health` y esperar 2 a 3 minutos; mientras, mostrar los casos pre-armados |
| "No hay ofertas validadas" en el caso 1 | Revisar que las ofertas se hayan cargado dentro de la ventana y que el stock del SN no esté tomado por otro caso (reservas activas) |
| Se pasó la ventana del caso 1 sin ofertas | Es el camino "sin ofertas": republicar el lote con los mismos ítems y una ventana más larga |
| Al republicar dice "La emergencia ya tiene un lote que no está cancelado" | El backend no tiene el arreglo de "reabrir": reiniciarlo con el código nuevo |
