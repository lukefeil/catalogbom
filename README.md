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
catalogbom/                    # Installed directly under FreeCAD's Mod directory
|-- Init.py                    # Startup hook; must remain GUI-independent
|-- InitGui.py                 # GUI workbench registration
|-- catalogbom/
|   |-- __init__.py             # Implementation package and version
|   |-- workbench.py            # GUI workbench class
|   |-- commands.py             # Toolbar commands and Qt dialogs
|   |-- model.py                # Document settings and property assignment
|   |-- preferences.py          # User-wide FreeCAD workbench preference
|   |-- dimensions.py           # Live nested-Body measurements on part containers
|   `-- catalog.py              # Spreadsheet catalog reader
|-- Resources/
|   `-- icons/catalogbom.svg    # Workbench icon
|-- tests/                     # Startup, catalog/model, and native smoke checks
|-- package.xml                # FreeCAD Addon Manager metadata
|-- CHANGELOG.md               # Release history
|-- CONTRIBUTING.md            # Development and test guidance
|-- SECURITY.md                # Vulnerability reporting
`-- .github/workflows/tests.yml # GitHub Actions checks
```

`Init.py` and `InitGui.py` are FreeCAD entry points, not ordinary package imports.
Keep class implementations in ordinary package modules: FreeCAD can execute startup
hooks with separate global and local namespaces, unlike a normal module import.
The implementation package and resource layout are conventions, not mandatory
FreeCAD directories. Add command modules under `catalogbom/` when needed and load
GUI commands inside `CatalogBOMWorkbench.Initialize()` to keep startup cheap.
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

Do not install only the inner `catalogbom` Python package. Restart FreeCAD after
changing startup hooks.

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
package. Restart FreeCAD after changing startup hooks; inspect **View > Panels >
Report view** for startup errors.

## Development Checks

From the repository root:

```sh
python3 -m unittest discover -s tests -v
```

The standard tests simulate FreeCAD APIs and check startup, catalog parsing,
settings, and assignment. Native tests are skipped without FreeCAD's runtime.
GitHub Actions runs these checks on Python 3.11
and 3.14. These are scaffold checks, not certification against those versions
of FreeCAD's embedded Python. Real FreeCAD startup and activation require a
separate smoke test in the installed application. Isolated native FreeCAD 1.1.4
and offscreen Qt checks passed; see the architecture for the native test command.

## License

Catalog BOM's original code and documentation are licensed under the
[MIT License](LICENSE), copyright (c) 2026 Lukas Janssen.
Use, modification, incorporation, redistribution, and commercial use are permitted
provided the copyright and license notices are preserved in copies or substantial
portions. A separate paid commercial license is not required. MIT requires notice
preservation, not a visible in-app credit or attribution in generated BOMs.
FreeCAD and third-party components retain their own licenses.

## Git And GitHub

The local Git repository uses the `main` branch. The project license is MIT.
The repository includes `package.xml` metadata for official Addon Manager listing.
Before listing, publish a tagged release and verify that `main` contains the
matching package version and `LICENSE` file.

After reviewing the scaffold, create the first commit:

```sh
git add .
git commit -m "Initialize Catalog BOM workbench scaffold"
```

Create an empty repository named `catalogbom` on GitHub, then connect and push it
(replace `YOUR_ACCOUNT`):

```sh
git remote add origin https://github.com/YOUR_ACCOUNT/catalogbom.git
git push -u origin main
```

## FreeCAD References

- [Workbench creation](https://wiki.freecad.org/Workbench_creation)
- [Workbench structure](https://wiki.freecad.org/Workbench_structure)
- [Official Python module template](https://github.com/FreeCAD/FreeCAD/tree/main/src/Mod/TemplatePyMod)
- [Current GUI module loader](https://github.com/FreeCAD/FreeCAD/blob/main/src/Gui/FreeCADGuiInit.py)

The wiki may require browser verification. The scaffold's entry points were
cross-checked against FreeCAD's current published GUI loader and module template.