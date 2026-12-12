"""Lectura sin pérdida silenciosa de libros Excel y archivos CSV/TXT."""

import csv
import hashlib
import io
import zipfile
from dataclasses import dataclass
from pathlib import Path
from html.parser import HTMLParser

import openpyxl


class IngestionError(ValueError):
    """El archivo existe, pero no puede leerse como una fuente tabular compatible."""


class IngestionIntegrityError(IngestionError):
    """El archivo cambió o no coincide con la huella de integridad esperada."""


@dataclass(frozen=True)
class RawSheet:
    name: str
    visibility: str
    rows: tuple[tuple[object, ...], ...]
    row_numbers: tuple[int, ...]
    formula_cells: tuple[tuple[int, int], ...] = ()

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @property
    def column_count(self) -> int:
        return max((len(row) for row in self.rows), default=0)


@dataclass(frozen=True)
class RawWorkbook:
    source_name: str
    source_format: str
    sha256: str
    sheets: tuple[RawSheet, ...]
    warnings: tuple[str, ...] = ()


class _HTMLTableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self._table = None
        self._row = None
        self._cell = None
        self._cell_parts = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "table":
            self._table = []
            self._row = None
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in {"td", "th"} and self._row is not None:
            self._cell = tag
            self._cell_parts = []

    def handle_data(self, data):
        if self._cell is not None:
            self._cell_parts.append(data)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in {"td", "th"} and self._cell is not None:
            value = " ".join("".join(self._cell_parts).split())
            self._row.append(value)
            self._cell = None
            self._cell_parts = []
        elif tag == "tr" and self._row is not None:
            if self._row:
                self._table.append(tuple(self._row))
            self._row = None
        elif tag == "table" and self._table is not None:
            if self._table:
                self.tables.append(tuple(self._table))
            self._table = None


class WorkbookReader:
    """Lee datos crudos; no infiere encabezados, convierte tipos ni elimina filas."""

    SUPPORTED_FORMATS = {".xlsx", ".xlsm", ".xls", ".csv", ".txt"}
    HASH_CHUNK_SIZE = 1024 * 1024

    def read(self, path: Path, expected_sha256: str | None = None) -> RawWorkbook:
        source = Path(path).expanduser()
        if not source.is_file():
            raise FileNotFoundError(f"No existe el archivo fuente: {source}")
        suffix = source.suffix.lower()
        if suffix not in self.SUPPORTED_FORMATS:
            supported = ", ".join(sorted(self.SUPPORTED_FORMATS))
            raise IngestionError(
                f"Formato {suffix or '(sin extensión)'} no compatible. Formatos admitidos: {supported}."
            )

        if suffix in {".csv", ".txt"}:
            raw = source.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            self._validate_expected_hash(digest, expected_sha256)
            sheet, warnings = self._read_delimited(source, raw)
            return RawWorkbook(
                source_name=source.name,
                source_format=suffix.lstrip("."),
                sha256=digest,
                sheets=(sheet,),
                warnings=tuple(warnings),
            )
        if suffix == ".xls":
            raw = source.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            self._validate_expected_hash(digest, expected_sha256)
            sheet, warnings = WorkbookReader._read_html_table(source, raw)
            return RawWorkbook(
                source_name=source.name,
                source_format="xls",
                sha256=digest,
                sheets=(sheet,),
                warnings=tuple(warnings),
            )

        digest_before = self._hash_file(source)
        self._validate_expected_hash(digest_before, expected_sha256)
        sheets, warnings = self._read_excel(source)
        digest_after = self._hash_file(source)
        if digest_before != digest_after:
            raise IngestionIntegrityError(
                "El archivo Excel cambió mientras se estaba leyendo; vuelve a importarlo."
            )
        return RawWorkbook(
            source_name=source.name,
            source_format=suffix.lstrip("."),
            sha256=digest_before,
            sheets=tuple(sheets),
            warnings=tuple(warnings),
        )

    @staticmethod
    def _validate_expected_hash(actual: str, expected: str | None) -> None:
        if expected is not None and actual.casefold() != expected.casefold():
            raise IngestionIntegrityError(
                "La huella SHA-256 del archivo no coincide con el registro de origen."
            )

    @classmethod
    def _hash_file(cls, path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as source:
            while chunk := source.read(cls.HASH_CHUNK_SIZE):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _read_html_table(source: Path, raw: bytes) -> tuple[RawSheet, list[str]]:
        warnings = []
        try:
            text = raw.decode("utf-8-sig")
            encoding = "UTF-8"
        except UnicodeDecodeError:
            try:
                text = raw.decode("cp1252")
                encoding = "Windows-1252"
            except UnicodeDecodeError:
                text = raw.decode("latin-1")
                encoding = "ISO-8859-1"

        parser = _HTMLTableParser()
        parser.feed(text)
        parser.close()
        if not parser.tables:
            raise IngestionError(
                "El archivo .xls no contiene una tabla HTML compatible."
            )

        table = max(
            parser.tables,
            key=lambda rows: (
                max((len(row) for row in rows), default=0),
                len(rows),
            ),
        )
        width = max((len(row) for row in table), default=0)
        rows = tuple(
            tuple(row[index] if index < len(row) else "" for index in range(width))
            for row in table
        )
        row_numbers = tuple(range(1, len(rows) + 1))
        if encoding != "UTF-8":
            warnings.append(f"El archivo se interpretó con codificación {encoding}.")
        warnings.append(
            f"Se leyó como exportación HTML .xls: {len(rows)} filas y {width} columnas."
        )
        return (
            RawSheet(
                name=source.stem,
                visibility="visible",
                rows=rows,
                row_numbers=row_numbers,
            ),
            warnings,
        )

    @staticmethod
    def _read_delimited(source: Path, raw: bytes) -> tuple[RawSheet, list[str]]:
        warnings = []
        try:
            text = raw.decode("utf-8-sig")
            encoding = "UTF-8"
        except UnicodeDecodeError:
            try:
                text = raw.decode("cp1252")
                encoding = "Windows-1252"
            except UnicodeDecodeError:
                text = raw.decode("latin-1")
                encoding = "ISO-8859-1"
        if encoding != "UTF-8":
            warnings.append(f"El archivo se interpretó con codificación {encoding}.")

        sample = text[:8192]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;|" + chr(9))
            reader = csv.reader(io.StringIO(text, newline=""), dialect)
        except csv.Error:
            delimiter = max((",", ";", chr(9), "|"), key=sample.count)
            reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
            warnings.append(
                f"No se pudo determinar automáticamente el separador; se utilizó {delimiter!r}."
            )

        rows = []
        row_numbers = []
        previous_line = 0
        for row in reader:
            row_numbers.append(previous_line + 1)
            previous_line = reader.line_num
            rows.append(tuple(row))

        sheet = RawSheet(
            name=source.stem,
            visibility="visible",
            rows=tuple(rows),
            row_numbers=tuple(row_numbers),
        )
        return sheet, warnings

    @staticmethod
    def _read_excel(source: Path) -> tuple[list[RawSheet], list[str]]:
        try:
            workbook = openpyxl.load_workbook(
                source,
                read_only=True,
                data_only=False,
                keep_links=False,
            )
        except (
            OSError,
            ValueError,
            KeyError,
            zipfile.BadZipFile,
            openpyxl.utils.exceptions.InvalidFileException,
        ) as exc:
            raise IngestionError(f"No se pudo abrir el libro Excel: {exc}") from exc

        sheets = []
        warnings = []
        try:
            for worksheet in workbook.worksheets:
                rows = []
                row_numbers = []
                formula_cells = []
                for row_number, values in enumerate(
                    worksheet.iter_rows(values_only=True), start=1
                ):
                    row = tuple(values)
                    rows.append(row)
                    row_numbers.append(row_number)
                    for column_number, value in enumerate(row, start=1):
                        if isinstance(value, str) and value.startswith("="):
                            formula_cells.append((row_number, column_number))
                sheets.append(
                    RawSheet(
                        name=worksheet.title,
                        visibility=worksheet.sheet_state,
                        rows=tuple(rows),
                        row_numbers=tuple(row_numbers),
                        formula_cells=tuple(formula_cells),
                    )
                )
                if formula_cells:
                    warnings.append(
                        f"La hoja {worksheet.title!r} contiene {len(formula_cells)} fórmula(s); "
                        "se conservaron como expresiones y no se calcularon."
                    )
        except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
            raise IngestionError(f"No se pudo leer el contenido del libro Excel: {exc}") from exc
        finally:
            workbook.close()
        return sheets, warnings
