# Catalog BOM Architecture

## Scope And Principles

Catalog BOM is a directory-based Python workbench for FreeCAD. The current
implementation provides Settings, Add PartNumber, Lookup PartNumber, Place Stock,
Add Material Line, and Generate BOM commands,
plus a standalone Open Catalog manager,
spreadsheet catalog reading/editing, model assignments, typed catalogs, and snapshot
Parts List/Purchase List/Cut Plan reports, plus header-only catalog creation in Settings.

Prefer FreeCAD's built-in document and GUI APIs and the Python standard library.
The workbench has no third-party runtime dependencies. Optional Ruff and Bandit
developer tools run through CI. Keep startup cheap and headless logic separate
from GUI code.

## Catalog Commands And Data Contracts

The catalog contract follows the user's table format on one selected spreadsheet. Model selection and
quantity behavior use the documented defaults. Different schemas and assembly
add-ons require explicit support rather than silent inference.

### Spreadsheet Catalog

The catalog is a selected Spreadsheet::Sheet object in the model document or an
external FreeCAD document. The global selection stores its saved filename and
internal Name in FreeCAD preferences; consuming models retain a native object
reference separately. Both labels and sheet counts are unrestricted. Catalog row
editing is provided in the browser; Settings can create a new header-only file.

Row 1 retains the seven base headers and adds Category, stockLength, stockWidth,
stockHeight, toolingTakeoff, stockRadius, packageSize, and Price. Base headers remain required for legacy reading;
missing additional fields read as empty. Header matching ignores case and punctuation.
packageSize defaults to one when missing/blank and applies only to Part/Standard.
It is a positive finite numeric amount in catalog Unit; count-unit sizes must be
integral. New catalogs/migration include its header; Stock ignores it.
Price is optional nonnegative Decimal metadata: per package for Part/Standard,
per purchase Unit for Stock. Missing prices remain unknown, distinct from zero.
Purchase List pricing follows package rounding/stock allocation, rounds line totals
to two decimal places, and reports a priced subtotal plus unpriced-row count.
Currency, tax, shipping, and exchange rates are deliberately outside this schema.
Column positions are resolved from headers; picker order follows this field list.
The reader uses native Spreadsheet APIs to read populated cells and evaluated
values directly. Lookup sheets and relational joins are no longer used.
PartNumber must be nonempty and unique; remaining values may be blank. Missing
headers, duplicate headers, and invalid PartNumbers are errors. Strict readCatalog
calls reject empty catalogs; Settings, browser loading, and row edits use allowEmpty
so a header-only sheet can be populated or the final row deleted.
No SQLite or external database dependency is used.

createCatalog receives an application and a new .FCStd path. It rejects existing
targets and missing directories, creates a separate document with one Spreadsheet::Sheet
named Catalog and labeled catalog, writes COLUMNS into row 1, validates an empty
table, and saves the document. No part rows or model dependency objects are created.
The helper closes only its new document on failure and never overwrites a file.
Settings selects the result, restores the model's active document if present, and
leaves the created file open even if Settings is canceled. Preferences change only
on Settings Save; created files are not treated as disposable browsed documents.

Type is Part/Standard/Stock, while Category uses slash-separated hierarchy paths.
Explicit migrateCatalog adds new headers, migrates old descriptive Type values to
Category, and sets them to Part without guessing stock classifications. Legacy
stockWith is accepted on read and renamed during migration. Stock-entry forms use
FreeCAD.Units.Quantity to validate positive dimensions and nonnegative kerf, in mm;
plain numbers are interpreted as mm. Catalog writes preserve unchanged formulas.
Stock Unit accepts length units (in/ft/mm/m and other native length units) or legacy
piece/count aliases. Bare stock dimensions and kerf use the length Unit as a default;
explicit dimension units override it. Legacy count-unit stock interprets bare values
as mm. Invalid mass/area units are rejected for Stock.

The planner still allocates whole stock pieces. For a length-unit catalog, purchase
quantity is allocated piece count times stockLength converted into that Unit;
Purchase reports include a separate Stock Pieces column. For pcs/ea, purchase
quantity remains the piece count. Two 8-ft blanks therefore report 16 ft and 2 pieces,
not 2 ft. Stock metadata and part-to-allocation behavior remain unchanged.

### Report Pipeline

bom.py collects each assembly occurrence recursively through owned Group members
and links. Ancestors detect cycles without globally deduplicating repeated instances.
Assigned part containers are terminal demands; assemblies expand children and their
own assignment is excluded unless enabled. Hidden dependency carriers and geometric
features are not extra demand rows. Arrays and scaled links are unsupported.

Catalog enrichment and aggregation use exact PartNumbers. Part and Standard demand
becomes package purchasing quantity after aggregation; material lines retain direct
unit-bearing usage before the same Part/Standard packaging conversion. Stock keeps
its independent blank/length purchasing semantics.
Stock cut demands measure the nested Body Tip at report time via dimensions.measureStock.
Part properties are not created or required. Legacy dimensions are fallback data
with a warning only when geometry is unavailable. Thickness must match the catalog;
width may be reduced by the conservative strip planner.

stock.py retains planCuts for compatibility and uses planPanels for current reports.
Pieces are sorted by area, longest side, and stable input order. A full-width strip
is allocated on the first fitting stock item's remaining length. Lateral waste is
discarded; it is not placed into a second reuse pool. A 90-degree orientation is
tried only if original width exceeds stock width. Cross-cut kerf reduces length;
narrower finished strips also require rip kerf within stock width. Per-end trim
reduces every blank's initial capacity. This is an approximation, not optimal
nesting. Exact stock PartNumbers remain independent.

crosscutKerf returns zero when required length matches the usable stock/offcut
within 1e-7 mm, otherwise it reserves kerf only if the split fits. Both planCuts
and planPanels use it in admission, first-fit selection, and allocation output.
Width-reduction kerf and per-end trim are unaffected. SolverVersion is advanced
so regenerated report metadata identifies the exact-fit behavior.

generateReport writes a native Spreadsheet::Sheet containing Parts List, Purchase List,
or Cut Plan rows plus explicit warnings. Numeric cells remain numeric; text is literal.
No purchased-stock model objects, geometry changes, or allocation links are created.
Demand records capture the container or occurrence Label independently of internal
Name/path. Parts/Purchase aggregation keeps labels as distinct contributor sets,
not grouping keys. Cut rows and warning rows retain their source labels.
Output lengths are converted from internal mm into each item's native length Unit;
non-length units fall back to an explicit Dimension Unit of mm. Purchase grouped
cutoff strings use the same conversion. Parts List and Cut Plan headers no longer
hardcode mm and include a Dimension Unit column.
Report metadata stores scope Name, ReportType, JSON settings, catalog filename
basename/sheet, and solver version; it does not embed the user's catalog directory.
Regeneration is explicit and transactional, using the current model catalog source.
Named profiles are stored in FreeCAD parameter subgroups independently of report objects.
For Part/Standard, package counts are ceil(total required amount / packageSize),
calculated once per catalog key, not rounded separately per occurrence. Decimal
arithmetic aggregates packaging demand to avoid binary floating-point over-rounding.
Purchase List uses Unit=packages and includes required amount/unit, package size,
supplied amount, and surplus. Parts List quantities remain actual demand. Invalid
package metadata is reported as an issue and omitted from purchasing rather than
treated as a valid zero/default result. Catalog form/write validation rejects it.
Legacy Manufacturing/Purchase profile values are mapped to the new names. Purchase
List rows contain cutoff sizes grouped per stock number, and Cut Plan adds width,
orientation, lateral discard, and rip kerf. Parent and part quantities multiply
during traversal; fractional finished Stock cut counts remain unfulfilled.

This release supports conservative 2D full-width strips, not general panel nesting.
Resawing, grain rules, price selection, and offcut inventory remain future stages. Incomplete or
unsupported demands are surfaced as issues, so purchasing counts may be partial.
Tests cover first-fit order, kerf, trim, repeated subassemblies, unit parsing, typed
tabs/categories, profile persistence, regeneration, and unchanged part properties.

readCatalog receives the spreadsheet directly. resolveCatalog reads the configured
or already-linked sheet without mutating the model and returns both the sheet and
parsed rows. loadCatalog remains an explicit convenience that binds when a global
or local source must be persisted. The resolver restores the active model and
closes a newly opened source only if resolution fails. With no global preference,
an existing saved model link is used without a redundant rewrite. GUI dialogs use
the pure resolver; opening Lookup or canceling an assignment dialog does not add
a model dependency.

### Embedded Local Catalog

storeLocalCatalog collects unique PartNumbers from model objects and linked Group
descendants without using shape measurements or quantities. It validates every
required key before writing a managed Spreadsheet::Sheet named catalog, marked
CatalogBOMLocal. Values are literal evaluated copies of used rows, not formulas
or document links. Existing unrelated catalog objects are never overwritten.

The copy and optional model-link replacement share one transaction via saveCatalogSpreadsheet
with transaction management disabled. StoreLocalCatalogDialog exposes a redirect
checkbox. True retargets the workbench link; False preserves the prior source and
dependency. A UseLocalCatalog boolean on the managed sheet distinguishes its stored
existence from activation; legacy snapshots without that flag retain local-first
behavior. activeLocalCatalog applies the flag for loadCatalog/Open Catalog. A remaining
full-catalog dependency aborts only a requested redirection. Global selection is
not changed. The full catalog
is not edited. External geometry dependencies are not removed.

Refresh uses an available configured global source, otherwise the managed local
copy or existing model link. A full source sheet already in the active model is
rejected to avoid leaving an entire catalog behind in a supposedly reduced file.
Native tests save/reopen the shared model after closing the source and verify no
external catalog opening, unused-row leakage, or workbench catalog dependency remains.

selectCatalogSource explicitly changes the link and flag atomically for Use Local/
Use Global actions. Merely opening a browser view does not change them.
CatalogDialog receives the model context separately from its viewed spreadsheet;
LookupDialog's Manage Catalogs opens a catalog-only manager and refreshes lookup
against the active source afterward.

catalogChanges produces a row diff with source/destination snapshots, status, and
changed fields. CatalogTransferDialog defaults New rows checked and conflicts
unchecked; confirmation is required. Global imports are filtered to local/currently
used keys. Exports retain unrelated global rows. applyCatalogChanges rechecks both
snapshots, validates metadata/schema, and writes selected changes in one native
transaction. It preserves untouched formulas, does not delete rows or save files,
and rejects stale previews instead of guessing how to resolve concurrent edits.

### Global Preference And Native Dependencies

preferences.py owns the user-wide selection through FreeCAD.ParamGet at
`User parameter:BaseApp/Preferences/Mod/CatalogBOM`. CatalogFile stores an absolute
saved filename and CatalogSheet stores the spreadsheet's internal Name. All models
use this global choice when catalog commands run; changing it does not rewrite
closed model files. The source must be saved, including a sheet chosen in the
current document. No global preference is represented by a model tree object.

Native dependencies require a document-object owner. model.py maintains an internal
App::FeaturePython carrier, retaining the name CatalogBOMSettings for compatibility,
with CatalogSpreadsheet as App::PropertyXLink and label Catalog BOM dependency.
Its view provider has ShowInTree=False. This is dependency bookkeeping, not the
configuration source. Both owner and source must be saved for an external link;
the native link preserves FreeCAD dependency loading and reference serialization.
Identical bindings do not create repeated transactions. A new or changed binding
is written inside the accepted assignment, material-line, stock-placement, or BOM
report transaction. Canceling a picker leaves the model unchanged. Lookup reads
catalog data without creating a dependency or undo entry. BOM generation commits
its report and any new catalog dependency together, so one Undo reverses both.

SettingsDialog presents current/open documents and sheets and can run without an
active model. It opens the configured source when needed; Browse reuses matching
open files. Save validates the table and preference locator, updates the active
model dependency if its save requirements permit, and sets the global parameters.
An unsaved model can configure an external catalog but must be saved before using
its native dependency. Already open documents are never closed. Dialog-created
unused documents are closed on completion; the saved global source and anything
depended on by existing documents are retained. Cancel does not change preferences.

Legacy model links are used only when no global choice exists. Reading/updating
their carrier hides it; updating the link removes obsolete CatalogPath properties.
documentDependsOn follows native OutList links across document boundaries and
rejects circular external dependencies before a binding write.

### Object Classification And Property Targets

FreeCAD workbench names and tree labels are not sufficient object classifiers.
Part geometry objects such as `Part::Feature`, Part Design bodies
(`PartDesign::Body`), part containers (`App::Part`), assembly containers, and linked
instances (`App::Link`) require distinct treatment. An `App::Part` is a general
container, not proof of an assembly; a body contains features rather than being
an assembly. A face or modeling feature selection is not automatically the
intended catalog target.

The installed FreeCAD 1.1.4 creation code uses Assembly::AssemblyObject for its
built-in assembly. That type and App::Part objects with Type equal to Assembly
are recognized as assemblies. classifyTarget can classify geometry objects for
selection validation, but assignmentKind restricts catalog writes to part containers,
optional assemblies, and marked material containers. Direct Body/feature assignment
is rejected rather than silently promoting to a parent. Existing properties are
never removed from formerly supported targets.
Other groups and assembly add-ons are not inferred from labels or child counts.

GUI assignment selection accepts multiple whole objects in the active document;
other selection commands remain single-target. Subelement selections are rejected.
An individual App::Link is classified by its
recursively linked source, but assignments remain on the selected instance.
Link arrays and unresolved links are rejected. No child traversal or automatic
parent promotion changes the property target.

### Shared Catalog Picker

Settings, Add PartNumber, Lookup PartNumber, Place Stock, Add Material Line, and Generate BOM commands are registered lazily
during workbench initialization. FreeCAD's bundled PySide Qt bindings provide
the dialogs.
The shared picker uses a read-only QStandardItemModel, QTableView, and a custom
QSortFilterProxyModel with sorting, AND-combined per-column substring filters,
and global substring search across any column. Matching is case-insensitive.
Rows show directly evaluated catalog values, including Unit. No external UI
dependency is used. Unit remains display data for ordinary parts/assemblies, but
is copied onto material lines and governs whole-piece versus decimal usage.

CatalogDialog retains its implementation class name but is titled
Add/Change Part Number. It preselects the object's current PartNumber if found
in the catalog. The Add PartNumber toolbar name and command identifier remain
unchanged so existing workbench registration stays compatible.

Add PartNumber validates the selection and checks for `PartNumber` and
`PartQuantity` custom properties. Apply writes the selected catalog key to
`PartNumber` and an editable positive decimal PartQuantity for parts and assemblies.
All use a double spin box. Material lines additionally write Unit and retain
integrality validation for piece-unit usage.

selectedAssignmentTargets validates every selected object before catalog loading,
rejects cross-document/subelement targets, and deduplicates object names. A bulk
CatalogDialog preserves each target's quantity unless Set quantity on all selected
is enabled. assignPartNumbers prevalidates all complete assignments, then writes
them inside one document transaction using assignPartNumber with transaction
management disabled. Recompute/commit happens once; any failure aborts all writes.

New PartNumber properties use App::PropertyString, and PartQuantity uses
App::PropertyFloat. Editable legacy integer/constraint quantities are migrated in
the assignment transaction. Quantities must be positive and finite and start with
the existing value or 1. Existing incompatible, read-only, or
expression-driven properties are rejected, using FreeCAD's ExpressionEngine and
getEditorMode flag list.

Missing properties are added only on Apply, so Cancel leaves the model unchanged.
Both writes share one document transaction, which is aborted on failure. Apply
requires a selected row, writes the target, and closes the picker. Changes become
persistent when the user saves the model.

### Assembly Material Lines

AddMaterialLineCommand requires a source assembly (not an App::Link instance) and
opens CatalogDialog in material-creation mode. Apply creates one App::Part child
with a MaterialLine App::PropertyBool marker, PartNumber and Unit string properties,
and PartQuantity App::PropertyFloat, all under Catalog BOM. No proxy or geometry
is created. Existing line assignments use the same model validation and picker;
parts and optional assemblies also allow positive decimal quantities.

Material usage must be finite and positive with a nonempty Unit. Count aliases
pcs/pc/piece/pieces/ea/each enforce integrality; other unit text allows decimals.
The GUI uses six decimal places for non-count units. No mass/volume interpretation,
conversion, automatic material-row deduplication, or total multiplication is added.
Creation and edits are separate native document transactions, aborted on failure.

Native tests verify two material rows for bulk bolts and glue, without one object
per unit, and editable line quantities. Repeated-assembly occurrence multiplication
was not established by the current probes and is explicitly unverified; consumers
must check native BOM scope and detail options before computing material totals.

### Standalone Catalog Management

OpenCatalogCommand is always available and uses catalog.openCatalog to resolve
the global file/sheet preference without calling model.saveCatalogSpreadsheet.
It requires neither an active model nor a selection, reuses open source documents,
and restores any previous active document after loading. Failed opens clean up
only newly created documents with no existing dependents. Successfully opened
catalogs remain available for editing.

CatalogDialog's explicit catalogOnly mode accepts no model target, hides all
assignment/quantity controls, disables Apply, and guards the apply method itself.
Its CRUD controls, filters, and shared source spreadsheet remain unchanged.
Save Catalog validates the current table and explicitly saves its document;
Close does not roll back row transactions or save implicitly. The model-binding
loader remains separate for assignment and BOM commands.

### Catalog Row Editing

CatalogDialog receives the actual spreadsheet in addition to its entries and model
target. Add Part, Copy Part, Change Part Details, and confirmed Delete edit that captured
sheet, not another file selected later in global preferences. Editing controls
are disabled for browser instances without a spreadsheet reference.

CatalogEntryDialog exposes all fifteen fields, with a controlled Type selector and multiline plain-text
Description. PartNumber is mandatory and unique; other values may be blank.
writeEntry validates the current live table, resolves columns from row-1 headers,
and appends after populated rows or locates an existing row by its original key.
Changed/new cells use literal-text Spreadsheet.set input; unchanged evaluated
values skip writes, preserving their existing formula contents and formatting.
Duplicate keys and missing original rows are rejected. Renaming requires a
confirmation and never rewrites model assignments.

CopyPartDialog exposes only a new PartNumber and an Add action. It copies the
selected live row's other evaluated values through writeEntry, preserving the
original row, then CatalogDialog selects the new row and opens CatalogEntryDialog
in edit mode. Canceling that second dialog does not undo the committed copy.
Copy requires a selected row and uses the existing uniqueness validation.

deleteEntry resolves the live row by key and uses native removeRows with a string
row address. The GUI requires confirmation, default No. Each operation uses a
transaction in the spreadsheet's document, recomputes, validates the resulting
table, and aborts on failure. Native document undo can restore an edited/deleted
row. No catalog file is automatically saved; persistence is the user's normal
FreeCAD Save operation.

After committed edits, the browser rebuilds its read-only model and shared entries
list. Add/Change clear filters and select the saved key; Delete clears selection.
Assignment Apply/Cancel and catalog Save/Delete are independent transactions.
Canceling the browser does not roll back already committed catalog edits. No
catalog edit creates model PartNumber/PartQuantity properties or deletes geometry.

### Lookup And Edit

LookupPartNumberCommand uses the same selectedTarget helper as assignment, so
whole-object selection and active-document rules remain consistent. It requires
a nonempty string PartNumber but does not require editable assignment properties
for viewing. The catalog reader's findEntry helper matches identifiers exactly
and reports unassigned or absent identifiers without changing data.

LookupDialog displays only the matching row's seven catalog fields in a scrollable
read-only form, with selectable, word-wrapped plain-text values. Plain-text mode
prevents catalog content from being interpreted as rich-text markup.
Edit validates property compatibility and editability, then opens CatalogDialog
for the same target and captured spreadsheet. Accepted assignments or committed
catalog edits refresh the detail labels, even if the assignment browser is canceled.
If the key was renamed/deleted, stale fields are cleared and an error is reported.
Closing lookup does
not modify either document. Lookup does not create properties or change quantity.

### Stock Placement And Report Measurements

placement.py creates an App::Part, a PartDesign::Body, and PartDesign::AdditiveBox.
Only PartNumber and floating PartQuantity are added to the container. Board mode
uses catalog width; Panel mode accepts a finished width, while height/radius remain
catalog metadata. Optional stockRadius defaults to zero and uses the catalog Unit
for bare values. Positive radius creates PartDesign::Fillet on the four edges
parallel to Length; edge selection is derived from box vertices, not hardcoded IDs.
Radius must be below half the finished width/height. Geometry creation is transactional.

Place Stock uses a Stock-only CatalogDialog and StockPlacementDialog. It can place
at document root, ignoring current selection. No part or assembly must be selected.
The lower-level placement helper still accepts an optional parent for internal use;
the toolbar does not use it. New geometry has no dimension
properties or allocation links. Toolbar commands use only project-owned icons
resolved from the registered icon directory; they do not depend on names in
FreeCAD's core icon resource collection. Browser editing uses bundled icons and
action-specific tooltips.

### Legacy Dimension Bindings

dimensions.py owns report-time measurement and a legacy dimension-binding helper.
The legacy binding helper remains available programmatically but has no toolbar
command. It requires an App::Part classified as a part. An individual App::Link is
resolved to its source part container; unlike PartNumber assignment, dimensions are
stored on that source, not on the instance. No catalog preference is required.

nestedBody traverses owned part containers and ordinary document groups and requires
exactly one PartDesign::Body. It does not traverse linked children or assemblies.
Ambiguous, absent, or empty/non-solid Body sources are rejected before a transaction.

Length, Width, and Height use App::PropertyLength and native expressions referencing
the Body's internal Name with Tip.Shape.BoundBox.XLength, YLength, and ZLength respectively.
The target is the part container and the source is the nested Body; expressions
must not reference the container's synthetic aggregate Shape, which FreeCAD 1.1.4
does not expose as an expression property. No geometry is copied or transformed.
The Body's Shape includes its placement, so a rotated Body inflates its axis-aligned
bounds. Referencing the final feature through Body.Tip.Shape removes that Body
placement and follows later Tip changes without binding to a particular feature
name. Body, outer part, and link placements do not affect these final-feature
extents. Geometry changes still update on recompute. There is no longest-axis
sorting or automatic stock-axis inference; measurement axes belong to the final
feature geometry, not the assembled part.

All property types, editor modes, and existing expressions are checked before writes.
Compatible unbound properties and the command's own bindings are accepted. Previous
Body.Shape.BoundBox bindings to the same Body/axis are explicitly migrated to
Body.Tip.Shape.BoundBox on rerun; unrelated
expressions are not overwritten. Bindings and additions share one transaction,
which aborts on errors or an invalid target after recompute. Source-document changes
must be saved by the user. The command does not require a new proxy or observer.
All dimensions use the Catalog BOM property group, matching PartNumber and
PartQuantity. loadDimensions calls setGroupOfProperty on existing/new dimensions,
so rerunning it migrates the old Catalog BOM Dimensions category without changing
property identifiers or expression behavior.

Native Assembly BOM custom columns .Length, .Width, and .Height can extract these
properties. BOM output follows FreeCAD's unit and precision formatting, rather than
necessarily retaining full measurement precision. Native tests compare exported
quantities using FreeCAD.Units against the properties' UserString formatting.
The complete workbench property-column names are .PartNumber, .PartQuantity,
.Length, .Width, and .Height. The built-in automatic Quantity counts occurrences
and is distinct from the custom stored PartQuantity; no implicit multiplication
is performed.

### Verification Coverage

Regression tests cover direct-reference validation, name-independent sheet/header parsing, invalid
keys, classifications, instance targeting, existing property compatibility,
quantity rules, transactions, legacy migration, save requirements, and cycle checks.
Optional native smoke tests use temporary FreeCAD documents and offscreen Qt to
verify spreadsheet reads, setting persistence, repeated assignment, real links,
native assembly quantities, filtering, Apply, lookup details, Edit/Cancel refresh,
lookup errors, read-only Edit rejection, command registration, spreadsheet chooser
Save/Cancel, browsed-document cleanup, dependency retention, and external-link
save/reopen after a label rename.
Additional dimension tests cover property conflicts, rollback, nested Body sourcing,
Body and outer part/link rotations, live geometry and Tip changes, legacy binding
migration, and native Assembly BOM property columns. The fix was also validated
against the supplied Leg.FCStd model in memory; its file checksum was unchanged.
Catalog editing tests cover literal identifiers, formula preservation, duplicate
validation, Add/Change forms, rename/delete confirmations, deleting the final row,
source-document undo, failure rollback, and Lookup refresh after catalog edits.
Full on-screen workbench startup
and the user's actual catalog/model remain separate verification requirements.

## Wiki Documentation

The wiki folder contains User-Guide.md as the canonical user guide, plus Home.md,
_Sidebar.md, and _Footer.md as native GitHub Wiki sources and a maintainer README.
GitHub's Wiki is a
separate catalogbom.wiki.git repository; these files are not published by a main
repository push. The user guide is published as a full Wiki page; the architecture
stays under docs and is linked from the Wiki. No duplicate docs guide is maintained. See
[wiki publishing](../wiki/README.md) for initialization and update steps.

## Structure

| Path | Responsibility |
| --- | --- |
| `freecad/catalogbom/__init__.py` | GUI-independent `freecad.catalogbom` namespace package and version (`0.1.0`). |
| `freecad/catalogbom/init_gui.py` | Addon Manager GUI entry point; registers the workbench. |
| `freecad/catalogbom/workbench.py` | GUI workbench class, icon path, and activation hook. |
| `freecad/catalogbom/i18n.py` | Qt translation context for GUI source strings. |
| `freecad/catalogbom/errors.py` | Structured error templates for translatable runtime validation messages. |
| `freecad/catalogbom/commands.py` | Toolbar handlers, Settings dialog, shared picker, lookup detail dialog. |
| `freecad/catalogbom/model.py` | Internal native dependencies, dependency checks, target classification, transactional writes. |
| `freecad/catalogbom/preferences.py` | Standard FreeCAD user-wide workbench catalog preference. |
| `freecad/catalogbom/dimensions.py` | Report-time final-feature measurements and legacy binding compatibility. |
| `freecad/catalogbom/placement.py` | Native board/panel Additive Box and longitudinal-filleting placement. |
| `freecad/catalogbom/catalog.py` | GUI-independent evaluated parsing of the directly linked spreadsheet. |
| `freecad/catalogbom/stock.py` | Pure first-fit-decreasing cross-cut planner in millimeters. |
| `freecad/catalogbom/bom.py` | Occurrence demand collection, purchasing calculations, snapshot reports. |
| `Resources/icons/catalogbom.svg` | Workbench selector icon. |
| `Resources/icons/settings.svg` | Settings toolbar icon. |
| `Resources/icons/lookup.svg` | Lookup PartNumber toolbar icon. |
| `Resources/icons/dimensions.svg` | Project-owned Place Stock icon. |
| `translations/CatalogBOM.ts` | Qt Linguist source template; translated `.qm` locales are not bundled. |
| `translations/catalog_sources.py` | AST-based source collector and Qt catalog updater for UI and error strings. |
| `tests/test_startup.py` | Standard-library startup regression tests. |
| `tests/test_catalog.py` | Catalog and model regressions with simulated APIs. |
| `tests/test_dimensions.py` | Dimension source, property, and transaction regressions. |
| `tests/test_stock.py` | Planner and occurrence/aggregation contract tests. |
| `tests/test_native.py` | Optional native FreeCAD and offscreen Qt integration smoke tests. |
| `pyproject.toml` | Ruff settings and optional developer tool group. |
| `LICENSE-Code` | MIT terms for original code and documentation. |
| `LICENSE-Assets` | MIT terms for project-authored SVG assets. |
| `.github/workflows/tests.yml` | Runs unit tests on Python 3.11/3.14 and Ruff/Bandit on 3.14. |
| `.github/copilot-instructions.md` | Shared Copilot role, coding, and documentation rules. |
| `wiki/User-Guide.md` | Canonical installation, workflow, and troubleshooting Wiki page. |
| `docs/architecture.md` | Implementation structure, constraints, and verification boundaries. |

## Startup And Activation

FreeCAD's Addon Manager discovers the `freecad/catalogbom` package and its
`init_gui.py` GUI entry point. The entry point imports `FreeCADGui` and the
workbench class, then calls `FreeCADGui.addWorkbench()` with an instance. There
are no legacy root-level `Init.py` or `InitGui.py` hooks.

`CatalogBOMWorkbench` inherits from `FreeCADGui.Workbench`. Its `MenuText`,
`ToolTip`, and `Icon` provide selector metadata; `GetClassName()` returns
`Gui::PythonWorkbench`. The icon path is resolved relative to the implementation
module's location, not the working directory.

`Initialize()` imports the GUI commands, registers them, and attaches the Catalog
BOM toolbar and menu. Command and Qt code is not loaded by the GUI registration
hook at startup. No additional command framework is needed.

GUI strings use the `CatalogBOM` Qt translation context. `init_gui.py` registers
the package icon and language search paths before loading the workbench. The
Qt Linguist template is maintained in `translations/CatalogBOM.ts`; a compiled
locale must be supplied as a matching `.qm` file. No non-English translation is
currently included.

## Package Import Boundary

Addon modules are imported through `freecad.catalogbom`, not executed as root
startup scripts. Internal imports are package-relative to avoid claiming the
generic top-level name `catalogbom`. Implementation classes remain in normal
modules, and GUI command imports stay lazy until workbench activation.

## Coding And Extension Boundaries

Use descriptive camelCase variable names for new Python code, with exceptions
for names imposed by FreeCAD and other external APIs. Properly document purpose,
contracts, and non-obvious decisions with docstrings and meaningful comments.
These conventions do not require unrelated renaming of existing code.

The model and catalog modules do not import FreeCADGui or Qt; they receive document
or application objects explicitly. GUI-specific code uses FreeCAD's bundled Qt
bindings. Do not introduce another Qt installation or speculative layers before
an implemented feature needs them.

## Validation

Run from the repository root:

```sh
python3 -m unittest discover -s tests -v
```

Startup coverage includes shared and separate execution namespaces, lazy command
registration, GUI-independent initialization, and SVG validity. Standard Python
runs simulated-API tests and skips native smoke tests when FreeCAD cannot be
imported. CI's Python versions are test environments, not FreeCAD compatibility
claims.

For this Snap installation, run the native smoke tests in an isolated offscreen
process from the repository root:

```sh
env QT_QPA_PLATFORM=offscreen snap run --shell freecad -c 'PYTHONPATH="$PWD:$SNAP/usr/lib:$SNAP/usr/Ext:$PYTHONPATH" exec "$SNAP/bin/python3" -m unittest discover -s tests -p test_native.py -v'
```

The native smoke tests passed with FreeCAD 1.1.4. They do not launch or alter the
user's open GUI session and use only temporary model/catalog files. Normal
on-screen startup, command registration in a real workbench, and the user's
actual catalog still require a separate smoke test.

### Runtime Diagnostic Logs

The local Snap binary supports `--write-log` (the user-directory default) and
`--log-file` (an explicit destination). The documented capture destination is
`$HOME/snap/freecad/common/FreeCAD.log`, outside the repository and independent of
Snap revision directories. No pre-existing log was found in accessible locations;
the configured path is not evidence of a captured GUI startup.

See [the user guide](../wiki/User-Guide.md#capturing-a-startup-log) for launch commands.
Copilot should check file existence and modification time before reading runtime
diagnostics. The startup unit tests do not create a persistent log; their output
remains in the invoking terminal or GitHub Actions job.

## Documentation Maintenance

Update this architecture and [the user guide](../wiki/User-Guide.md) alongside relevant
user-requested implementation changes. Keep architectural decisions here and
user-facing workflows in the guide. Update verification status only when evidence
supports it. See [the README](../README.md) for Git and GitHub setup; publication
metadata has not been configured.

## Licensing

The original project code and documentation use [MIT](../LICENSE-Code), and the
project-authored SVG assets use [MIT](../LICENSE-Assets), copyright (c) 2026 Lukas
Janssen. Copies or substantial incorporations must retain the applicable copyright
and permission notice. Commercial use is permitted without a separate license.
Dependencies such as FreeCAD and bundled Qt remain under their own terms.