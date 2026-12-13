# Translations

`CatalogBOM.ts` is the Qt Linguist source template for the GUI context. The addon
routes visible command and dialog strings through `FreeCAD.Qt.translate` and adds
this directory to FreeCAD's GUI language search path. No translated locale is
currently bundled.

To extract updated source strings, use Qt Linguist's `lupdate` with the custom
`translate` function:

```sh
lupdate -tr translate -recursive freecad/catalogbom -ts translations/CatalogBOM.ts
```

In Qt Linguist, set the target language and complete the unfinished entries. Compile
a locale for distribution with:

```sh
lrelease translations/CatalogBOM.ts -qm translations/CatalogBOM_<locale>.qm
```

Place the compiled `.qm` files in this directory. FreeCAD loads matching catalogs
from the registered GUI language path.
