import csv
from html import escape
from io import BytesIO, StringIO
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi.responses import Response


def attachment(data, media, name):
    return Response(
        data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'}
    )


def pdf(lines, name, *, letter=False, inline=False, thermal=False, report_header=()):
    from textwrap import wrap

    if thermal:
        lines = [segment for line in lines for segment in (wrap(str(line), 33) or [""])]
    if report_header:
        lines = [segment for line in lines for segment in (wrap(str(line), 104) or [""])]
    capacity = (32 if thermal else 38) - (len(report_header) + 1 if report_header else 0)
    chunks = [lines[i : i + capacity] for i in range(0, len(lines), capacity)] or [[]]
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    pages = []
    for number, chunk in enumerate(chunks, 1):
        page = len(objects) + 1
        pages.append(f"{page} 0 R")
        if thermal:
            stream = ["BT /F1 9 Tf 12 540 Td 15 TL"]
        else:
            stream = ["BT /F1 10 Tf 40 750 Td 18 TL" if letter else "BT /F1 10 Tf 40 796 Td 18 TL"]
        if report_header:
            chunk = [*report_header, f"Página {number} de {len(chunks)}", *chunk]
        for line in chunk:
            clean = (
                str(line)
                .replace("\\", "\\\\")
                .replace("(", "\\(")
                .replace(")", "\\)")
                .replace("\n", " ")
                .replace("\r", " ")
            )
            stream.append(f"({clean[:114]}) Tj T*")
        stream.append("ET")
        payload = "\n".join(stream).encode("cp1252", errors="replace")
        bounds = "227 567" if thermal else "612 792" if letter else "595 842"
        objects += [
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {bounds}] /Resources << /Font << /F1 3 0 R >> >> /Contents {page + 1} 0 R >>".encode(),
            f"<< /Length {len(payload)} >>\nstream\n".encode() + payload + b"\nendstream",
        ]
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(pages)}] /Count {len(pages)} >>".encode()
    data = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, item in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{index} 0 obj\n".encode() + item + b"\nendobj\n"
    start = len(data)
    data += f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode()
    data += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:])
    data += f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF".encode()
    response = attachment(bytes(data), "application/pdf", name + ".pdf")
    if inline:
        response.headers["Content-Disposition"] = f'inline; filename="{name}.pdf"'
    return response


def safe_cell(value):
    text = "" if value is None else str(value)
    return (
        "'" + text
        if isinstance(value, str)
        and (text.startswith(("\t", "\r", "\n")) or text.lstrip().startswith(("=", "+", "-", "@")))
        else text
    )


def csv_export(headers, rows, name):
    data = StringIO(newline="")
    writer = csv.writer(data)
    writer.writerow(headers)
    writer.writerows([safe_cell(value) for value in row] for row in rows)
    return attachment(data.getvalue().encode("utf-8-sig"), "text/csv", name + ".csv")


def xlsx_export(headers, rows, name, *, typed=False):
    spreadsheet = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    relationships = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    package = "http://schemas.openxmlformats.org/package/2006/relationships"
    data = BytesIO()
    with ZipFile(data, "w", ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/sheet.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        )
        z.writestr(
            "_rels/.rels",
            f'<Relationships xmlns="{package}"><Relationship Id="rId1" Type="{relationships}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            f'<Relationships xmlns="{package}"><Relationship Id="rId1" Type="{relationships}/worksheet" Target="sheet.xml"/></Relationships>',
        )
        z.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{spreadsheet}" xmlns:r="{relationships}"><sheets><sheet name="Raíz Beauty" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )

        def xml_text(value):
            return escape(
                "".join(char for char in safe_cell(value) if ord(char) >= 32 or char in "\t\n\r")
            )

        def cell(value):
            if typed and type(value) is int:
                return f'<c t="n"><v>{value}</v></c>'
            return f'<c t="inlineStr"><is><t xml:space="preserve">{xml_text(value)}</t></is></c>'

        values = "".join(
            "<row>" + "".join(cell(value) for value in row) + "</row>" for row in [headers, *rows]
        )
        width = len(headers)
        column, suffix = width, ""
        while column:
            column, index = divmod(column - 1, 26)
            suffix = chr(ord("A") + index) + suffix
        columns = (
            f'<cols><col min="1" max="{width}" width="23" customWidth="1"/></cols>' if typed else ""
        )
        filters = (
            f'<autoFilter ref="A1:{suffix}{len(rows) + 1}"/>' if typed and suffix and rows else ""
        )
        z.writestr(
            "xl/sheet.xml",
            f'<worksheet xmlns="{spreadsheet}">{columns}<sheetData>{values}</sheetData>{filters}</worksheet>',
        )
    return attachment(
        data.getvalue(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        name + ".xlsx",
    )


def money(value):
    return f"{value // 100}.{value % 100:02d}"
