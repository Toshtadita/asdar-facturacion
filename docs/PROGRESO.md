# Progreso del proyecto ASDAR Facturación

> Para retomar en una conversación nueva: "lee docs/PROGRESO.md y seguimos".

## Estado: versión 1.1 completa (30-nov-2026)

**1.1:** refuerzo de seguridad (ver `SEGURIDAD.md`), refacturación de facturas.
**1.2:** pago por QR de la cuenta bancaria en factura y portal, carga de imágenes desde Configuración, comprobantes de transferencia obligatorios y sin duplicados. 37 pruebas.

Todo el ciclo funciona: suscriptores → lecturas en el celular → revisión → liquidación → factura PDF → caja → cartera → cartas → reportes.
Probado sobre MariaDB 10.11 (la versión de la oficina) con 37 pruebas automáticas.

## Datos reales de ASDAR (de las 279 facturas de sep-2026 y la oficina)

| Dato | Valor |
|---|---|
| Estrato 1 | Cargo fijo $7.000 · básico 0–20 m³ $1.600 · complementario 21–40 m³ $1.600 · suntuario >40 m³ $1.700 |
| Clase 8 (Contex, obra) | Cargo fijo $120.000 · $4.000/m³ en todos los rangos |
| Clase 9 (Productos Ramo, industrial) | Cargo fijo $90.000 · $4.500/m³ en todos los rangos |
| Vigencia | Se empieza "limpio" con $7.000 desde 2026-01-01 (antes era $6.000) |
| Ciclo | Uno solo: emisión el último día del mes, vence el 15, recargo el 30 |
| Rutas y lectores | Mansión y Retén: Marisa y Alberto · Villada: Bernardo |
| Intereses de mora | Nunca se han cobrado → parámetro `tasa_mora_mensual = 0` |
| Cuotas vencidas | Son facturas sin pagar que se acumulan; a los 3 meses se entrega una carta |
| Suspensión | No se suspende a nadie por la situación del barrio → `suspension_habilitada = 0` |
| Reconexión | Si se cobrara: $100.000 y pagar al menos el 50 % de la deuda (vigilado por la Superservicios) |
| Pagos | En la oficina; también podría ser en el banco |
| Consecutivos | Factura sigue en 42636, recibo en 14771 (después de ZoftKrates) |

## Facturas reales ene–nov 2026 (15-dic-2026)

`scripts/leer_facturas_zoftkrates.py` pasa los PDF de ZoftKrates (los dos formatos) a CSV: 3.073 facturas,
resultado en `datos/importacion/facturas2026.csv` (no se sube a Git).

- Tarifa estrato 1 real por mes: **ene** básico $1.400 · complementario $1.500 · suntuario $1.700;
  **feb–mar** $1.600 · $1.500 · $1.700; **abr en adelante** $1.600 · $1.600 · $1.700. Cargo fijo $7.000 todo el año.
- Nov-2026: 279 predios, 126 con deuda, cartera $21.819.700, 70 con 3 o más cuotas vencidas.
- Error de ZoftKrates: la factura 42915 (nov) tomó lectura anterior 0 en vez de 175 y cobró 183 m³ ($314.100).
- Faltan en las facturas, y se necesitan para cargar el sistema: cédula del suscriptor y ruta/sector de cada predio.

### Carga en la base de la oficina (15-dic-2026)

```
python scripts/leer_facturas_zoftkrates.py CARPETA_PDF datos/importacion/facturas2026.csv
python scripts/importar_zoftkrates.py datos/importacion/facturas2026.csv     (solo en una base sin predios)
python scripts/completar_datos_oficina.py datos/importacion/datos_para_la_oficina.xlsx   (cuando la oficina lo llene)
```

- Cargados en `asdar_facturacion`: 296 predios (279 activos, 17 cuentas viejas de ZoftKrates como "retirado"),
  3.073 facturas con su número original, lecturas de 11 meses y 1.747 pagos.
- Los pagos se deducen de las facturas (lo que debía menos lo que pasó a la siguiente), van con medio "otro",
  recibos 1–1747 y la nota "Pago(s) registrado(s) en ZoftKrates". Varios pagos del mismo mes quedan como uno.
- La deuda anterior a 2026 va como renglón "Saldo pendiente anterior (ZoftKrates)" en la primera factura de cada predio,
  por eso enero suma $26,6 millones facturados en vez de $9,2 millones.
- Comprobado: la deuda de cada predio es igual a la de su última factura de ZoftKrates. Activos: $31.341.300.
- Tarifas históricas cargadas con su fecha (ene, feb y abr de 2026). Consecutivos: factura 43194, recibo 14771.
- Suscriptores con documento provisional `PEND-0001…` (el portal no deja entrar con ellos) y ruta "Sin asignar".
- Lo que falta de la oficina está en `datos/importacion/datos_para_la_oficina.xlsx` (hojas Instrucciones, Completar y Revisar).
- Antes de facturar diciembre: corregir la factura 42915 (lectura anterior 0) con Refacturar, confirmar los 10 predios a los
  que ZoftKrates les quitó el medidor en octubre, y registrar los pagos recibidos desde el 30-nov.

## Decisiones de diseño (para explicar en la presentación)

1. **Suscriptor ≠ predio.** La factura es del predio; una persona puede tener varios.
2. **Medidor con historial** y la regla "un solo medidor activo" con una columna calculada + `UNIQUE` (los NULL no chocan).
3. **"Estrato" 8 y 9 no son estratos**, sino clases de uso: tabla `clase_uso` con `ENUM` y `CHECK`.
4. **Tarifas con `vigente_desde`**: subir precios no altera facturas viejas.
5. **La factura es una foto**: guarda nombre, dirección, lecturas y tarifa usadas (desnormalización controlada).
6. **Encabezado + detalle** (`factura` / `factura_detalle`), igual que `Enc_Ventas` / `Det_Ventas` de ZoftKrates.
7. **Pagos FIFO**: un abono se aplica a la factura más antigua. La deuda se calcula con la vista `v_factura_saldo`.
8. **Lectura anterior guardada en cada lectura** (cambio de medidor, factura fija, primer mes, meses sin lectura).
9. **Migraciones numeradas**: un archivo ejecutado no se edita; los cambios van en uno nuevo (`schema_migracion`).
10. **Usuario `asdar_app` con mínimo privilegio** y contraseñas fuera de Git (`.env`).

## Errores del sistema actual que este evita

- Columna de consumo suntuario mostraba **pesos** ("137,700") en vez de m³ → aquí siempre m³ y el cálculo visible.
- "Días de consumo: 46295" (la fecha interna de Delphi impresa como número) → aquí se calcula.
- La factura nueva perdió el desglose del desprendible y el cálculo (8 × 1600) → aquí están los dos.
- Fecha fija `'2026-09-30'` y `Limit 2` dentro de la consulta del reporte.

## Arquitectura de montaje (decidida)

- **PC de la oficina**: MariaDB + este programa (Waitress) arrancando con Windows.
- **Celulares y portal**: por **Cloudflare Tunnel** con el dominio `acueducto-asdar.com` (ya está en Cloudflare), en subdominios
  `lecturas.` y `app.`. Así hay HTTPS, que el celular necesita para el modo sin internet y el GPS. Ver `INSTALACION_OFICINA.md`.
- La página informativa sigue en Cloudflare Workers (repo `Toshtadita/Web-ASDAR`). Falta agregarle el botón "Consultar mi factura".

## Pendiente / mejoras siguientes

| Prioridad | Mejora |
|---|---|
| Alta | Botón "Consultar mi factura" en la página web (repo Web-ASDAR) apuntando a `app.acueducto-asdar.com/portal/`. |
| Alta | Probar el instalador en el PC de la oficina y configurar el Tunnel. |
| Alta | Importar suscriptores, medidores, últimas lecturas y saldos desde ZoftKrates (`zoftkrates_acueducto05`), con autorización. |
| Alta | Distintivo oficial en `datos/vigilado_superservicios.png` (obligatorio en la factura). El logo de ASDAR ya viene incluido. |
| Media | Confirmar el teléfono oficial: el membrete dice 3117963193 y el sistema tiene 3104300821 (se cambia en Configuración → empresa_telefono). |
| Media | **Pago por QR: en pausa** hasta hablarlo con la asociación (cuenta a nombre de ASDAR y cómo identificar quién pagó). El código ya está listo pero apagado: se activa solo al llenar `pago_banco` y `pago_numero_cuenta` en Configuración. Propuesta para identificar pagos: comprobante por WhatsApp + conciliación con el extracto del banco (por construir). |
| Media | Código de barras en formato GS1-128 / Asobancaria cuando haya convenio con un banco. |
| Media | Facturación electrónica DIAN mediante un proveedor tecnológico autorizado. |
| Media | Envío de la factura por WhatsApp o correo. |
| Baja | Si se quiere que la web no dependa del PC de la oficina: copia en la nube (Cloudflare Workers + D1) con sincronización. |
| Baja | Reporte de usuarios que superan el consumo básico (programa de mínimo vital). |

## Versión 1.3.0 — identidad visual de ASDAR

- Diseño propio sacado del logo y del membrete (ver `docs/DISENO.md`): colores, letras Montserrat y Source Sans 3 incluidas (sin internet), menú arriba con las ondas del membrete.
- Tablero nuevo: los cinco pasos del mes, tanques de agua por sector (Mansión, Retén, Villada) que se llenan con las lecturas, lista "Requiere atención" con posibles fugas.
- Ficha del predio con la gráfica de consumo de los últimos 12 meses y las fotos del medidor.
- Pantalla de entrada, portal del usuario, páginas de error y app del celular con la marca de ASDAR.
- Factura, recibo y carta de cobro con el logo y las ondas del membrete; la carta lleva el logo de fondo como el membrete.

## Pre-facturación (versión 1.3.0)

- Antes de liquidar se simula cómo quedaría cada factura, con el mismo cálculo de la liquidación real, pero sin guardar nada (se deshace al final; no gasta números de factura).
- Alertas rojas (hay que revisarlas): lectura sin tomar o por revisar, lectura menor que la anterior y **"consumo de más"** (la factura supera 1,5 veces el promedio de sus últimas facturas y la diferencia es de al menos $10.000; ambos se ajustan en Configuración: `factor_factura_alta` y `diferencia_minima_factura`).
- Avisos (amarillos): aprobada con alerta, consumo 0, debe 3 o más facturas. Información (azul): se le descontará saldo a favor.
- Cada alerta roja se marca como revisada (quién, cuándo y una nota). Si la lectura cambia, la marca se borra. No se puede liquidar con alertas rojas sin revisar.
- La pre-factura muestra lecturas (anterior → actual), consumo del mes anterior, consumo actual y promedio del predio.
- **Confirmación obligatoria:** no se generan las facturas del mes hasta que alguien confirme la pre-facturación (todas las lecturas aprobadas y las alertas rojas revisadas). Se guarda quién y cuándo. Si después cambia algún consumo, cargo o tarifa, la confirmación se cae sola y hay que confirmar otra vez.
- Lecturas: una lectura menor que la anterior ya no se acepta (ni en el celular ni en la oficina); el mensaje muestra la lectura anterior. Una lectura ya registrada no se puede registrar dos veces desde el celular (si el celular reenvía el mismo dato, se ignora); las correcciones se hacen en la oficina y quedan en la auditoría.
- **Editar desde el celular:** una lectura ya enviada se ve bloqueada con el botón "Editar lectura". El lector corrige SU lectura (antes de que la oficina la apruebe) escribiendo el motivo; se corrige la misma lectura, nunca se crea otra. Queda el valor original, el motivo y cuántas veces se corrigió, y la oficina y la pre-facturación lo muestran. Otro lector no puede corregirla; una lectura aprobada solo se corrige en la oficina.
- PDF borrador con la marca "PRE-FACTURA" de un predio, de las que tienen alerta o de todas.
- Pendiente: cargar el historial real de facturas del año para que los promedios (y por tanto las alertas) sean confiables desde el primer mes.

## Medidores y cobro en cuotas

- Nueva pantalla **Medidores**: inventario de todos los medidores (instalados y retirados), sector, fecha, lectura inicial y última, y el avance del cobro de cada uno.
- Al crear un predio, al instalar o cambiar un medidor, o después desde la ficha del predio, se puede **cobrar el medidor en 6 o 12 cuotas**. Cada factura incluye una cuota ("Cuota medidor 3 de 12") junto con el consumo de agua.
- Las cuotas van redondeadas a $100 y la última ajusta la diferencia. Si se anula o corrige una factura, su cuota vuelve a quedar pendiente.
- El valor del medidor y los plazos permitidos se configuran en **Tarifas → Cobro del medidor** (`valor_medidor`, `cuotas_medidor`).
- Pendiente con la asociación: valor real del medidor, si lleva intereses y qué suscriptores ya lo están pagando (para cargarlos con las cuotas que les faltan).

## Abonos

- Cada pago guarda cuánto se debía antes y cuánto quedó debiendo. Así se sabe si fue **Abono** (quedó debiendo), **Pago total** (quedó a paz y salvo) o **Pago anticipado** (no debía nada). Los pagos anteriores se reconstruyeron con la migración 16.
- **Recibo:** franja "ABONO · Queda debiendo $…" o "PAGO TOTAL · Quedó a paz y salvo", y por cada factura "Abono a la factura … queda debiendo $… de esa factura" o "factura pagada".
- **Factura del mes siguiente:** Deuda anterior − Abonos recibidos = Saldo anterior, y debajo el detalle de cada abono (fecha, recibo, valor).
- **Caja:** al escribir el valor avisa "Esto es un ABONO: quedará debiendo $…" y pide confirmar. En "Pagos de hoy" hay columna Tipo y Queda debiendo.
- **Reportes:** el de recaudo separa pagos totales y abonos; reporte nuevo "Pagos y abonos uno por uno".
- **Portal:** el usuario ve sus pagos y abonos y cuánto quedó debiendo.

## Informe para la contadora y tema oscuro

- **Reportes → Informe para la contadora**, mensual o anual: movimiento de cartera (inicio + facturado − recaudo aplicado = cierre, siempre cuadra), facturado por concepto y por clase de uso, recaudo por medio de pago, abonos vs pagos totales, cartera por edades, numeración usada y anulaciones. Se descarga en Excel (hojas Resumen, Facturación, Recaudo, Cartera y, en el anual, Mes a mes) o se imprime/guarda en PDF. Requiere `openpyxl` (está en requirements.txt).
- **Tema oscuro:** botón de la luna en el encabezado; se guarda en cada equipo. Al imprimir siempre sale en claro.

## Correcciones de la revisión de código (diciembre 2026)

1. **Anticipos en la factura:** si el suscriptor tenía saldo a favor, la factura lo descuenta al emitirse; el total, el desprendible y el código de barras muestran el neto. Columna `factura.anticipo_aplicado`.
2. **Portal:** la deuda se calcula igual que en caja (todas las facturas), no solo con las 12 que se muestran.
3. **App del celular:** las lecturas sin enviar que ya no vienen en la ruta descargada no se borran; quedan marcadas "fuera de su ruta" hasta enviarlas o que la oficina resuelva.
4. **Comprobantes:** la base de datos impide registrar dos veces el mismo comprobante de banco o transferencia activo (columna generada `referencia_activa` única), aunque dos cajeros lo hagan a la vez.
5. **Cierre contable:** el administrador cierra el mes desde el informe para la contadora. Un mes cerrado no cambia; lo que se anule o registre después aparece como **ajuste** en el mes siguiente. Se guardan `anulada_en`, `anulado_en` y la fecha de cada aplicación de pago.

## Segunda revisión de código (diciembre 2026)

1. **Promedio ya cobrado:** cuando vuelve a haber lectura real después de meses cobrados por promedio, se descuenta lo que ya se cobró (columna `lectura.consumo_promedio_descontado`); la factura lo explica ("Medido 20 m³ − 10 m³ ya cobrados por promedio").
2. **Fecha de emisión:** se elige y se confirma en la pre-facturación; al liquidar se usa esa fecha y no se puede cambiar (si se cambia, hay que confirmar de nuevo).
3. **Cambio de medidor con el mes abierto:** se pide la lectura con la que se retira el viejo (o se usa la que ya tomó el lector). Ese consumo se conserva (`lectura.consumo_retirado`) y se suma a lo que marque el nuevo.
4. **Corrección de la lectura final de un mes:** el mes siguiente arranca en el valor corregido; si ya tenía lectura, queda para revisar con la explicación. Si ese mes ya está liquidado, se avisa.
5. **Predios nuevos:** entran al periodo abierto al crearlos, y la pre-facturación y la liquidación los agregan y los listan por código antes de cerrar.

## Tercera revisión de código (diciembre 2026)

- Caja: el valor recibido se lee sin ambigüedad (`19.800`, `19.800,00`, `$ 19.800` = $19.800). Si se escribe algo dudoso como `19,800` o `19800.00`, la caja no cobra y pide corregirlo.
- Dos cajeros cobrando el mismo predio a la vez: el segundo espera al primero y ve la deuda ya descontada (bloqueo del predio y lectura de lo último guardado).
- Actualización (migración 17): los comprobantes repetidos se marcan antes de crear la regla de "comprobante único"; al terminar se listan los recibos para que la oficina los revise. Si la actualización se corta, al volver a abrir continúa donde quedó (cada cambio de tabla va por separado).
- Cartas de cobro: el valor del texto y el total de la tabla son el mismo, calculado a la fecha de impresión.
- Acuerdos de pago: si se anula el pago que los cumplió, vuelven a quedar vigentes.
- Celular: corregir solo la nota o la foto de una lectura sí se guarda; las fotos que no se usan se borran.
- La hora de la lectura se guarda en hora de Colombia.

## App del celular: orden libre y nada se pierde

- El lector puede empezar el sector por cualquier lado. Después de guardar, la app sigue en el sentido en que va caminando (si va bajando, sigue bajando); si por ese lado ya no falta ninguno, sigue con el más cercano del otro lado.
- Lo que se escribe en un predio (lectura, novedad, nota, foto) queda guardado en el celular aunque se toque Volver, se abra otro predio, se cierre la app o se apague el teléfono. En la lista aparece como "a medias" y al abrirlo se recupera.
- Volver a descargar la ruta no borra ni lo que está sin enviar ni lo que está a medias.
- La foto es opcional: ya no aparece la ventana "¿Guardar sin foto?". Si la lectura tiene alerta, solo sale un aviso sugiriendo la foto.
- Al volver a la lista queda donde iba (no salta al principio).

## Cuarta revisión de código (diciembre 2026)

- Valores escritos: una sola regla para toda la app (`app/core/numeros.py`): 19800, 19.800, 19.800,00, 1600.00 y 1.600,50 se leen bien; lo ambiguo (19,800) se rechaza con un mensaje. Se usa en caja, cargos adicionales, tarifas, valor del medidor y parámetros.
- Predios nuevos: entran a un mes solo si el servicio empezó antes del corte (día de lectura, sin pasar del fin de mes). Un predio que empieza el 2 de diciembre ya no recibe la factura de noviembre.
- Pagos: no se aceptan con fecha futura. El tablero solo suma pagos hasta hoy y Caja lista los recibos con fecha futura que se hayan registrado antes.
- Librerías: al arrancar, el programa instala solo las que falten (por ejemplo openpyxl para el Excel).
- Parámetros: se validan antes de guardar (no vacíos, rango, consecutivos mayores al último usado). Si alguno queda mal en la base, la app usa el valor por defecto y no se cae.
- Pre-factura: el PDF borrador usa la misma fecha de emisión que la pantalla.
- Confirmación: guarda el total a pagar de cada predio. Si antes de liquidar entra un pago o abono, la pantalla de liquidar muestra predio por predio cuánto cambió y pide marcar una casilla para emitir.
- Reporte de suntuario: solo lo que pasa del límite complementario (sale del renglón "Consumo suntuario" de cada factura).
- Acuerdos de pago: cuotas en pesos enteros que suman exacto la deuda (ej. 6 de $19.257 y la última de $19.258).

## Quinta revisión de código (diciembre 2026)

- Corregir una factura vieja (refacturar) conserva todo lo que no es consumo: los mismos cargos, cuotas, intereses y deuda anterior de la original. Un cargo registrado en diciembre ya no se mete en una corrección de octubre; queda para la próxima factura. En la liquidación normal solo entran los cargos registrados hasta la fecha de emisión.
- Predios que empezaron después del corte: su lectura no se puede aprobar ni facturar (aunque ya estuviera registrada o aprobada por una versión anterior). En Lecturas aparece «Sacar del mes» y la liquidación lo exige antes de emitir. Ninguna factura se emite con fecha anterior al inicio del servicio.
- Respaldo completo: un .zip con la base de datos y los archivos (fotos, logo y QR). `scripts\respaldo.py --restaurar ARCHIVO.zip` recupera ambos (antes guarda un respaldo de lo actual).
- Demo y oficina con carpetas separadas: demo.bat usa datos_demo\. Cada carpeta queda marcada con su base; si dos bases intentan usar la misma, el programa no arranca y lo explica. Las pruebas usan datos_pruebas\.
- Pruebas: la fecha de corte siempre es fecha (también en MySQL 8) y la prueba del PDF ya no necesita programas externos (sirve en Windows).

## Cómo verificar que todo funciona

```powershell
python -m pytest pruebas -q     # 66 pruebas
```
