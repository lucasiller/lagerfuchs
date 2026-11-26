"""Etiketten als Datei für Brother P-touch Editor.

Zwei Wege, beide ohne Zusatzsoftware auf dem Server:

  1. LBX – das eigene Layoutformat von P-touch Editor 5/6. Eine .lbx-Datei ist ein ZIP-Archiv
     mit `label.xml` (Layout) und `prop.xml` (Dokumenteigenschaften). Je Artikel entsteht ein
     fertiges Etikett: QR-Code links, rechts Artikelnummer, Bezeichnung und Zusatzzeile.
     Der QR-Code ist ein echtes Barcode-Objekt – P-touch Editor erzeugt ihn selbst aus dem Inhalt.

  2. CSV – eine Datenliste für die Datenbankfunktion von P-touch Editor
     ("Datei → Datenbank → Verbinden"): Ein einmal angelegtes Layout wird mit den Spalten
     verknüpft und für alle Zeilen gedruckt. Dieser Weg funktioniert mit jeder Editor-Version.

Hinweis: Das LBX-Format ist von Brother nicht öffentlich dokumentiert. Der Aufbau hier folgt
dem, was P-touch Editor selbst schreibt; Bandmaße und Ränder gleicht der Editor beim Öffnen an
den gewählten Drucker an.
"""

import csv
import io
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from xml.sax.saxutils import escape, quoteattr

NS = (
    'xmlns:pt="http://schemas.brother.info/ptouch/2007/lbx/main" '
    'xmlns:style="http://schemas.brother.info/ptouch/2007/lbx/style" '
    'xmlns:text="http://schemas.brother.info/ptouch/2007/lbx/text" '
    'xmlns:draw="http://schemas.brother.info/ptouch/2007/lbx/draw" '
    'xmlns:image="http://schemas.brother.info/ptouch/2007/lbx/image" '
    'xmlns:barcode="http://schemas.brother.info/ptouch/2007/lbx/barcode" '
    'xmlns:database="http://schemas.brother.info/ptouch/2007/lbx/database" '
    'xmlns:table="http://schemas.brother.info/ptouch/2007/lbx/table" '
    'xmlns:cable="http://schemas.brother.info/ptouch/2007/lbx/cable"'
)


@dataclass(frozen=True)
class Tape:
    """Bandmaße, wie P-touch Editor sie führt (Angaben in Punkt, 1 pt = 1/72 Zoll)."""

    width_mm: int
    width_pt: float  # Bandbreite
    margin_pt: float  # nicht bedruckbarer Rand oben/unten
    format_id: int  # Kennung des Bandes im Editor
    qr_cell_pt: float  # Kantenlänge eines QR-Moduls


TAPES = {
    12: Tape(12, 33.6, 2.8, 259, 0.8),
    18: Tape(18, 51.0, 3.2, 260, 1.2),
    24: Tape(24, 68.2, 8.4, 261, 1.6),
    36: Tape(36, 102.0, 4.5, 262, 2.4),
}

SIDE_MARGIN_PT = 5.6  # Rand links/rechts (in Bandlaufrichtung)
GAP_PT = 5.0  # Abstand zwischen QR-Code und Text


@dataclass(frozen=True)
class LabelData:
    article_number: str
    name: str
    meta: str  # Zusatzzeile, z. B. "3 m · DAC-Kabel"
    qr_content: str


def _pt(value: float) -> str:
    return f"{round(value, 1):g}pt"


def _object_style(name: str, object_id: int, x: float, y: float, width: float, height: float) -> str:
    return (
        f'<pt:objectStyle x="{_pt(x)}" y="{_pt(y)}" width="{_pt(width)}" height="{_pt(height)}" '
        'backColor="#FFFFFF" backPrintColorNumber="0" ropMode="COPYPEN" angle="0" anchor="TOPLEFT" flip="NONE">'
        '<pt:pen style="NULL" widthX="0.5pt" widthY="0.5pt" color="#000000" printColorNumber="1"/>'
        '<pt:brush style="NULL" color="#000000" printColorNumber="1" id="0"/>'
        f'<pt:expanded objectName={quoteattr(name)} ID="{object_id}" lock="0" templateMergeTarget="LABELLIST" '
        'templateMergeType="NONE" templateMergeID="0" linkStatus="NONE" linkID="0"/>'
        "</pt:objectStyle>"
    )


def _font(size: float, bold: bool) -> str:
    return (
        "<text:ptFontInfo>"
        f'<text:logFont name="Arial" width="0" italic="false" weight="{700 if bold else 400}" charSet="0" '
        'pitchAndFamily="34"/>'
        f'<text:fontExt effect="NOEFFECT" underline="0" strikeout="0" size="{_pt(size)}" orgSize="28.8pt" '
        'textColor="#000000" textPrintColorNumber="1"/>'
        "</text:ptFontInfo>"
    )


def _text(
    name: str, object_id: int, value: str, x: float, y: float, width: float, height: float, size: float, bold: bool
) -> str:
    font = _font(size, bold)
    return (
        "<text:text>"
        + _object_style(name, object_id, x, y, width, height)
        + font
        + '<text:textControl control="FREE" clipFrame="false" aspectNormal="true" shrink="true" autoLF="false" '
        'avoidImage="false"/>'
        '<text:textAlign horizontalAlignment="LEFT" verticalAlignment="CENTER" inLineAlignment="BASELINE"/>'
        f'<text:textStyle vertical="false" nullBlock="false" charSpace="0" lineSpace="0" orgPoint="{_pt(size)}" '
        'combinedChars="false"/>'
        f"<pt:data>{escape(value)}</pt:data>"
        f'<text:stringItem charLen="{len(value)}">{font}</text:stringItem>'
        "</text:text>"
    )


def _qr(object_id: int, content: str, x: float, y: float, size: float, cell: float) -> str:
    return (
        "<barcode:barcode>"
        + _object_style("QR", object_id, x, y, size, size)
        + '<barcode:barcodeStyle protocol="QRCODE" lengths="48" zeroFill="false" barWidth="1.2pt" barRatio="1:3" '
        'humanReadable="false" humanReadableAlignment="LEFT" checkDigit="false" autoLengths="true" margin="false" '
        'sameLengthBar="false" bearerBar="false"/>'
        f'<barcode:qrcodeStyle model="2" eccLevel="15%" cellSize="{_pt(cell)}" mbcs="auto" joint="1" version="auto"/>'
        f"<pt:data>{escape(content)}</pt:data>"
        "</barcode:barcode>"
    )


def _label_xml(label: LabelData, tape: Tape, printer: str) -> str:
    printable = tape.width_pt - 2 * tape.margin_pt
    number_size = round(printable * 0.36, 1)
    name_size = round(printable * 0.24, 1)
    meta_size = round(printable * 0.19, 1)
    # Breite des Textblocks grob aus der längsten Zeile (Arial: Zeichenbreite etwa 0,55 der Schriftgröße)
    text_width = max(
        len(label.article_number) * number_size * 0.62,
        len(label.name) * name_size * 0.52,
        len(label.meta) * meta_size * 0.52,
        40.0,
    )
    text_x = SIDE_MARGIN_PT + printable + GAP_PT
    length = text_x + text_width + SIDE_MARGIN_PT
    top = tape.margin_pt

    objects = [
        _qr(0, label.qr_content, SIDE_MARGIN_PT, top, printable, tape.qr_cell_pt),
        _text("Artikelnummer", 1, label.article_number, text_x, top, text_width, printable * 0.42, number_size, True),
        _text(
            "Bezeichnung", 2, label.name, text_x, top + printable * 0.42, text_width, printable * 0.32, name_size, False
        ),
    ]
    if label.meta:
        objects.append(
            _text(
                "Zusatz", 3, label.meta, text_x, top + printable * 0.74, text_width, printable * 0.26, meta_size, False
            )
        )

    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<pt:document {NS} version="1.5" generator="P-touch Editor 5.2.032 Windows">'
        '<pt:body currentSheet="Sheet 1" direction="LTR">'
        '<style:sheet name="Sheet 1">'
        f'<style:paper media="0" width="{_pt(tape.width_pt)}" height="{_pt(length)}" '
        f'marginLeft="{_pt(SIDE_MARGIN_PT)}" marginTop="{_pt(tape.margin_pt)}" '
        f'marginRight="{_pt(SIDE_MARGIN_PT)}" marginBottom="{_pt(tape.margin_pt)}" '
        'orientation="landscape" autoLength="true" monochromeDisplay="true" printColorDisplay="false" '
        f'printColorsID="0" paperColor="#FFFFFF" paperInk="#000000" split="1" format="{tape.format_id}" '
        f'backgroundTheme="0" printerID="0" printerName={quoteattr(printer)}/>'
        '<style:cutLine regularCut="0pt" freeCut=""/>'
        f'<style:backGround x="{_pt(SIDE_MARGIN_PT)}" y="{_pt(tape.margin_pt)}" '
        f'width="{_pt(length - 2 * SIDE_MARGIN_PT)}" height="{_pt(printable)}" brushStyle="NULL" brushId="0" '
        'userPattern="NONE" userPatternId="0" color="#000000" printColorNumber="1" backColor="#FFFFFF" '
        'backPrintColorNumber="0"/>'
        "<pt:objects>" + "".join(objects) + "</pt:objects>"
        "</style:sheet>"
        "</pt:body>"
        "</pt:document>"
    )


def _prop_xml(title: str) -> str:
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<meta:properties xmlns:meta="http://schemas.brother.info/ptouch/2007/lbx/meta" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/">'
        "<meta:appName>P-touch Editor</meta:appName>"
        f"<dc:title>{escape(title)}</dc:title><dc:subject></dc:subject><dc:creator>Lagerfuchs</dc:creator>"
        "<meta:keyword></meta:keyword><dc:description></dc:description><meta:template></meta:template>"
        f"<dcterms:created>{now}</dcterms:created><dcterms:modified>{now}</dcterms:modified>"
        "<meta:lastPrinted></meta:lastPrinted><meta:modifiedBy>Lagerfuchs</meta:modifiedBy>"
        "<meta:revision>1</meta:revision><meta:editTime>0</meta:editTime><meta:numPages>1</meta:numPages>"
        "<meta:numWords>0</meta:numWords><meta:numChars>0</meta:numChars><meta:security>0</meta:security>"
        "</meta:properties>"
    )


def build_lbx(label: LabelData, tape_mm: int, printer: str = "") -> bytes:
    """Ein Etikett als .lbx-Datei."""
    tape = TAPES.get(tape_mm, TAPES[24])
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("label.xml", _label_xml(label, tape, printer or "Brother PT-P900W"))
        archive.writestr("prop.xml", _prop_xml(label.article_number))
    return buffer.getvalue()


def safe_name(article_number: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in article_number)[:80] or "etikett"


def build_lbx_archive(labels: list[LabelData], tape_mm: int, printer: str = "") -> bytes:
    """Mehrere Etiketten: ein ZIP mit je einer .lbx-Datei pro Artikel."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for label in labels:
            archive.writestr(f"{safe_name(label.article_number)}.lbx", build_lbx(label, tape_mm, printer))
    return buffer.getvalue()


def build_csv(labels: list[LabelData]) -> bytes:
    """Datenliste für die Datenbankfunktion von P-touch Editor.
    Windows-1252 und Semikolon: so liest sie jede Editor-Version ohne Nachfragen ein."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow(["Artikelnummer", "Bezeichnung", "Zusatz", "QR_Inhalt"])
    for label in labels:
        writer.writerow([label.article_number, label.name, label.meta, label.qr_content])
    return buffer.getvalue().encode("cp1252", errors="replace")
