"""GUI workbench implementation, imported only by FreeCAD's GUI startup hook."""

import FreeCADGui

from .i18n import translate


class CatalogBOMWorkbench(FreeCADGui.Workbench):
    MenuText = translate("Catalog BOM")
    ToolTip = translate("Catalog and bill of materials workbench")
    Icon = "catalogbom.svg"

    def Initialize(self):
        """Register GUI commands only when the workbench is first activated."""
        from .commands import registerCommands

        commandNames = registerCommands()
        toolbarName = translate("Catalog BOM")
        self.appendToolbar(toolbarName, commandNames)
        self.appendMenu(toolbarName, commandNames)

    def GetClassName(self):
        return "Gui::PythonWorkbench"