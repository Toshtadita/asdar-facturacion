# Análisis: conectar las dos aplicaciones y recibir pagos por Nequi / Bancolombia

> Investigación de noviembre de 2026. **Todavía no implementado**: sirve para decidir con el acueducto.
> Las tarifas cambian; confírmelas con cada proveedor antes de firmar.

---

## Parte 1. Conectar el programa de la oficina con la web

Hoy existen dos piezas:
- **La página web** `acueducto-asdar.com` (Cloudflare Workers, repo `Toshtadita/Web-ASDAR`): solo informativa.
- **El programa de la oficina** (Flask + MariaDB), que ya trae la app de lecturas, el portal y una API.

### Opción A: Cloudflare Tunnel (recomendada para empezar, $0)

Los subdominios `lecturas.` y `app.acueducto-asdar.com` apuntan al PC de la oficina a través del túnel. La página web solo necesita un botón **"Consultar / pagar mi factura"** → `https://app.acueducto-asdar.com/portal/`.

- **Ventajas:** ya está construido, sin costo, los datos nunca salen de la oficina, una sola base de datos (sin sincronizar nada).
- **Desventaja:** si el PC está apagado o sin internet, el portal y el envío de lecturas esperan. Las lecturas no se pierden: quedan guardadas en el celular.

### Opción B: copia en la nube con API de sincronización (si el PC no es confiable)

Un Worker con base de datos **D1** en Cloudflare guarda una copia de lo que se necesita afuera: rutas, lecturas, facturas en PDF y saldos.

- **Costo:** el plan gratis incluye 100.000 consultas al día y bases de hasta 500 MB, suficiente para ASDAR.
  - Desde septiembre de 2026, Cloudflare corta las consultas que pasan el límite diario gratis, así que conviene diseñarla para usar poco.
- **Diseño de la API de sincronización:**

| Dirección | Endpoint | Qué viaja |
|---|---|---|
| Oficina → nube | `POST /sync/subir` | Rutas del periodo, facturas emitidas (resumen + PDF), saldos por predio |
| Nube → oficina | `GET /sync/bajar?desde=<fecha>` | Lecturas del celular, fotos, pagos en línea confirmados |

- **Seguridad:** cada petición firmada con **HMAC-SHA256** (secreto compartido + hora), rechazando firmas de más de 5 minutos para que nadie pueda repetir una petición vieja. Cada registro con identificador único, para no duplicar nada si se reintenta.
- **Esfuerzo estimado:** 2 a 3 semanas, en JavaScript (Worker) más el módulo de sincronización en Python.

**Recomendación:** empezar con **A**. Pasar a **B** solo si en la práctica el PC de la oficina pasa mucho tiempo apagado.

---

## Parte 2. Recibir pagos por Nequi y Bancolombia

Comparativo para una factura típica de ASDAR (entre $19.800 y $40.000):

| Opción | Medios | Comisión publicada | Costo en una factura de $23.000 (con IVA) | Integración con el sistema |
|---|---|---|---|---|
| **Wompi** (pasarela de Bancolombia) | Nequi, Botón Bancolombia, PSE, tarjetas, efectivo en corresponsal | 2,65 % + $700 + IVA por pago; con QR, 1 % | ≈ **$1.558 (6,8 %)** | API documentada y avisos automáticos (*webhooks*) firmados |
| **Nequi Negocios** (link de pago) | Nequi y Bancolombia; otros bancos por PSE | 1,5 % + IVA desde Nequi/Bancolombia; **QR sin costo** | ≈ **$411 (1,8 %)** | App para el negocio; la conciliación automática depende de la API de Nequi (requiere acuerdo comercial) |
| **Bre-B** (llave/QR de la asociación) | Cualquier banco o billetera, incluidos Nequi y Bancolombia | Depende del banco de ASDAR | Bajo o $0 | Con una llave sola no se sabe qué factura pagaron; proveedores como Cobre, Mono o Wompi ofrecen llaves por cliente y API para conciliar solo |
| **Convenio de recaudo** Bancolombia | Sucursales y corresponsales con referencia | Según convenio | Según convenio | Requiere cambiar el código de barras al formato del banco (GS1-128) |

### Cómo funcionaría con Wompi (la integración mejor documentada)

1. En el portal, cada factura con saldo tiene un botón **"Pagar en línea"**.
2. El sistema crea el pago con una **referencia única** (ej. `ASDAR-42840`) y una **firma de integridad** (SHA-256 con el secreto de integridad de Wompi), para que nadie pueda cambiar el valor en el navegador.
3. El usuario paga con Nequi, Bancolombia o PSE en la página de Wompi.
4. Wompi avisa al sistema con el evento `transaction.updated`. El sistema **verifica el checksum** del evento antes de creerle.
5. Si el estado es `APPROVED`, se registra el pago solo (medio "Wompi"), aplicado a la factura más antigua, y se genera el recibo.
6. Requisito técnico: el aviso necesita una dirección pública HTTPS, que es otra ruta en el Cloudflare Tunnel (`/pagos/webhook`).

**Esfuerzo estimado:** 1 a 2 semanas, incluyendo pruebas en el ambiente *sandbox* de Wompi.

### Recomendación para ASDAR

1. **Ya (sin costo y sin programar):** imprimir en la factura el **QR / llave Bre-B o Nequi de la asociación** y pedir el comprobante. La caja lo registra como "Transferencia" con su referencia. El parámetro `puntos_de_pago` ya existe para mostrarlo.
2. **Después:** integrar pagos en línea con conciliación automática.
   - Por costo conviene **Nequi Negocios** o una **llave Bre-B con conciliación**: alrededor del 1,8 % o menos.
   - Por facilidad de integración, **Wompi**, pero con una factura de $23.000 la comisión es casi el 7 %.
   - Con facturas tan pequeñas, la comisión pesa mucho. Hay que decidir si la asume ASDAR. No se recomienda cobrársela al usuario sin revisar las normas de la Superservicios sobre cobros en la factura.

### Lo que hay que preguntar o tramitar con el acueducto

- ¿ASDAR tiene **cuenta bancaria a nombre de la asociación** (NIT 900177181-1)? ¿En qué banco?
- Documentos para abrir el comercio: RUT, certificado de existencia y representación legal, cédula del representante legal y certificación bancaria.
- ¿Quién asume la comisión?
- Al tener convenio, la factura debe indicar claramente los **puntos de pago** (Circular Externa SSPD 008 de 2005).

---

## Parte 3. Requisitos de la factura que conviene revisar

- **"Vigilado Superservicios"** debe aparecer en cada factura (Resolución SSPD 20131300030865 de 2013). El distintivo oficial se descarga del portal de la Superservicios. Guárdelo como `datos/vigilado_superservicios.png` y la factura lo muestra sola.
- Los requisitos de contenido de la factura de acueducto los fija la **Resolución CRA 943 de 2021** y el **artículo 148 de la Ley 142 de 1994**. Conviene revisarla con la persona que lleva la parte legal de ASDAR antes de usar la factura nueva.
- La Superservicios prohíbe incluir cobros que no sean del servicio (Circular Externa 20251000000044 de 2025): por eso los "cargos adicionales" del sistema deben ser solo conceptos del servicio (reconexión, materiales de la acometida, etc.).

## Fuentes

- Comisiones de Wompi y PayU 2026: btodigital.com, mentoracolombia.com, kytcode.lat, cobrosly.com
- Nequi Negocios, comisiones: estante.store (verificado 14/09/2026)
- API Push/QR de Nequi: portafolio.co; speakerdeck (WordPress Medellín)
- Bre-B para empresas: cobre.com, mouvlatam.com, redeban.com
- Eventos y checksum de Wompi: docs.wompi.co
- Límites de Cloudflare D1/Workers: developers.cloudflare.com
- Distintivo "Vigilado Superservicios": Resolución SSPD 20131300030865 de 2013 (ambitojuridico.com)
- Puntos de pago: Circular Externa SSPD 008 de 2005 (normas.cra.gov.co)
- Requisitos de la factura: Concepto SSPD 756 de 2021 (Resolución CRA 943 de 2021); Circular Externa SSPD 20251000000044 de 2025
