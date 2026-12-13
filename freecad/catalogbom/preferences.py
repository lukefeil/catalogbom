"""Catalog selection stored in FreeCAD's standard, user-wide workbench preferences."""

from pathlib import Path
import json
import math
from urllib.parse import quote, unquote


PREFERENCE_PATH = "User parameter:BaseApp/Preferences/Mod/CatalogBOM"
PROFILE_GROUP = "presets"
DEFAULT_BOM_PROFILE = {"reportType": "Purchase List", "endTrim": 0.0, "includeAssemblies": False}
REPORT_TYPE_ALIASES = {"Manufacturing": "Parts List", "Purchase": "Purchase List"}
REPORT_TYPES = ("Parts List", "Purchase List", "Cut Plan")


def _normalizeBOMProfile(settings):
    if not isinstance(settings, dict):
        return None
    reportType = settings.get("reportType", "Purchase List")
    if isinstance(reportType, str):
        reportType = REPORT_TYPE_ALIASES.get(reportType, reportType)
    else:
        reportType = DEFAULT_BOM_PROFILE["reportType"]
    if reportType not in REPORT_TYPES:
        reportType = DEFAULT_BOM_PROFILE["reportType"]
    try:
        endTrim = float(settings.get("endTrim", 0))
    except (TypeError, ValueError, OverflowError):
        endTrim = 0.0
    if not math.isfinite(endTrim) or endTrim < 0:
        endTrim = 0.0
    includeAssemblies = settings.get("includeAssemblies", False)
    if not isinstance(includeAssemblies, bool):
        includeAssemblies = False
    return {"reportType": reportType, "endTrim": endTrim, "includeAssemblies": includeAssemblies}


def _writeBOMProfile(presetParameters, name, settings):
    profileParameters = presetParameters.GetGroup(quote(name, safe=""))
    profileParameters.SetString("Name", name)
    profileParameters.SetString("reportType", settings["reportType"])
    profileParameters.SetFloat("endTrim", settings["endTrim"])
    profileParameters.SetBool("includeAssemblies", settings["includeAssemblies"])


def getBOMProfiles(application):
    parameters = application.ParamGet(PREFERENCE_PATH)
    presetParameters = parameters.GetGroup(PROFILE_GROUP)
    profiles = {}
    for groupName in presetParameters.GetGroups():
        profileParameters = presetParameters.GetGroup(groupName)
        name = profileParameters.GetString("Name", unquote(groupName)).strip()
        if not name:
            continue
        profiles[name] = _normalizeBOMProfile({
            "reportType": profileParameters.GetString("reportType", DEFAULT_BOM_PROFILE["reportType"]),
            "endTrim": profileParameters.GetFloat("endTrim", DEFAULT_BOM_PROFILE["endTrim"]),
            "includeAssemblies": profileParameters.GetBool("includeAssemblies", DEFAULT_BOM_PROFILE["includeAssemblies"]),
        }) or dict(DEFAULT_BOM_PROFILE)
    legacyText = parameters.GetString("BOMProfiles", "")
    if profiles:
        if legacyText:
            parameters.RemString("BOMProfiles")
        return profiles

    try:
        legacyProfiles = json.loads(legacyText) if legacyText else {}
    except (TypeError, ValueError):
        legacyProfiles = {}
    if isinstance(legacyProfiles, dict):
        for name, settings in legacyProfiles.items():
            if isinstance(name, str) and name.strip():
                normalizedSettings = _normalizeBOMProfile(settings)
                if normalizedSettings is not None:
                    profiles[name.strip()] = normalizedSettings
    if profiles:
        for name, settings in profiles.items():
            _writeBOMProfile(presetParameters, name, settings)
        parameters.RemString("BOMProfiles")
        return profiles
    return {"Default": dict(DEFAULT_BOM_PROFILE)}


def saveBOMProfile(application, name, settings):
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Enter a BOM profile name.")
    normalizedSettings = _normalizeBOMProfile(settings)
    if normalizedSettings is None:
        raise ValueError("BOM profile settings must be an object.")
    parameters = application.ParamGet(PREFERENCE_PATH)
    presetParameters = parameters.GetGroup(PROFILE_GROUP)
    _writeBOMProfile(presetParameters, name.strip(), normalizedSettings)
    parameters.RemString("BOMProfiles")


def getCatalogSelection(application):
    """Return the saved filename and internal sheet name without loading a document."""
    parameters = application.ParamGet(PREFERENCE_PATH)
    return parameters.GetString("CatalogFile", ""), parameters.GetString("CatalogSheet", "")


def validateCatalogSelection(spreadsheet):
    """Validate that the selected object can be restored from a saved file."""
    if spreadsheet is None or not spreadsheet.isDerivedFrom("Spreadsheet::Sheet"):
        raise ValueError("Select a spreadsheet object.")
    if not spreadsheet.Document.FileName:
        raise ValueError("Save the catalog document before storing it as a global preference.")
    catalogFile = Path(spreadsheet.Document.FileName).resolve()
    if not catalogFile.is_file():
        raise ValueError("The saved catalog file is missing. Save the catalog document again.")
    return str(catalogFile), spreadsheet.Name


def saveCatalogSelection(application, spreadsheet):
    """Save the global catalog choice; native dependencies are managed separately."""
    catalogFile, sheetName = validateCatalogSelection(spreadsheet)
    parameters = application.ParamGet(PREFERENCE_PATH)
    parameters.SetString("CatalogFile", catalogFile)
    parameters.SetString("CatalogSheet", sheetName)