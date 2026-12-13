# Translations

`CatalogBOM.ts` is the Qt Linguist source template for the GUI context. The addon
routes visible command and dialog strings through `FreeCAD.Qt.translate` and adds
this directory to FreeCAD's GUI language search path. No translated locale is
currently bundled.

Refresh literal GUI strings with Qt Linguist's `lupdate` and then merge the
structured error templates and model-backed labels:

```sh
lupdate -tr translate -recursive freecad/catalogbom -ts translations/CatalogBOM.ts
python3 -m translations.catalog_sources
```

In Qt Linguist, set the target language and complete the unfinished entries. Compile
a locale for distribution with:

```sh
lrelease translations/CatalogBOM.ts -qm translations/CatalogBOM_<locale>.qm
```

Place the compiled `.qm` files in this directory. FreeCAD loads matching catalogs
from the registered GUI language path.
