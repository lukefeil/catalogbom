# Addon Manager Readiness Plan

## Goal

Resolve the package, UI, transaction, privacy, configuration, tooling, and cleanup
findings before submitting Catalog BOM to the FreeCAD Addon Index. Preserve the
workbench's current behavior and test it in both standard Python and FreeCAD's
bundled runtime.

## Execution Rules

- Complete each implementation slice with focused tests before committing it.
- Push each tested feature-fix commit to `main` before starting the next slice.
- Keep unrelated existing changes intact and do not rewrite published history.
- Update `docs/architecture.md` and `wiki/User-Guide.md` alongside behavior changes.
- Verify FreeCAD startup after moving to the `freecad/` package layout.

## Work Items

### 1. Manifest And Package Layout

- [x] Move implementation to `freecad/catalogbom/`; use `freecad/catalogbom/init_gui.py`.
- [x] Remove legacy root `Init.py` and `InitGui.py` after startup tests cover the supported layout.
- [x] Convert internal imports to package-relative imports and update tests/documentation.
- [x] Set canonical metadata name to `CatalogBOM`; give maintainer a valid email; remove the legacy `.` subdirectory override.
- [x] Ensure version, icon, license files, and workbench metadata agree.
- [x] Validate with FreeCAD's `Metadata` parser and startup smoke tests.
- [x] Commit and push this tested slice.

### 2. UI Metadata, Localization, And Qt API

- [x] Add a translation helper and translate user-visible command, workbench, dialog, and message-box text.
- [x] Add the GUI language search path and a `translations/` catalog with source strings.
- [x] Add `CmdType=AlterDoc` to document-mutating commands; mark non-mutating commands appropriately.
- [x] Register the bundled icon directory; remove dependence on core icon resource names and use bundled icons.
- [x] Replace deprecated dialog `exec_()` calls with `exec()` and update Qt test doubles.
- [x] Test command metadata, dialogs, translations' source catalog, and native Qt behavior.
- [x] Commit and push this tested slice.

### 3. Catalog Loading And Undo Boundaries

- [x] Separate catalog resolution/reading from writing the model's native dependency.
- [x] Ensure canceling Add PartNumber/Add Material Line leaves no dependency mutation.
- [x] Ensure Lookup PartNumber does not modify the model or create an undo step.
- [x] Make Generate BOM's dependency and report changes one atomic document transaction.
- [x] Add regression tests for cancel, read-only lookup, undo count, failures, and report undo.
- [x] Commit and push this tested slice.

### 4a. Report Metadata Privacy

- [x] Store only the catalog filename basename in report objects; keep report generation/regeneration functional without embedding user directories.
- [x] Test basename-only report metadata and native report generation/regeneration.
- [x] Commit and push this tested fix.

### 4b. Native BOM Profiles

- [x] Store each BOM profile under its own FreeCAD parameter subgroup.
- [x] Migrate valid legacy JSON profiles and fall back safely to defaults for malformed data.
- [x] Test profile CRUD, migration, corruption recovery, and report regeneration after save/reopen.
- [x] Commit and push this tested fix.

### 5. Packaging, CI, And Cleanup

- [x] Add `pyproject.toml` with Ruff settings and a Ruff/Bandit CI quality job.
- [x] Move the GUI entry-point import above executable path-registration statements to avoid Ruff E402.
- [ ] Run Ruff and Bandit in CI and resolve any remaining findings.
- [x] Add stable exception templates, catalog sources, and regression coverage for text shown through `showError`.
- [x] Split code and asset licensing into `LICENSE-Code` and `LICENSE-Assets`, preserving the existing MIT grant and updating package metadata/README.
- [x] Remove unregistered `LoadDimensionsCommand` and update architecture references.
- [x] Update architecture and user guide for package layout, localization, profiles, transactions, and report metadata.
- [x] Run standard/native suites and metadata checks.
- [x] Commit this tested slice locally.
- [ ] Push this slice and verify the CI quality job; pending GitHub `workflow` scope authorization.

## Final Acceptance

- [x] Addon Manager metadata parses and identifies the `CatalogBOM` workbench from the new layout.
- [x] Standard and native tests pass.
- [ ] FreeCAD GUI startup and workbench activation are verified interactively.
- [ ] CI checks pass on the pushed `main` branch.
- [x] Review the final diff and confirm the worktree is clean.

## External Blockers

- Local `main` is `217e256` with packaging/localization follow-ups `5b8d9bb`, `e0efe87`, and `19d5038`; public `main` remains at `bfcf5d5`.
- GitHub rejected the workflow update because the active token lacks `workflow` scope. The token refresh was not authorized in-browser.
- Ruff and Bandit have not been run locally; the machine has no isolated package runner. CI results require the workflow commit to be pushed.
- The bundled Qt source catalog has no compiled non-English locale. GUI startup and workbench activation have not been verified in the interactive FreeCAD GUI.
