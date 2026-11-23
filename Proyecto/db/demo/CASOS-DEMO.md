# Casos de prueba y preparación de la demo (RescueSync, grupo 13)

Usuarios de Bonita (contraseña `bpm`): municipal `operador.laplata|citybell|berisso|lobos|quilmes`, coordinador
`coord.norte` (Región 1: La Plata y City Bell), `coord.sur` (Berisso), `coord.region3` (Lobos), `coord.region4`
(Quilmes); ONG `ong.cruzroja`, `ong.caritas`, `ong.bomberos.1`, `ong.bancoalimentos.1`, `ong.techo.1`; auditor
`auditor.nacional`.

## 1. Datos de soporte

Los dos seeds tienen que tener **el mismo inventario** (la app local valida el stock al ofertar; el SN, al validar).

| ONG | Niveles en el SN | Inventario |
|---|---|---|
| Cruz Roja | SALUD especialista, ABRIGO apoyo | paramédicos 20, frazadas 200, kits de higiene 500, médicos 8 |
| Cáritas | ALIMENTOS_Y_AGUA especialista, ABRIGO y SALUD apoyo | raciones 1000, frazadas 150, agua 20000, kits 800 |
| Bomberos | RESCATE_Y_EQUIPAMIENTO especialista, SALUD apoyo | paramédicos 10, bombas 8, botes 6, generadores 5 |
| Banco de Alimentos | ALIMENTOS_Y_AGUA especialista | raciones 1500, agua 30000 |
| Techo | ABRIGO especialista, RESCATE_Y_EQUIPAMIENTO apoyo | frazadas 300, bombas 4, carpas 100, generadores 3, **kits de higiene 200 (sin nivel SALUD)** |

Tres límites puestos a propósito: paramédicos (se arma consorcio), botes de rescate (solo Bomberos, 6: un lote de 10 queda
con cobertura parcial) y kits de Techo (tiene stock pero el SN no la habilita en SALUD: camino "sin recursos").

### Cargar el seed local (destructivo)

En PowerShell el `<` no funciona (y una tubería rompería las tildes), por eso se usa `cmd`:

```powershell
cmd /c "docker exec -i postgres_db psql -U postgres -d rescuesync < db\seed\01-reset-y-seed.sql"
```

Verificar (tiene que dar 19 filas y 54814 en total):

```powershell
docker exec -i postgres_db psql -U postgres -d rescuesync -c "select count(*), sum(cantidad_disponible) from inventario_ong;"
```

Después levantar el backend y **reiniciar la base de Bonita no hace falta**: las emergencias se crean desde la app.

### Cargar el seed del Sistema Nacional

El SN carga cada tabla solo si está vacía, así que para volver a cargarlo se usa la variable `SEED_VERSION`
(`ReinicioDatosDemo`): si su valor cambia respecto del último aplicado, borra **reservas, ofertas, inventarios y niveles**
y `DatosIniciales` los vuelve a cargar. No toca ONGs, recursos ni cuentas. Con el mismo valor no hace nada, así que
cuando Render duerme y reinicia el servicio no pisa una demo en curso.

**Render:** servicio `sistema-nacional-api` → Environment → *Add Environment Variable* → `SEED_VERSION` = `demo-1`
→ Save (Render redespliega solo). Para recargar de nuevo: `demo-2`, `demo-3`... Antes de esto el código nuevo tiene que
estar en la rama que despliega Render (`autoDeployTrigger: commit`).

**Local (docker):** `SEED_VERSION=demo-1` en el `.env` de `API-Nacional` y `docker compose up -d --build`.

### Probar que el seed del SN se aplicó

1. Logs del servicio (Render → Logs, o `docker compose logs backend`). Tienen que aparecer, en este orden:
   - `Seed: estado reiniciado para la versión 'demo-1' (reservas, ofertas, inventarios y niveles)`
   - `Seed: 19 ítems de inventario creados`
   - `Seed: 10 niveles de competencia creados`
   Si el valor ya estaba aplicado se ve `la versión 'demo-1' ya está aplicada, no se reinicia nada` (es lo esperado en
   cada reinicio posterior).
2. Pedir el inventario real (reemplazar la URL; la contraseña es la de la cuenta `bonita`). Tiene que dar 19 ítems en total
   y Techo con "Kits de higiene" 200:

```powershell
$sn = "https://sistema-nacional-api-wqib.onrender.com"
$token = (Invoke-RestMethod -Method Post "$sn/login" -ContentType "application/json" -Body '{"username":"bonita","password":"<BONITA_PASSWORD>"}').token
$h = @{ Authorization = "Bearer $token" }
$inv = Invoke-RestMethod "$sn/ongs/inventario?ongIds=1&ongIds=2&ongIds=3&ongIds=4&ongIds=5" -Headers $h
$inv | ForEach-Object { $_.razonSocial; $_.recursos | ForEach-Object { "   $($_.nombre): $($_.cantidadDisponible)" } }
```

3. Confirmar que no quedaron reservas viejas: `Invoke-RestMethod "$sn/reservas?emergenciaId=1&loteId=1" -Headers $h` tiene que
   devolver lista vacía (o 404/vacío si no hay nada).
4. Que local y SN coinciden: la suma del SN (`$inv.recursos.cantidadDisponible` sumado) tiene que dar 54814, igual que el SQL.

## 2. Casos de prueba manuales

Cada caso crea una emergencia nueva con un municipio y un lote con ventana corta (2 minutos alcanza). Para ahorrar tiempo
en vivo, dejar listos de antemano los casos que no necesitan esperar.

| # | Caso | Pasos | Resultado esperado |
|---|---|---|---|
| M1 | **Camino feliz** completo | Municipal registra emergencia con 2 actividades. Coordinador publica lote: raciones 600 + agua potable 5000, ventana 2 min. Banco de Alimentos ofrece 600 y 5000. Esperar el timer. Municipal acepta. Las ONG marcan las 2 actividades. Coordinador filtra "Pendientes de validación", escribe la descripción y valida. | Cobertura 100 %. Tras aceptar, las ONG reciben la notificación y la emergencia aparece en "Mis despliegues". Al validar: stock devuelto, oferta y lote FINALIZADOS, notificación de cierre, el caso termina en "Fin Proyecto". |
| M2 | **Consorcio y niveles** | Lote: paramédicos 25. Cruz Roja (la registra) ofrece 20 y Bomberos 10 en una sola oferta conjunta. | El SN prioriza al especialista: Cruz Roja 20, Bomberos 5 (de los 10 ofrecidos). El municipio ve 25 consolidados sin separar por ONG. |
| M3 | **Competencia entre ofertas** | Lote: frazadas 450. Registrar en este orden: Cruz Roja 200, Cáritas 150, Techo 300 (ofertas separadas). | Techo (especialista en ABRIGO) 300; después gana la oferta más antigua entre las de apoyo: Cruz Roja 150. La de Cáritas no se aprueba. **Si ya se corrió el script**, X1 dejó 50 frazadas de Techo comprometidas: ofrecer Techo 250 (resultado: Techo 250, Cruz Roja 200, Cáritas nada). |
| M4 | **Cobertura parcial** | Lote: botes de rescate 10. Bomberos ofrece 6. | El SN habilita 6 de 10 y el municipio puede decidir con lo disponible; muestra cantidad habilitada vs. requerida. Aceptar y cerrar el despliegue con lo adjudicado. |
| M5 | **Sin ofertas** | Lote: raciones 30, ninguna ONG ofrece. Esperar el timer. | La compuerta "¿Tiene 1 o más ofertas?" va por "No" y el caso vuelve a "Desglosar en Lotes Necesidades" del coordinador (relanzar la convocatoria). El lote local queda `ACTIVO` con la ventana vencida; el coordinador ve "La ventana del lote anterior venció sin ofertas" y, al publicar el nuevo (por ejemplo con los mismos ítems), el anterior pasa a `CANCELADO`. |
| M6 | **Sin recursos (sin certificación)** | Lote: kits de higiene 100. Techo ofrece 100 (su stock local alcanza). | El SN no habilita nada (Techo no tiene nivel SALUD). El conector informa "sin recursos": lote CANCELADO, notificación al municipio y a la ONG, la emergencia queda marcada para volver a registrarla y el caso vuelve a "Registrar emergencia". |
| M7 | **Rechazo municipal** | Lote: carpas 50, Techo ofrece 50. Con las ofertas validadas el municipio **rechaza**. | El conector libera las reservas en el SN (RECHAZAR), el stock no se descuenta, notificación al municipio, la emergencia se actualiza y reinicia la convocatoria. |
| M8 | **Versionado y auditoría** | Durante la ventana: una ONG edita su oferta dos veces y elimina otra. Auditor entra a "Ofertas de auditoría". | Historial con CREACION / EDICION / BAJA, usuario y diferencias; el auditor ve también las eliminadas. Fuera de la ventana, editar da error. |
| M9 | **Concurrencia entre emergencias** | Dos emergencias distintas con lote de médicos 6 y ventanas que cierran juntas. Cruz Roja (stock 8) ofrece 6 en las dos. | El SN bloquea de a un lote (locking): la primera validación recibe 6, la segunda solo 2 (parcial). El stock nunca se asigna dos veces. Se ve en `GET /reservas` del SN. |
| M10 | **Validaciones y permisos** | Ofrecer más que el stock (botes 7 > 6). Ofertar fuera de la ventana. Un ONG llamando a `/api/dashboard`. Validar el cierre con descripción corta o con actividades pendientes. | 400/409 con `{timestamp, status, error, mensaje, detalles}`, 403 por rol, 401 sin sesión; el botón de validar del cierre queda deshabilitado con el motivo en rojo. |
| M11 | **Token vencido (opcional)** | En Render, `JWT_EXPIRATION_MINUTES=1` y ejecutar un caso pasado ese minuto. | La compuerta "Token rechazado" va por "Sí", se ejecuta "Renovar Token JWT" y el envío se reintenta solo. Restaurar el valor (60) después. |
| M12 | **Orquestación** | Mostrar que el navegador/backend local nunca llaman al SN. En Bonita, ver el conector en las tareas de servicio; en el SN, los pedidos entran con la cuenta `bonita`. | Solo Bonita (rol SISTEMA_CLIENTE) invoca `/ofertas`, `/validaciones` y `/reservas/*`. |

Notas de cobertura para M4: el flujo del grupo no tiene el menú "reabrir / reformular / continuar parcial" del enunciado.
La cobertura parcial se resuelve en la validación del SN (asigna lo que hay) y el municipio decide sobre eso; sin ofertas,
el proceso reabre al coordinador; sin recursos, vuelve al municipio. Conviene decirlo explícitamente al presentar.

## 3. Casos base ya ejecutados (script)

Usar **este** script, no `db/seed/cargar-demo.py` (es una versión anterior). `db/demo/cargar_casos_demo.py` recorre el proceso real llamando a la API de la app local con la sesión de cada rol, así
que Bonita y el SN lo procesan como en vivo y el dashboard queda con tiempos y estados reales. Solo usa la librería estándar.

```powershell
python db/demo/cargar_casos_demo.py --listar
python db/demo/cargar_casos_demo.py --backend http://localhost:8081 --paralelo 3 --ventana 75
python db/demo/cargar_casos_demo.py --solo F1 F2      # solo algunos
```

| Caso | Qué deja |
|---|---|
| F1 a F6 | Seis emergencias **finalizadas** en cuatro regiones y con distintas gravedades, ONG y recursos (F1 además con oferta editada 2 veces, F2 y F5 con consorcio): alimentan las consultas de tiempos, ONG, recursos y municipios del dashboard. |
| X1 | Emergencia aceptada y en "Monitorear despliegue" sin actividades hechas (para el seguimiento y para mostrar cómo se marca el avance en vivo). |
| X2 | Rechazada por el municipio. |
| X3 | Camino "sin recursos" (lote cancelado). |
| X4 | Ventana vencida sin ofertas (el caso queda otra vez en "Desglosar" del coordinador). |

Tarda unos 5 a 8 minutos con 3 casos en paralelo. Las cantidades son chicas a propósito para que los casos concurrentes no
compitan por el stock; al terminar F1 a F6 el stock vuelve a su valor inicial (X1 deja comprometidas 50 frazadas de Techo).
Si un caso falla, el resumen final dice en qué paso. Es seguro correrlo más de una vez (cada corrida crea emergencias nuevas),
pero para dejar todo limpio entre ensayos: reseed local + `SEED_VERSION` nueva en el SN + borrar los casos en Bonita Portal
(o reimportar la organización/proceso).

## 4. Checklist del día de la demo

- Seeds cargados en los dos lados y verificados (sección 1). Render **despierto**: abrir `/actuator/health` unos minutos antes.
- Organización RescueSync activa y proceso + conector 1.0.8 desplegados en Bonita; token de integración
  (`BONITA_OFFERS_API_TOKEN`) igual en el backend y en el conector.
- Script ejecutado y dashboard con datos: entrar como `auditor.nacional` y revisar las consultas (hacen falta al menos 5, una por integrante).
- Una ventana de navegador por rol, ya logueadas. El camino feliz (caso 1 del guion) se hace **en vivo** con ventana de 5 min;
  los casos que sí se preparan antes están en la sección 4 de `GUION-DEMO.md`.
- Plan B: capturas o video del camino feliz por si Bonita o Render fallan.
