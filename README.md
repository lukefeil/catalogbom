# Catalog BOM

A lightweight Python workbench for FreeCAD. Uses FreeCAD's built-in
Python APIs and the Python standard library; no pip dependencies are required.
Settings selects a saved spreadsheet as a global FreeCAD workbench preference.
Each consuming model retains a hidden native link and external dependency when
applicable. Add PartNumber browses
that catalog and assigns PartNumber and PartQuantity to a selected part or native
assembly. The browser supports Add Part, Change Part Details, and confirmed Delete
for catalog rows. Settings can create a new, empty fifteen-column catalog file.
Catalog edits are
undoable in their document; save that document
normally to persist them to disk.
Lookup PartNumber shows the assigned catalog entry; Edit opens the shared
Add/Change Part Number picker for changing the model's assignment.
Open Catalog manages the configured catalog directly without a selected part or
active model, and provides an explicit Save Catalog action.
Store Local Catalog embeds only used rows, with a checkbox to redirect the model
or keep its prior source. The Catalogs menu previews confirmed local/global imports
and exports without silently deleting unrelated rows. Purchase List supports
optional Price metadata and line totals.
Place Stock creates board/panel Part Design geometry, with optional four-edge
lumber rounding from stockRadius. Our solver measures Stock geometry at report
time; only PartNumber and editable PartQuantity are needed on the part container.
Add Material Line creates one non-geometric assembly child for a catalog material,
usage quantity, and Unit. Optional assembly PartNumber assignments remain supported.
Use .PartQuantity and .Unit for usage; automatic repeated-assembly totals are not
implemented by that native-BOM integration. Generate BOM provides our own occurrence
collector and Parts List, Purchase List, and Cut Plan snapshots, including a
conservative 2D full-width-strip allocator that discards lateral waste and reuses
remaining length. Purchase List includes cutoffs grouped by stock item. Resawing
and general nesting remain unsupported.
See the user guide for the supported spreadsheet format and selection rules.
The selected spreadsheet can have any name. It uses PartNumber, Type, Make, Model,
Description, NominalDimensions, Unit, Category, stockLength, stockWidth, stockHeight,
toolingTakeoff, optional stockRadius, packageSize, and Price. Part/Standard purchase totals
round up to packages after aggregation; Stock purchasing is unchanged.
Type is Part/Standard/Stock; Category supports nested paths.
Use Upgrade Catalog Schema in Settings for existing sheets. No lookup sheets are required.

## Documentation

- [User guide](wiki/User-Guide.md)
- [Published user guide](https://github.com/lukefeil/catalogbom/wiki/User-Guide)
- [Architecture](docs/architecture.md)
- [Copilot instructions](.github/copilot-instructions.md)
- [Wiki sources and publishing](wiki/README.md)
- [Changelog](CHANGELOG.md)
- [Contributing](CONTRIBUTING.md)
- [Security policy](SECURITY.md)

## Layout

```text
freecad/
`-- catalogbom/                 # Addon Manager namespace package
	|-- __init__.py             # Implementation package and version
	|-- init_gui.py             # GUI workbench registration entry point
	|-- workbench.py            # GUI workbench class
	|-- i18n.py                 # Qt translation context
	|-- commands.py              # Toolbar commands and Qt dialogs
	|-- model.py                 # Document settings and property assignment
	|-- preferences.py           # User-wide FreeCAD workbench preference
	|-- dimensions.py            # Live nested-Body measurements on part containers
	`-- catalog.py               # Spreadsheet catalog reader
Resources/                       # Shared package icons
translations/                    # Qt Linguist source catalog and locale guidance
tests/                           # Startup, catalog/model, and native smoke checks
package.xml                      # FreeCAD Addon Manager metadata
LICENSE-Code                     # MIT terms for code and documentation
LICENSE-Assets                   # MIT terms for project SVG assets
pyproject.toml                   # Ruff configuration and development tool group
LICENSE-Code                     # MIT terms for code and documentation
LICENSE-Assets                   # MIT terms for project SVG assets
pyproject.toml                   # Ruff configuration and development tool group
.github/workflows/tests.yml      # GitHub Actions checks
```

The workbench uses the `freecad.catalogbom` namespace package. FreeCAD discovers
`freecad/catalogbom/init_gui.py`; there are no legacy root startup hooks. Internal
modules use relative imports so the addon does not claim the global top-level name
`catalogbom`. Load GUI commands inside `CatalogBOMWorkbench.Initialize()` to keep
startup cheap.
Keep headless logic independent of `FreeCADGui`; use FreeCAD's bundled Qt bindings
if a custom interface becomes necessary rather than installing another Qt copy.

## Install In FreeCAD

Catalog BOM is intended to be installable from the official FreeCAD Addon Manager.
Open **Tools > Addon Manager**, find **Catalog BOM**, and install or update it.
Restart FreeCAD after installation, then select **Catalog BOM** in the workbench
selector.

For a manual or source checkout, place this entire repository in the FreeCAD user
`Mod` directory:

- Linux: `~/snap/freecad/common/Mod/catalogbom` for this Snap checkout
- or find another installation's user directory with `FreeCAD.getUserAppDataDir()`

Do not install only the inner `freecad/catalogbom` Python package. Restart FreeCAD
after installing or updating the addon.

## Run In FreeCAD

This checkout is already in the Snap installation's user module directory:
`~/snap/freecad/common/Mod/catalogbom`. Restart FreeCAD and select **Catalog BOM**
in the workbench selector. Use Settings to choose the catalog spreadsheet, then select a
model object and use Add PartNumber. The catalog format is documented in the user
guide.

Save the catalog before choosing it globally, and save the model before using an
external spreadsheet dependency. The preference applies across models without a
visible settings object, while native model dependencies are retained internally.
See the user guide for lifecycle and migration from older model-specific settings.

For other installations, place this entire repository in the user `Mod` directory.
Find the user data directory from FreeCAD's Python console:

```python
import FreeCAD
print(FreeCAD.getUserAppDataDir())
```

Append `Mod/catalogbom` to that directory. Do not install only the inner Python
package. Restart FreeCAD after installing or updating the addon; inspect **View >
Panels > Report view** for startup errors.

## Development Checks

Install the optional quality tools and run the checks from the repository root:

```sh
python3 -m pip install --group dev
python3 -m unittest discover -s tests -v
ruff check freecad tests
bandit -q -r freecad
```

Standard tests simulate FreeCAD APIs; native integration tests are skipped
without FreeCAD's bundled runtime. GitHub Actions runs the unit suite on Python
3.11 and 3.14 and runs Ruff/Bandit on Python 3.14. These checks do not certify
other FreeCAD releases. Real GUI startup and activation require a separate
smoke test in the installed application. Isolated native FreeCAD 1.1.4 and
offscreen Qt checks passed; see the architecture for the native test command.

## License

Catalog BOM's original code and documentation are licensed under the
[MIT License](LICENSE-Code), copyright (c) 2026 Lukas Janssen. Project-authored
SVG icons are separately licensed under the [MIT License for assets](LICENSE-Assets).
Use, modification, incorporation, redistribution, and commercial use are permitted
provided the copyright and license notices are preserved in copies or substantial
portions. A separate paid commercial license is not required. MIT requires notice
preservation, not a visible in-app credit or attribution in generated BOMs.
FreeCAD and third-party components retain their own licenses.

## Git And GitHub

The public repository is `lukefeil/catalogbom` on `main`. For a release, update
`freecad/catalogbom/__init__.py` and `package.xml` together, update the changelog,
run standard and native checks, then publish a matching Git tag and GitHub release.
For Addon Manager indexing, follow the current submission process in the
[FreeCAD Addon Academy](https://freecad.github.io/Addon-Academy/Guides/Publishing/Indexed/).

## FreeCAD References

- [Workbench creation](https://wiki.freecad.org/Workbench_creation)
- [Workbench structure](https://wiki.freecad.org/Workbench_structure)
- [Official Python module template](https://github.com/FreeCAD/FreeCAD/tree/main/src/Mod/TemplatePyMod)
- [Current GUI module loader](https://github.com/FreeCAD/FreeCAD/blob/main/src/Gui/FreeCADGuiInit.py)

The wiki may require browser verification. The scaffold's entry points were
cross-checked against FreeCAD's current published GUI loader and module template.