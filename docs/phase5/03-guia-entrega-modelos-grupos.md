# Guía de entrega de modelos 3D para otros grupos

Para los grupos que nos entregan modelos (por ejemplo, el de chasis de drones). Es la versión corta y práctica de la [especificación técnica](02-model-delivery-spec.md) (en inglés). Si algo no queda claro, pregunta antes de modelar: corregir después cuesta más.

## Qué hacemos con su modelo

Convertimos cada archivo STEP en un **PDF 3D** y en un **visor web**. Esto se hace una sola vez, antes de publicar el catálogo, no cuando un cliente pide una cotización.

## Qué deben entregar

- Un archivo **STEP** (AP214 o AP242, extensión `.step` o `.stp`) por cada variante del producto.
- Un archivo `parametros.csv` que diga qué variante es cada STEP.
- Todo en **milímetros**. No escalen el modelo.

## Cómo preparar cada STEP

1. **Un ensamblaje por archivo**, con todas las piezas ya en su posición final. Sólidos, no mallas.
2. **Nombres de pieza** únicos, solo con letras sin tilde, números, guion bajo y guion: `A-Z a-z 0-9 _ -`. Nada de espacios, tildes ni `ñ`. Bien: `Brazo_1`, `Placa_superior`. Mal: `Brazo 1`, `Hélice ñ`.
3. **Jerarquía de máximo 2 niveles** debajo del ensamblaje raíz: raíz, grupos opcionales (por ejemplo `Brazo_1` con sus tornillos) y piezas. Lo que esté más profundo se aplana.
4. **Un color por pieza** (RGB, puesto en la pieza, no solo en caras sueltas). Colores planos: no se conservan texturas, brillos ni transparencias.
5. **Origen en el centro de la base y eje Z hacia arriba.**
6. **Quiten lo que sobra:** bocetos, planos de construcción y cuerpos ocultos.
7. **Simplifiquen:** sin roscas, sin textos grabados y sin redondeos diminutos. Los tornillos pueden ser cilindros simples.

## Límites

| Qué | Recomendado | Máximo |
|---|---|---|
| Tamaño del STEP | hasta 10 MB | 15 MB |
| Piezas | hasta 50 | 100 |
| Niveles de jerarquía | 2 | 2 |

Estos límites vienen de las pruebas que hicimos con 15 modelos de cajas musicales (STEP de 2 a 14 MB, hasta 44 piezas). Con más de 44 piezas no hemos probado, así que si su modelo tiene más, avísennos. Si un archivo es demasiado pesado, se lo devolvemos para que lo simplifiquen. El PDF final tiene que pesar menos de 3,5 MB porque va adjunto en el correo.

## Nombres de archivo

- Un STEP por variante. El nombre del archivo es la **clave** de la variante: solo minúsculas, números y guiones.
- Ejemplo de entrega:

```
chasis-x450-cuatro-brazos.step
chasis-x450-seis-brazos.step
parametros.csv
```

- Contenido de `parametros.csv` (una fila por archivo; el nombre de cada parámetro y sus valores van en minúsculas, sin tildes ni espacios):

```
key,modelo,brazos
chasis-x450-cuatro-brazos,x450,cuatro-brazos
chasis-x450-seis-brazos,x450,seis-brazos
```

Los parámetros del chasis (`modelo` y `brazos` arriba) son solo un ejemplo. Los reales se acuerdan con nosotros. Este formato de nombres es una propuesta que aún debe confirmar quien mantiene el generador del catálogo.

## Lista de comprobación antes de entregar

- [ ] El STEP es AP214 o AP242 y está en milímetros.
- [ ] Hay un solo ensamblaje por archivo, con las piezas en su posición.
- [ ] Todos los nombres de pieza usan solo `A-Z a-z 0-9 _ -` y no se repiten.
- [ ] La jerarquía tiene como máximo 2 niveles bajo la raíz.
- [ ] Cada pieza tiene color.
- [ ] El origen está en el centro de la base y Z apunta hacia arriba.
- [ ] No hay roscas, textos grabados ni cuerpos ocultos.
- [ ] Cada STEP pesa menos de 15 MB y tiene menos de 100 piezas.
- [ ] El nombre de cada archivo usa solo minúsculas, números y guiones, y aparece en `parametros.csv`.
- [ ] Abrieron el STEP en otro programa (no solo en el que lo crearon) y se ve completo y con colores.

## Qué reciben a cambio

1. **PDF 3D** por cada variante. Se abre con Adobe Acrobat Reader de escritorio. Acrobat muestra al principio una barra amarilla de contenido 3D desactivado: hay que pulsar "Confiar en este documento". Los navegadores, los móviles y la Vista Previa de macOS solo muestran una imagen del modelo.
2. **Visor web** (GLB en un visor Three.js) que se podrá girar desde la página del producto, sin instalar nada.
3. Un informe corto con lo que pasó en las pruebas: tamaño del PDF, número de triángulos y, si hubo problemas, qué cambiar.

Los PDF y los GLB se generan a partir de su STEP y no se guardan en el repositorio.
