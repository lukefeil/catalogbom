# Contributing

Catalog BOM is a small, dependency-light FreeCAD Python workbench. Keep changes focused and preserve FreeCAD startup behavior.

## Development

Place a checkout in the FreeCAD user `Mod` directory, restart FreeCAD, and run tests from the repository root:

```sh
python3 -m unittest discover -s tests -v
ruff check freecad tests translations
bandit -q -r freecad
```

Install the optional tools with `python3 -m pip install --group dev` before
running Ruff and Bandit.

Native FreeCAD tests run with offscreen Qt:

```sh
env QT_QPA_PLATFORM=offscreen snap run --shell freecad -c 'PYTHONPATH="$PWD:$SNAP/usr/lib:$SNAP/usr/Ext:$PYTHONPATH" exec "$SNAP/bin/python3" -m unittest discover -s tests -p test_native.py -v'
```

The native command above is specific to the supported Snap layout; use the bundled FreeCAD Python for equivalent checks on another installation.

## Guidelines

- Prefer FreeCAD APIs and the Python standard library.
- Keep headless logic independent of `FreeCADGui`.
- Keep `freecad/catalogbom/init_gui.py` registration-only and GUI imports lazy.
- Keep implementation imports relative to the `freecad.catalogbom` package.
- Add focused tests for implementation and user-visible behavior changes.
- Update `docs/architecture.md` and `wiki/User-Guide.md` when behavior or module responsibilities change.
- Check package metadata and documentation links before a release.
- Route new user-visible GUI strings through `freecad.catalogbom.i18n.translate`.
	Refresh `translations/CatalogBOM.ts` with the Qt Linguist workflow documented
	in `translations/README.md` when adding or changing source strings.
