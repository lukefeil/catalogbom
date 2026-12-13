# User Guide

[Wiki Home](https://github.com/lukefeil/catalogbom/wiki) |
[Architecture](https://github.com/lukefeil/catalogbom/blob/main/docs/architecture.md)

> Development note: this guide describes the current development checkout;
> material-line functionality may be ahead of the code published on main.

## Contents

- [Installation](#installation)
- [License](#license)
- [Catalog Workflow](#catalog-workflow)
- [Stock Reports](#stock-reports)
- [Place Stock](#place-stock)
- [Opening The Workbench](#opening-the-workbench)
- [Troubleshooting](#troubleshooting)
- [Verification Status](#verification-status)

## Current Capabilities

Catalog BOM provides **Settings**, **Open Catalog**, **Add PartNumber**, **Lookup PartNumber**,
**Place Stock**, **Add Material Line**, **Generate BOM**, and **Store Local Catalog**
in its toolbar and menu. It reads your spreadsheet catalog, displays assigned
catalog entries, and assigns a catalog part number and quantity
to a selected part or assembly. The catalog browser can add, edit, and delete
catalog rows. It generates Manufacturing, Purchase, and Cut Plan spreadsheet reports.
Settings can create a new header-only catalog file.
No additional Python packages are required.
The interface currently ships in English; GUI strings use a Qt translation
context, but no non-English compiled translation is included yet.

Toolbar symbols distinguish the actions: a tag assigns PartNumber, a magnifying
glass looks it up, a green plus adds a material line, a box places stock, a table
generates a BOM, a folder opens the catalog, and tools open Settings. Catalog-row
actions use plus, copy, pencil, and trash symbols. Hover for the command tooltip.

## Catalog Workflow

The catalog format below applies to the spreadsheet selected in Settings. Object
selection and quantity defaults remain as documented; provide a sample model if
your assembly workflow differs from the supported cases.

### Catalog File

Select a spreadsheet in the current model document or in another FreeCAD file.
Its label and internal name can be anything. Settings chooses the actual sheet
and remembers its saved filename and internal name as a global preference; label
changes do not break selection. Models retain native links to the sheet they use.
Other spreadsheets are ignored.
Catalog BOM reads the selected sheet; its browser also provides explicit row-edit
commands. Ordinary lookup and assignment do not modify catalog cells.
Use the following row-1 headers:

| PartNumber | Type | Make | Model | Description | NominalDimensions | Unit | Category | stockLength | stockWidth | stockHeight | toolingTakeoff | stockRadius | packageSize | Price |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| STUD-8 | Stock | Acme | | Stud | 2x4 | ft | Timber/Softwood/Studs | 8 | 1.5 in | 3.5 in | 0.125 in | 0.25 in | | 1.25 |

The seven original headers are still required for legacy reading. Use all twelve
headers for typed categories and stock planning, plus optional stockRadius (zero
when absent/blank), and packageSize for Part/Standard items. New catalogs contain
all fifteen headers, including optional Price. Header matching ignores case, spaces, and
punctuation, and columns are mapped by header rather than fixed cell position.
The picker displays the order above. Values are read directly from the sheet;
there are no lookup tables or ID joins. PartNumber must be nonempty and unique.
Part and Standard stock fields may be blank. Stock entries require positive
stockLength, stockWidth, and stockHeight. Stock Unit can be a length unit such as
in, ft, mm, or m; legacy pcs/ea entries remain supported. Bare dimension values use
the Stock length Unit as their default. Explicit units override it: with Unit=ft,
stockLength=8 and stockWidth=1.5 in mean eight feet long and 1.5 inches wide.
toolingTakeoff follows the same rule and is nonnegative, defaulting to zero if blank;
enter an explicit kerf unit such as 3 mm to avoid ambiguity. Calculations normalize
lengths to millimeters. With legacy pcs/ea, bare dimensions continue to mean mm.
The stockWith spelling is accepted on legacy reads; migration renames it stockWidth.
Fully blank rows are ignored. A sheet containing only the required headers can be selected and opened in the
browser to add its first entry.
Format identifiers as spreadsheet text when leading zeros matter. Spreadsheet
formulas are read as evaluated values.

Type is now Part, Standard, or Stock. Descriptive classifications belong in Category,
using slash-separated paths such as Timber/Softwood/Studs. The browser has three
Type tabs and a Category selector that includes descendants of a selected branch.
Add Part defaults to the active tab; the details form enables stock length/kerf
fields only for Stock. Other catalog editing and assignment behavior is unchanged.

Part and Standard entries have **packageSize**, the amount contained in one
purchased package in the catalog Unit. For example, Unit=pcs with packageSize=100
means a box of 100 pieces; Unit=oz with packageSize=16 means a 16-ounce package.
It must be positive and finite; piece-unit package sizes must be whole numbers.
Blank or missing packageSize defaults to 1 for legacy catalogs. Upgrade Catalog
Schema in Settings adds the column to existing sheets. The field is disabled and
ignored for Stock items.

Price is optional and nonnegative. For Part/Standard it is the price of one
package; for Stock it is the price per catalog purchase Unit (for example per ft,
or per piece for pcs/ea). Use a number without a currency symbol. Blank means
unknown, while zero means free. The Purchase List multiplies purchase quantity by
Price and shows Price / Purchase Unit, Line Total, Pricing Status, a priced subtotal,
and the number of unpriced rows. Line totals round to two decimals. All prices are
assumed to use one currency; no currency conversion, taxes, or shipping are added.

Legacy descriptive Type values remain readable in the Part tab. To migrate explicitly,
select the sheet in Settings and choose Upgrade Catalog Schema, then confirm.
It adds missing headers and moves old classifications into Category while setting
Type to Part. Review each row and choose Part/Standard/Stock as appropriate afterward;
the migration does not infer which legacy items are stock. Save the catalog normally.

Unit is available for display, sorting, column filtering, and global search.
Ordinary part and assembly assignments copy only PartNumber and PartQuantity.
Material lines additionally copy Unit and use it to distinguish whole-piece counts
from decimal-capable usage. No unit conversions are performed.

### Settings

The **Settings** command selects the global catalog spreadsheet used by this
workbench across model documents. It is available even without an active model:

1. Choose the current document or another open document from **Document**.
2. To use a file that is not open, choose the folder button and browse to a
   FreeCAD file. It opens and becomes available in the document menu.
3. Choose a sheet from **Spreadsheet**. Menus show labels and internal names to
   distinguish objects with identical labels.
4. Choose **Save** to validate the table and update the workbench preference.

To start without an existing catalog, choose **Create Catalog** in Settings and
select a new `.FCStd` filename. This creates a separate FreeCAD document with one
spreadsheet labeled `catalog`, containing all fifteen current headers and no rows.
The saved file is selected in the document/sheet menus. Existing files are never
overwritten; use Browse to select an existing catalog instead. A filename entered
without an extension receives `.FCStd` automatically.

Choose Settings' **Save** to make it the global catalog. Then use **Add Part** in
the browser to populate it. Canceling the file dialog creates nothing. Canceling
Settings leaves a successfully created catalog open and saved but does not change
the previous global selection. Creation works without an active model; external
model dependency save requirements still apply when the catalog is later used.
**Upgrade Catalog Schema** is for existing catalogs, not required for a newly
created one.

The catalog document must be saved so its sheet can be found in a later session.
The preference is stored in FreeCAD's user parameter group
`BaseApp/Preferences/Mod/CatalogBOM`, using CatalogFile and CatalogSheet. It is not
stored as a user-editable settings object in the model tree.

Native dependencies are retained separately: each consuming model holds an
internal spreadsheet link, hidden from the normal tree. This helper owns the
FreeCAD document dependency; it is not the global setting. External dependencies
require the model and source documents to be saved. Settings updates the active
model's link when possible; other models add a link only when a catalog-backed
write succeeds, such as Add PartNumber, Add Material Line, Place Stock, or Generate
BOM. Lookup PartNumber is read-only and does not add a link. Canceling an assignment
dialog leaves the model unchanged. With an unsaved model, the global
preference can be saved, but save the model before using an external catalog.
Save the model normally to persist its native dependency to disk.

Cancel leaves the global preference unchanged. Already open documents are not
closed; unused files opened by the dialog are closed on completion. The configured
source remains open after Save. No catalog cells are changed or saved. Circular
native document dependencies are rejected.

Moving the catalog file or deleting its sheet requires reselecting it in Settings.
Saved native links still let FreeCAD load model dependencies when reopening a
model; changing the global preference does not retroactively edit closed files.
Existing model-specific links continue working if no global catalog has been set.
Choose a global catalog once in Settings to migrate, rather than configuring each
model. Existing link carriers are made internal when accessed; obsolete CatalogPath
properties are removed when their native link is updated.

### Store Local Catalog

Choose **Store Local Catalog** with your model active to embed a spreadsheet named
`catalog` containing only unique PartNumbers used in that document, including
material lines, optional assembly assignments, and linked assembly descendants.
Rows contain evaluated literal values rather than formulas linking to the full
catalog. All catalog fields, including Price, are included, but unused rows are not.

The Store dialog shows the number of used unique PartNumbers and existing local
catalog rows. It has **Redirect this document to the local catalog**, checked by
default. Checked switches assignments, lookup, and BOMs to the local snapshot and
changes the internal workbench link to it, removing the external catalog dependency.
Unchecked stores/refreshes the copy but preserves the previously configured source
and dependency; if the document was already using its local copy, it keeps doing so.
An unchecked copy alone does not make an externally dependent file portable.
Global preferences are unchanged. Save the model to
persist the snapshot before sharing it. Refreshing an existing managed snapshot
requires confirmation and can replace its local edits; when the configured global
source is available, refresh uses that source. Missing used PartNumbers abort the
operation rather than create an incomplete snapshot. An unrelated object named
catalog is not overwritten, and a full catalog already stored inside the model
must be moved out before creating a shareable subset.

Open Catalog edits the active local snapshot when selected as the document source;
otherwise it opens the global catalog. Recipients can generate BOMs from an active local
snapshot without your global preferences or catalog file. Other external geometry
links still need their own source files. Additional model references to the full
catalog cause the operation to fail rather than claim the file is independent.
Creation/refresh and link replacement are one undoable transaction; the original
full catalog is not modified or automatically closed.

### Open Catalog

Choose **Open Catalog** in the toolbar or menu to browse and manipulate the global
catalog directly, or the managed local snapshot when it is the active model source.
It works without an active model or tree selection. Configure
the catalog first in Settings; the command then reuses its open document or loads
the saved file. It does not create a model catalog-dependency helper or assign a
PartNumber to any model object.

The catalog-only browser provides the same Part/Standard/Stock tabs, Category
filter, sorting, search, and Add/Copy/Change/Delete actions. Assignment and quantity
controls are not shown. **Save Catalog** writes the catalog document to disk without
closing the browser. **Close** leaves committed row edits in the open document;
it does not discard unsaved catalog edits. Native document undo still applies.
An existing active model is preserved when the source file is opened.

#### Managing Global And Local Catalogs

The catalog-only browser has a **Catalogs** menu. Lookup PartNumber also provides
**Manage Catalogs** to open that manager for the current model.

- **Open Global Catalog / Open Local Copy** changes only the spreadsheet being
   viewed/edited; it does not change the model's active source. The browser title
   identifies the document and sheet.
- **Use Local / Use Global for This Document** explicitly changes its catalog
   source and native dependency. Global user preferences are not changed. Switching
   back to a global file requires the usual saved-document link prerequisites.
- **Import Global Changes into Local** previews rows relevant to the local copy:
   PartNumbers already stored locally or currently used in the model. Unrelated
   private global rows are excluded.
- **Export Local Changes to Global** previews local additions and edits against
   the global catalog. Global-only rows are preserved.

Transfer previews show New, Changed, and Unchanged rows with destination-to-source
field differences. New rows are checked initially; Changed rows must be selected
explicitly to overwrite them, and Unchanged rows are disabled. **Transfer Selected**
asks for confirmation, defaulting to No. Cancel applies nothing. Each transfer is
one undoable destination-document transaction; no rows are deleted automatically,
and neither document is saved to disk automatically. Save the edited destination
normally or use Save Catalog while viewing it.

If either selected source or destination row changes after preview, the operation
is rejected; reopen the preview. Upgrade legacy source Types and destination schema
in Settings first when required. Transferred changed cells are literal evaluated
values; untouched destination cells/formulas are preserved. Catalog edits never
rewrite model PartNumbers. Local/global management requires a model with a stored
local copy for the local actions; global-only browsing remains available without it.

### Add/Change Part Number

The shared picker is titled **Add/Change Part Number**. Open it from the
**Add PartNumber** toolbar command or from **Edit** in the lookup dialog.
If the object already has a PartNumber present in the catalog, that row is
selected initially.

1. Select one or more part containers, optional assembly containers, or existing
   material lines in the active document's tree and choose **Add PartNumber**.
2. If there is no valid selection, show an error.
3. The command checks existing `PartNumber` and `PartQuantity` properties for
   compatible types and editability. Missing properties are created only on Apply.
4. Open a shared catalog picker using the spreadsheet selected in Settings.
5. Browse catalog rows with columns, per-column filters, sorting, and a search bar.
6. Select one catalog entry and choose **Apply** to write its `PartNumber` and
   the quantity to the selected target(s), then close the dialog. Apply is disabled
   until a row is selected. Cancel leaves PartNumber and PartQuantity unchanged.

With multiple selected objects, one catalog PartNumber is applied to all of them.
Each object's current quantity is preserved by default (or 1 if it has no quantity).
Enable **Set quantity on all selected** to apply one entered quantity to every
target. The whole selection is validated first; incompatible or read-only objects
reject the batch rather than being skipped. Changes use one undoable transaction,
and a failed write rolls back the complete batch. Selections from other documents,
faces, and edges are not accepted. Lookup and material creation remain single-target.

Catalog resolution may establish or update the internal dependency before the
picker opens. This bookkeeping can mark the model modified even if the assignment
dialog is canceled; it never creates PartNumber or PartQuantity until Apply.

Click table headers to sort. Each column filter uses a case-insensitive substring;
column filters combine with AND. Global search matches any column and combines
with the column filters. Assignments copy PartNumber and PartQuantity; material
lines also copy Unit.

For parts and assemblies, **Quantity** is editable and accepts positive decimal
values. `PartQuantity` is the property name; Quantity is its
dialog label, not an additional `QTY` property. Assembly assignments remain optional
for compatibility; an assembly need not have a PartNumber to contain material lines.

Quantities initially use an existing valid PartQuantity or 1. New properties use
`App::PropertyString` for PartNumber and `App::PropertyFloat` for PartQuantity,
grouped under **Catalog BOM**. Editable legacy integer quantities are upgraded
transactionally when assigned again. Expression-driven,
read-only, or incompatible properties cause an error rather than being replaced.
Assignments are one undoable document transaction. Save the model to persist them.

### Place Stock

Choose Place Stock with an active document. No selection is required; any current
selection is ignored. It always creates a new top-level part in that document,
containing its own Body and box. The browser opens
on Stock only. Choose a catalog row and Place, then select Board or Panel mode.
Board asks for length and uses catalog width; Panel allows length and width.
Thickness and stockRadius come from the catalog. Explicit input units override
the catalog Unit; bare values use it.

Placement creates an App::Part containing a PartDesign::Body and Additive Box.
The container stores only PartNumber and PartQuantity (initially 1), not copied
stock dimensions or allocation data. stockRadius defaults to zero for sharp edges.
A positive radius adds a native Part Design Fillet on the four edges along Length;
both 0.25 in and 0,25 in are accepted by the native unit parser. Radius must be
less than half the finished width and thickness. Creation is one undoable transaction.
Canceling either placement dialog creates no geometry. Save the model normally.

### Stock Reports

Parts require only PartNumber and PartQuantity. For Stock entries, the report reads
finished dimensions directly from the nested Body's final feature at generation
time, without adding dimension properties. They never hold a purchased stock-piece allocation. Different available
stock lengths must use distinct catalog PartNumbers; the solver does not substitute
another length or a stock family.

Select an assembly or part scope and choose Generate BOM. Choose a named profile,
report kind, and trim allowance at each end of a purchased blank. Assembly PartNumber
assignments are excluded by default to avoid counting both a parent product and its
children; the profile can include them explicitly.

- Parts List reports aggregate required quantities by PartNumber, dimensions,
   Category, and Unit, keeping different cut sizes separate. Part Labels lists
   the contributing container/instance labels without changing that grouping.
- Purchase List reports convert Part/Standard demand and their direct material usage
   into whole packages, rounding up after all occurrences of a PartNumber are summed,
  and calculate whole stock-piece counts for Stock items. A separate Stock Pieces
  column preserves that count; Purchase Quantity uses the catalog Unit. Two 8-ft
   stock pieces show 16 ft and 2 pieces, while pcs/ea stock still shows quantity 2.
   Each material row also lists cutoff sizes grouped under Stock 1, Stock 2, etc.,
   with their part labels, and a Part Labels column for all contributing parts.
- For Part/Standard rows, Unit is packages and Purchase Quantity is the package
   count. Required Quantity/Unit, Package Size, Supplied Quantity, and Surplus show
   the underlying calculation. A requirement of 11 pcs with packageSize=10 gives
   2 packages, 20 pcs supplied, and 9 pcs surplus. Parts List and model quantities
   remain actual usage, not package counts. Stock purchasing is unchanged.
- Cut Plan reports list Stock PartNumber, numbered stock piece, originating assembly
   occurrence, part label, cut length, kerf, and remaining offcut. Numbers exist only in the report.

Report dimensions use the catalog item's length Unit (for example in, ft, or m),
including cutoff sizes, kerf, and remaining lengths. The solver still calculates
internally in mm. Parts List and Cut Plan include a Dimension Unit column. For
non-length item units such as pcs or oz, dimensional values use explicit mm rather
than pretending length can be expressed in counts or weight. Identical grouped
parts may have multiple labels separated by line breaks. Regenerate old reports
to receive the new columns and unit formatting.

For each Stock PartNumber, pieces are sorted by largest area first, then longest
side and stable occurrence order. Each cut tries stock
piece 1's offcut, then piece 2, and so on; a new piece is opened only if none fits.
If the usable stock or offcut length exactly matches the required length, no
cross-cut is needed and the allocation has zero cross-cut kerf. Thus a full 48-inch
board can supply a 48-inch part when end trim is zero. Splits that leave a reusable
remainder still require room for toolingTakeoff, which is deducted from the offcut.
Exact comparisons allow a small floating-point tolerance. Rip kerf remains required
when reducing width, and configured end trim still reduces both ends of every blank.
Regenerate saved reports to update older allocations.

The conservative 2D solver cuts a full-width strip for each finished piece and
discards its lateral leftover width. Only the remaining stock length is reused.
If the original width exceeds stock width, it tries a 90-degree orientation; it
does not otherwise rotate pieces to improve packing. Narrower pieces require
room for rip kerf as well as their width. This is an approximation, not general
panel nesting or an optimum. Thickness must match stock; resawing, grain rules,
miter allowances, offcut inventory, alternate lengths, and price optimization
are not implemented. Unsupported demand is listed under Unfulfilled / Warnings.
Check warnings before purchasing: displayed quantities can be a partial feasible result.

Repeated assembly links are traversed as separate occurrences by our collector,
not inferred from the native BOM's Quantity column. Link arrays and scaled links
are rejected. Material usage multiplies naturally with traversed occurrences;
its catalog Unit must match, and count units remain integral. The cross-cut planner
limits expansion to 100000 pieces per stock ID. Part quantities and parent assembly
quantities multiply during traversal. Stock cut demand must resolve to a whole
piece count; fractional cut counts are reported rather than rounded silently.

Global named profiles remember report kind, end trim, and parent-assignment choice.
The initial Default profile means Purchase List, zero end trim, and assembly
assignments excluded. Only Default appears until you save another profile.
The profile name box is editable: type a name, choose options, and click Save Profile
to store it without generating a report. Generate also saves the current options
under that name. Selecting an existing name reloads its options; saving under the
same name overwrites that preset. Profiles are not different solver algorithms and
do not store scope, catalog selection, prices, or stock allocations.
Each profile is stored in its own FreeCAD user-preference group. Profiles from
older releases are migrated from the legacy JSON setting; invalid legacy data falls
back to the Default profile. Each report spreadsheet stores its own settings, scope
name, catalog filename basename and sheet name, and solver version, without saving
the user's catalog directory. Select that spreadsheet and use Generate BOM again
to regenerate it with its saved settings. Reports are snapshots, not automatically
recomputed stock plans. Save the model normally to persist them; generation is undoable.
Generated reports add no stock-piece objects or part-to-stock-piece links.

### Material Lines

To include bolts, glue, or other bulk materials without creating one model object
per unit:

1. Select the source assembly container, not a linked assembly instance.
2. Choose **Add Material Line**.
3. Select a catalog row with a nonempty Unit and enter the usage quantity.
4. Choose **Apply** to add one geometry-free part container under that assembly.

For example, one BOLT-01 line can store 10 pcs and one GLUE-01 line can store
5.25 oz. They coexist with modeled boards; no bolt geometry is created.
Cancel creates no material object. Each Apply creates a separate material line.

Material lines are marked by a MaterialLine boolean and have PartNumber,
PartQuantity (a floating-point value), and Unit under **Catalog BOM**. Select the
line and use Add PartNumber to change its catalog row or quantity, or Lookup
PartNumber to inspect/edit it. Piece units (`pcs`, `pc`, `piece`, `pieces`, `ea`,
`each`) require whole counts. Other nonempty units allow positive decimals with
up to six places in the picker. Distinguish weight ounces (`oz`) from fluid ounces
in your catalog Unit text; the workbench does not interpret or convert them.

Assembly PartNumber/quantity assignments still work independently, with integer
quantities. Body/feature selections are not catalog targets; choose their owning
part container. Existing properties are not deleted by this change.

Native Assembly BOM columns **.PartNumber**, **.PartQuantity**, and **.Unit** expose
material-line data as separate rows. PartQuantity is usage for one assembly, not
an automatic assembly-wide total. Repeated-assembly totals depend on the native
BOM's scope/options and remain unverified; no automatic multiplier is implemented.
Check occurrence counts before calculating total consumption.

Remove a material line with FreeCAD's tree Delete operation. The catalog browser's
Delete action removes a catalog entry, not an assembly material line. Save the
model normally to persist added/edited lines; creation and assignment are undoable.

### Editing Catalog Entries

The **Add/Change Part Number** browser provides four catalog actions:

- **Add Part** opens a popup containing PartNumber, Type, Make, Model, Description,
   NominalDimensions, and Unit. Enter a unique, nonempty PartNumber and choose
   **Save**; the remaining fields may be blank.
- **Change Part Details** opens the same form for the selected catalog row.
   Changing its PartNumber requires an additional confirmation.
- **Copy Part** prompts only for a new, unique PartNumber. **Add** copies the
   selected row's remaining values, then immediately opens **Change Part Details**
   for the new entry. Canceling the initial prompt creates nothing; canceling the
   details editor leaves the already added copy intact.
- **Delete** removes the selected spreadsheet row after a confirmation dialog
   that defaults to **No**. It does not delete model objects or rewrite their
   stored PartNumber assignments.

Copy, Change, and Delete require a selected row. After adding or changing an entry, the
browser refreshes, clears its search/filters, and selects the saved row. After
deleting the final row, the empty browser still allows Add Part.

These actions modify the actual selected spreadsheet document using native
transactions, separate from the model's **Apply** assignment. Save in the entry
popup commits its catalog edit in memory, not the catalog file on disk. Save the
catalog document normally in FreeCAD to persist the changes; undo catalog edits
in that document. Cancel in the entry popup discards its draft. Cancel in the
outer assignment browser does not undo catalog changes already saved in a popup
or a confirmed deletion.

Form input is stored as literal text, preserving leading zeros and preventing a
description beginning with `=` from becoming a formula. Unchanged existing formula
cells are preserved. Formulas can still be authored directly in the spreadsheet.
Renaming or deleting a PartNumber does not cascade into existing model assignments;
their later lookup can report that the assigned number no longer exists. Reassign
those objects explicitly when required.

### Lookup PartNumber

1. Select one supported part or assembly object in the active model document.
2. Choose **Lookup PartNumber** in the toolbar or menu.
3. The dialog shows just the matching catalog entry's PartNumber, Type, Make,
   Model, Description, NominalDimensions, and Unit as read-only, selectable text.
4. Choose **Edit** to open **Add/Change Part Number** for this same object.
5. Applying an assignment closes the picker and refreshes the lookup details.
   Cancel leaves the assignment unchanged, but any committed catalog edits still
   refresh its details. **Close** dismisses lookup.

Lookup matches the stored PartNumber exactly, including case. An unassigned object
or a number absent from the configured catalog produces an error rather than an
empty dialog. Assign a number through Add PartNumber first if none is present.
Lookup itself does not create properties, alter quantity, or modify the catalog.
Read-only assignment properties can be viewed, but Edit requires editable,
compatible properties. The picker offers both model assignment and the separate
catalog actions described above. If the assigned catalog row was renamed or
deleted, lookup clears stale details and reports the missing PartNumber.

### Legacy Dimension Properties

Load Dimensions is no longer a toolbar action. Current Stock reports read the
single nested Body's final feature at generation time and never create these
properties. Existing dimension properties from older releases are left untouched;
the legacy Python helper can still maintain the following bindings:

| Property | Live expression |
| --- | --- |
| Length | Body.Tip.Shape.BoundBox.XLength |
| Width | Body.Tip.Shape.BoundBox.YLength |
| Height | Body.Tip.Shape.BoundBox.ZLength |

Here Body is the actual nested Body's internal name, and Tip is its current final
feature. Measuring the final feature excludes the Body's placement: a rotated
Body can otherwise have a larger axis-aligned bounding box than its stock geometry.
Properties use FreeCAD's
unit-aware length type and appear under **Catalog BOM**, alongside PartNumber and
PartQuantity, with native
expression bindings, not copied snapshot values. They update on recompute when
the Body's final feature changes, including a change to the Body's Tip. Translating
or rotating the Body, outer part container, or assembly link does not alter these
final-feature measurements. Length means the final feature's X extent, Width its
Y extent, and Height its Z extent; the command
does not automatically choose the longest axis or infer a stud's stock axis.

Selecting an individual assembly link applies the properties to its source part
container, not to the link instance or Body. All instances share those dimensions.
If the source is in another file, save that source document to persist the bindings.
Assemblies, direct Body/feature selections, link arrays, zero or multiple nested
Bodies, and empty/non-solid Bodies are rejected rather than guessed. Nested
assemblies and linked child geometry are not used as dimension sources.

Existing compatible Length/Width/Height properties without expressions can be
bound. Incompatible types, read-only properties, and unrelated expressions are
preserved and reported as errors. Re-running the command on its existing bindings
is supported. Existing bindings to Body.Shape.BoundBox are upgraded to the
placement-independent Body.Tip.Shape.BoundBox expressions when Load Dimensions is
run again. Creation and binding are one undoable transaction; save the part's
document normally to persist them. Removing the source Body can break its expressions.
The legacy helper also moves existing dimension properties from their
old category into Catalog BOM without changing their names.

For older parts that already carry dimension properties, the built-in Assembly BOM
can use columns named **.Length**, **.Width**,
and **.Height**, including the leading dot. Recompute or regenerate the BOM to
pull the properties from part-container rows. The live properties retain exact
geometry values, while BOM output uses FreeCAD's preferred units and display
precision and can be rounded. Check those preferences for fabrication dimensions.

These native Assembly BOM custom-column names still work for existing properties;
newly placed Stock parts require our Parts List for geometry-derived dimensions:

| BOM Column | Object Property |
| --- | --- |
| .PartNumber | PartNumber |
| .PartQuantity | PartQuantity |
| .Length | Length |
| .Width | Width |
| .Height | Height |
| .Unit | Unit on material lines |

The standard **Quantity (auto)** column counts assembly occurrences. It differs
from .PartQuantity, which reads the stored per-object value. The BOM does not
automatically multiply those columns together.

### Supported Selections

Select whole tree objects belonging to the active model document (multiple objects
are supported for Add PartNumber; other selection-based commands require one):

- App::Part container: treated as a part unless its native Type is `Assembly`.
- Built-in FreeCAD `Assembly::AssemblyObject`: treated as an assembly.
- Marked App::Part material line: supports catalog usage quantity and Unit.
- An individual App::Link to a supported object: classified by its source, but
   properties are written on the selected instance, not the shared source.

Faces, edges, sketches, non-solid geometry, link arrays, and multiple selections
are rejected. Bodies and modeling features must be assigned through their owning
part container; existing properties are not automatically moved or removed.
Other assembly add-ons are not automatically recognized. A plain
group or part container is not inferred to be an assembly merely from its label
or child count. Missing paths and malformed catalogs show an error.

The sheet's currently evaluated values are used without saving or modifying
catalog cells. Commands reuse the global catalog if open, otherwise load its file,
resolve the stored internal sheet name, and retain a native model dependency.
The active model is restored after loading. Newly opened files are closed on
failure only if no existing document depends on them. Missing files, sheets, or
unresolved legacy links produce an error directing you to Settings.

## License

Catalog BOM's original code and documentation use the
[MIT License](https://github.com/lukefeil/catalogbom/blob/main/LICENSE-Code), and
project-authored SVG assets use
[MIT](https://github.com/lukefeil/catalogbom/blob/main/LICENSE-Assets), copyright
(c) 2026 Lukas Janssen. You may use, modify, incorporate, distribute, and use it
commercially, provided the copyright and license notices are preserved in copies
or substantial portions. No separate commercial license is required. MIT does not
require a visible application credit or attribution in generated reports.
FreeCAD and other third-party components retain their own licenses.

## Installation

This is the canonical user guide, maintained as wiki/User-Guide.md in the main
repository and published as a native GitHub Wiki page. See
[Wiki publishing](https://github.com/lukefeil/catalogbom/blob/main/wiki/README.md)
for maintainer publication steps.

Install Catalog BOM through FreeCAD's Addon Manager. For a development checkout,
keep the repository intact so FreeCAD can discover `freecad/catalogbom/init_gui.py`.
The implementation is the `freecad.catalogbom` package; there are no legacy root
startup hooks.

This development checkout is already located at
`~/snap/freecad/common/Mod/catalogbom` for the Snap installation.
For other installations, open FreeCAD's Python console and run:

```python
import FreeCAD
print(FreeCAD.getUserAppDataDir())
```

Use the Addon Manager for a normal installation. For manual development, place the
complete repository in the installation's addon/module search location.
Restart FreeCAD after installing the workbench.

## Opening The Workbench

1. Start or restart FreeCAD.
2. Select **Catalog BOM** from the workbench selector.
3. Confirm its toolbar contains **Settings**, **Add PartNumber**,
   **Lookup PartNumber**, **Place Stock**, and **Add Material Line**, then
   select a model object. Generate BOM adds the report workflow described above.

## Troubleshooting

If the workbench does not appear, check the installation path and confirm that
`package.xml` and `freecad/catalogbom/init_gui.py` are present. Restart FreeCAD
after installing or updating the workbench.

For initialization errors, open **View > Panels > Report view** and capture the
error text. Enable FreeCAD logging if a full startup traceback is needed.

### Capturing A Startup Log

No existing FreeCAD log was found in the accessible locations checked on this
development machine. The Report view message alone does not confirm that file
logging is enabled. For a predictable destination, fully exit FreeCAD, then run:

```sh
snap run freecad --log-file "$HOME/snap/freecad/common/FreeCAD.log"
```

The selected log path is `/home/lukefeil/snap/freecad/common/FreeCAD.log` on this
machine. This is an explicit capture destination, not a discovered existing log.
If the Snap launcher does not forward the option, use:

```sh
snap run --shell freecad -c 'exec "$SNAP/usr/bin/FreeCAD" --log-file "$SNAP_USER_COMMON/FreeCAD.log"'
```

After reproducing the error, check the file's modification time and read the
latest entries:

```sh
stat "$HOME/snap/freecad/common/FreeCAD.log"
tail -n 120 "$HOME/snap/freecad/common/FreeCAD.log"
```

FreeCAD also supports `--write-log`, which uses `FreeCAD.log` in its user
directory; an explicit path avoids ambiguity across installations. FreeCAD
runtime logs are separate from this project's unittest output in the terminal.

### Previous Startup Scope Error

A previous `name 'Path' is not defined` startup error was caused by executing a
class definition inside the GUI startup hook with separate global and local
namespaces. The class now lives in an ordinary package module. Ensure the updated
`freecad/catalogbom/init_gui.py` and `freecad/catalogbom/workbench.py` are
installed together, then restart.

## Verification Status

Standard-library tests cover startup, catalog parsing, path handling, and model
assignment with simulated APIs. Additional isolated smoke tests passed using this
installation's FreeCAD 1.1.4 bundled Python: native spreadsheet loading, settings,
part and assembly assignments, link-instance isolation, and offscreen Qt picker
filtering and Apply. These tests use temporary documents, not your catalog.
Normal on-screen workbench startup and interaction in your running FreeCAD still
need a user smoke test; compatibility with other releases or assembly add-ons is
not established.

For implementation details, see [the architecture](https://github.com/lukefeil/catalogbom/blob/main/docs/architecture.md).
For development checks and GitHub setup, see [the README](https://github.com/lukefeil/catalogbom/blob/main/README.md).