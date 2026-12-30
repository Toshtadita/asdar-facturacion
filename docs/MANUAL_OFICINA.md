# Manual de la oficina: el ciclo de cada mes

## 1. Abrir el periodo (día de lectura)

**Lecturas → Abrir periodo.** El sistema sugiere el mes siguiente. Al abrirlo se crea una lectura pendiente por cada predio activo, con la lectura anterior ya calculada. Mientras haya un mes en curso, ahí aparece cuántas lecturas van y el botón **Seguir con las lecturas**; el mes siguiente se puede abrir cuando ese quede liquidado.

## 2. Los lectores toman las lecturas

En el celular, `ASDAR Lecturas`:

1. Entrar con señal: la ruta se descarga y se actualiza sola. La primera vez, y al abrir el mes, el PC de la oficina debe estar prendido.
2. Tocar cada predio, escribir la lectura y, si hay alerta, **tomar foto**. Si no se pudo leer, elegir la novedad (predio cerrado, sin acceso…).
3. No hay que enviar nada: con señal se envían solas. Sin señal quedan en el celular y salen al volver la conexión (en iPhone, al abrir la app).
   Si el PC de la oficina está apagado dicen **"en la nube"** y llegan solas cuando lo prendan. Al terminar, la app debe decir **0 sin enviar**.

Si un celular falla: **Lecturas → periodo → Planilla en papel**, y luego se digitan en la misma pantalla. Con **Buscar medidor** se encuentra el predio: escribir la lectura, Enter, y queda listo para buscar el siguiente.

### Si se cambia un medidor

**Suscriptores → predio → Cambiar / instalar medidor.** Escribir **lo que marca el viejo al quitarlo** y lo que marca el nuevo al ponerlo (casi siempre 0). Tomar foto del viejo con el número y la lectura a la vista.

Ese mes se cobra lo que faltaba del viejo más lo que marque el nuevo, y la factura muestra los dos por separado. Desde el mes siguiente solo sale el nuevo. Sirve igual si el cambio se hace con el mes abierto o entre un mes y otro. El viejo queda en el historial del predio con su lectura de retiro.

## 3. Revisar (crítica)

**Lecturas → periodo → pestaña "Por revisar".**

| Alerta | Qué hacer |
|---|---|
| Lectura menor que la anterior | Corregir el número, o escribir el consumo correcto en "Ajuste" y aprobar. |
| Consumo alto | Mirar la foto; si está bien, aprobar (y avisar de posible fuga). |
| Consumo 0 | Confirmar si está desocupado y aprobar. |
| Sin lectura | Aprobar: se factura por el promedio de los últimos 6 meses. |

Después: **"Aprobar las que no tienen alerta"**.

## 4. Liquidar

**Liquidar periodo →** revisar las fechas → **Liquidar y generar facturas.** Luego **Facturas → Imprimir todas** (salen ordenadas por ruta, listas para repartir).

## 5. Caja

**Caja →** buscar por código, número de factura, documento o nombre → escribir el valor → **Registrar pago e imprimir recibo.**

- Se puede pagar **todo**, la **cuota del acuerdo** o un **abono**: siempre se aplica a la factura más antigua.
- Si sobra, queda como **saldo a favor** y se descuenta en la siguiente factura.
- Para consignaciones en banco, escriba el número del comprobante.

### Pagos por transferencia o QR

La factura y el portal muestran el QR y los datos de la cuenta de la asociación. El usuario paga desde Nequi, Bancolombia o cualquier banco, escribe **"Predio 0038"** en la descripción y manda el comprobante por WhatsApp.

En **Caja** se busca el predio, se elige el medio **Transferencia** y se escribe el **número del comprobante**, que es obligatorio. El sistema no deja registrar dos veces el mismo comprobante.

**Para activarlo (una sola vez, administrador):**
1. En la app del banco de la asociación, busque "Mi QR" o "QR para recibir", o la llave Bre-B, y guarde la imagen.
2. **Configuración → Imágenes de la factura → QR de la cuenta** y súbala.
3. En **Parámetros**, llene `pago_banco`, `pago_tipo_cuenta`, `pago_numero_cuenta`, `pago_titular`, `pago_llave_breb` (opcional), `pago_whatsapp` y `puntos_de_pago`.

> La cuenta debe estar **a nombre de la asociación**. Solo el administrador puede cambiar el QR y cada cambio queda en la auditoría, porque cambiar el QR por el de otra persona sería un fraude fácil.

## 6. Cartera

- **Cartera →** lista de quién debe y cuánto.
- **Cartas de cobro → Generar cartas:** solo para quien tiene 3 o más facturas vencidas, sin acuerdo vigente y sin carta en los últimos 30 días. **Imprimir**, entregar y marcar como **Entregada**.
- **Acuerdo de pago:** desde el predio o la cartera. Mientras esté vigente, ese predio no recibe cartas. Se marca **cumplido** solo cuando queda a paz y salvo.

## 7. Reportes

Facturación del mes por ruta, recaudo por fechas, cartera por antigüedad, consumos altos y auditoría. Todos se descargan en Excel.

## Correcciones

- **Factura con consumo equivocado:** abra la factura → **Corregir consumo (refacturar)**. La factura queda anulada y sale una nueva del mismo mes con otro número. Si ya tiene pagos, anule primero el pago.
- **Pago mal registrado:** anúlelo desde el recibo. Las facturas que cubría vuelven a quedar pendientes.
- Todo queda en **Reportes → Auditoría** con el usuario y la hora.
