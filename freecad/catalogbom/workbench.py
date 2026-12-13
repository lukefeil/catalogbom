"""GUI workbench implementation, imported only by FreeCAD's GUI startup hook."""

import FreeCADGui


class CatalogBOMWorkbench(FreeCADGui.Workbench):
    MenuText = "Catalog BOM"
    ToolTip = "Catalog and bill of materials workbench"
    Icon = "catalogbom.svg"

    def Initialize(self):
        """Register GUI commands only when the workbench is first activated."""
        from .commands import registerCommands

        commandNames = registerCommands()
        self.appendToolbar("Catalog BOM", commandNames)
        self.appendMenu("Catalog BOM", commandNames)

    def GetClassName(self):
        return "Gui::PythonWorkbench"