# Guion del video demo — ASDAR Facturación (versión completa, para presentar)

Duración objetivo: 7 a 8 minutos. Todo el video usa la base **asdar_demo** (personas, documentos y
direcciones inventados).

Cada escena tiene un identificador (`## 01 intro`), un título de capítulo (`Título: GRANDE | pequeño`,
sale en dorado al empezar la escena) y su narración en líneas que empiezan con `>`.
Los scripts leen este archivo: si cambia una frase, hay que volver a generar su audio, grabar y unir.
"En pantalla" es solo una guía; lo que de verdad se hace está en `grabar.py`.

## 01 intro
Título: ASDAR FACTURACIÓN | Acueducto La Rápida
En pantalla: portada y pantalla de inicio de sesión.
> Hola a todos. Les presentamos ASDAR Facturación, el sistema hecho a la medida para nuestro acueducto La Rápida.
> En los próximos minutos vamos a recorrer cada pestaña, paso a paso, con datos de prueba inventados.

## 02 entrar
Título: INICIO DE SESIÓN | Cada persona con su usuario
En pantalla: se entra con el usuario `oficina`.
> Cada persona entra con su propio usuario y contraseña.
> Según su rol, administrador, oficina o lector, ve solo lo que le corresponde, y todo lo que hace queda registrado.

## 03 tablero
Título: TABLERO | El mes de un vistazo
En pantalla: el tablero; se recorre hacia abajo y se vuelve arriba.
> Lo primero es el tablero. Muestra cómo va el mes: cuántas lecturas faltan en cada sector, lo facturado y lo recaudado.
> Más abajo, la gráfica de los últimos meses y lo que requiere atención, como posibles fugas o usuarios atrasados.

## 04 suscriptores
Título: SUSCRIPTORES | Personas, predios y medidores
En pantalla: lista de suscriptores, búsqueda, ficha de un predio existente.
> En Suscriptores está toda la base de usuarios. Se busca por nombre, documento, código o dirección.
> Cada predio tiene su ficha con la historia completa: lecturas, consumos, facturas y pagos.

## 05 nuevo
Título: NUEVO SUSCRIPTOR | Un solo formulario
En pantalla: Nuevo predio; se llena el formulario y se guarda.
> Registremos un suscriptor nuevo. En un solo formulario se crean la persona, su predio y su medidor.
> Escribimos el documento, el nombre y el teléfono; luego la dirección, la clase de uso y el sector.
> Y al final, la serie del medidor y su lectura inicial. Guardamos, y el predio queda creado con su código.

## 06 medidores
Título: MEDIDORES | Instalados y por instalar
En pantalla: Medidores.
> En Medidores se ven todos los medidores instalados, los predios que todavía no tienen y los cobros de medidor que se están pagando en cuotas.

## 07 tarifas
Título: TARIFAS | Cargo fijo y consumo por estrato
En pantalla: Tarifas y el simulador.
> En Tarifas están los valores vigentes de cargo fijo y consumo para cada clase de uso.
> Y con el simulador se responde al instante la pregunta de siempre: ¿cuánto paga un usuario por tantos metros cúbicos?

## 08 periodo
Título: LECTURAS | El periodo del mes
En pantalla: Lecturas, periodos, planilla de papel.
> En Lecturas se abre el periodo de cada mes y se sigue el avance por ruta.
> Si un día no hay celular, también se puede imprimir la planilla de papel de cada ruta.

## 09 celular
Título: APP DEL LECTOR | En el celular, con o sin señal
En pantalla: teléfono; el lector entra y descarga su ruta.
> Ahora lo más práctico: la aplicación del lector, que funciona en cualquier celular.
> El lector entra con su usuario y descarga su ruta. Desde ese momento puede trabajar aunque no tenga señal.

## 10 toma
Título: TOMA DE LECTURA | Foto y ubicación
En pantalla: busca el predio nuevo, digita la lectura, toma la foto, guarda.
> Busca el predio, en este caso el de nuestra suscriptora nueva, y escribe lo que marca el medidor: catorce metros cúbicos.
> Si hay alguna novedad, como medidor dañado o predio cerrado, la elige de la lista.
> Toma la foto del medidor como prueba, y la aplicación guarda también la ubicación.

## 11 sin_senal
Título: SIN SEÑAL | Nada se pierde
En pantalla: el celular sin conexión, una lectura más, luego vuelve la señal y se envían.
> Si se queda sin señal en mitad de la ruta, sigue trabajando normal: las lecturas quedan guardadas en el teléfono.
> Cuando vuelve la conexión, con un toque se envían todas a la oficina.

## 12 revision
Título: REVISIÓN | La oficina aprueba
En pantalla: en la oficina, la ruta con la lectura que llegó del celular, con su foto; se aprueba.
> De vuelta en la oficina, la lectura ya llegó, con su foto.
> El sistema calcula el consumo y lo compara con el promedio de cada casa. Si algo se ve raro, como una posible fuga, lo marca con una alerta.
> Se revisa y se aprueba.

## 13 prefacturacion
Título: PRE-FACTURACIÓN | Revisar antes de cobrar
En pantalla: pre-facturación; se confirma.
> Antes de cobrar, la pre-facturación muestra cómo quedaría cada factura, sin guardar nada todavía, y señala en rojo lo que hay que mirar.
> Cuando todo está revisado, se confirma.

## 14 liquidar
Título: LIQUIDACIÓN | Todas las facturas en un clic
En pantalla: Liquidar periodo.
> Ahora sí: con un solo clic se liquida el mes y se generan todas las facturas, con su número consecutivo, el saldo anterior y las fechas de pago.

## 15 facturas
Título: FACTURAS | Lista para imprimir
En pantalla: Facturas, se busca la de la suscriptora nueva, se abre y se ve el PDF.
> En Facturas buscamos la de nuestra suscriptora nueva: el consumo, el valor y el estado.
> Y esta es la factura en PDF, lista para imprimir o repartir, con el detalle del cobro y el historial de consumo.
> Abajo, el desprendible con código de barras para la caja. También se pueden imprimir todas las del mes de una vez.

## 16 caja
Título: CAJA | Cobrar y entregar recibo
En pantalla: Caja; se busca, se cobra y sale el recibo.
> En Caja se recibe el pago. Se busca al usuario y aparecen sus facturas pendientes.
> Se elige cuánto paga, todo o una parte, y el medio: efectivo, banco o transferencia.
> Al registrar, sale el recibo listo para imprimir, y la factura queda pagada al instante.

## 17 cartera
Título: CARTERA | Cobro a los atrasados
En pantalla: Cartera, cartas de cobro, acuerdos de pago.
> En Cartera se ve quién debe y desde hace cuánto.
> Con un clic se generan las cartas de cobro para imprimir, y se lleva el control de cuáles se entregaron.
> Y si un usuario no puede pagar todo, se le hace un acuerdo de pago en cuotas.

## 18 reportes
Título: REPORTES | Cuentas claras
En pantalla: Reportes y el informe para la contadora.
> En Reportes están la facturación, el recaudo, la cartera, los consumos y la auditoría, y todos se descargan para Excel.
> Además, el informe para la contadora: lo que se debía al iniciar, lo facturado, lo recaudado y lo que se debe al cierre, mes a mes, en Excel o impreso.

## 19 configuracion
Título: CONFIGURACIÓN | Ajustado a ASDAR
En pantalla: Configuración.
> En Configuración el administrador crea los usuarios, asigna cada lector a sus rutas y ajusta los parámetros, como los días para pagar y los recargos.
> Hasta las imágenes de la factura se pueden cambiar.

## 20 portal
Título: PORTAL DEL USUARIO | Su factura desde la casa
En pantalla: el portal, consulta con código y documento.
> Y para los usuarios, el portal: con el código del predio y su documento, cualquiera consulta su saldo y descarga su factura desde el celular, sin venir a la oficina.

## 21 cierre
Título: TODO EN UN LUGAR | Leer, facturar y cobrar
En pantalla: regreso al tablero con el mes liquidado; cierre.
> Leer, facturar, cobrar y llevar las cuentas, todo en un mismo lugar.
> ASDAR Facturación, hecho para nuestra comunidad. Muchas gracias.
