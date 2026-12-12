"""Construcción explícita de datasets desde hojas crudas."""

from collections import Counter
from dataclasses import dataclass

from .reader import RawWorkbook


class DatasetBuildError(ValueError):
    """No se puede construir un dataset con la selección de hoja/encabezado indicada."""


@dataclass(frozen=True)
class DatasetColumn:
    id: str
    position: int
    source_label: object
    display_label: str
    has_header: bool
    duplicate_label: bool


@dataclass(frozen=True)
class DatasetRow:
    source_row_number: int
    values: tuple[object, ...]
    original_width: int
    is_blank: bool


@dataclass(frozen=True)
class Dataset:
    source_name: str
    source_format: str
    source_sha256: str
    sheet_name: str
    header_row_number: int
    columns: tuple[DatasetColumn, ...]
    rows: tuple[DatasetRow, ...]
    warnings: tuple[str, ...]

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @property
    def blank_row_count(self) -> int:
        return sum(row.is_blank for row in self.rows)


class DatasetBuilder:
    """Exige hoja y fila de encabezado explícitas; conserva valores y filas originales."""

    @staticmethod
    def _is_empty(value: object) -> bool:
        return value is None or (isinstance(value, str) and not value.strip())

    @classmethod
    def _label_key(cls, value: object) -> str | None:
        if cls._is_empty(value):
            return None
        return str(value).strip().casefold()

    def build(
        self,
        workbook: RawWorkbook,
        sheet_name: str,
        header_row_number: int,
    ) -> Dataset:
        sheet = next((item for item in workbook.sheets if item.name == sheet_name), None)
        if sheet is None:
            raise DatasetBuildError(f"El libro no contiene la hoja {sheet_name!r}.")
        if len(sheet.rows) != len(sheet.row_numbers):
            raise DatasetBuildError(
                "La cantidad de filas y sus referencias de origen no coincide; no se puede garantizar la trazabilidad."
            )
        if any(type(number) is not int or number < 1 for number in sheet.row_numbers):
            raise DatasetBuildError("La hoja contiene números de fila de origen inválidos.")
        if any(
            current <= previous
            for previous, current in zip(sheet.row_numbers, sheet.row_numbers[1:])
        ):
            raise DatasetBuildError("Los números de fila de origen deben ser únicos y crecientes.")
        if type(header_row_number) is not int or header_row_number not in sheet.row_numbers:
            raise DatasetBuildError(
                f"La fila {header_row_number!r} no existe en la hoja {sheet_name!r}."
            )

        header_index = sheet.row_numbers.index(header_row_number)
        header_values = sheet.rows[header_index]
        if not any(not self._is_empty(value) for value in header_values):
            raise DatasetBuildError("La fila seleccionada no contiene ningún encabezado.")

        data_rows = sheet.rows[header_index + 1 :]
        data_row_numbers = sheet.row_numbers[header_index + 1 :]
        last_populated_index = next(
            (
                index
                for index in range(len(data_rows) - 1, -1, -1)
                if any(not self._is_empty(value) for value in data_rows[index])
            ),
            None,
        )
        trailing_blank_row_count = (
            len(data_rows) - last_populated_index - 1
            if last_populated_index is not None
            else len(data_rows)
        )
        if last_populated_index is None:
            data_rows = ()
            data_row_numbers = ()
        elif trailing_blank_row_count:
            data_rows = data_rows[: last_populated_index + 1]
            data_row_numbers = data_row_numbers[: last_populated_index + 1]
        column_count = max(
            len(header_values),
            max((len(row) for row in data_rows), default=0),
        )
        labels = [
            header_values[position] if position < len(header_values) else None
            for position in range(column_count)
        ]
        counts = Counter(
            key for key in (self._label_key(value) for value in labels) if key is not None
        )

        columns = []
        blank_header_count = 0
        duplicate_labels = []
        for position, source_label in enumerate(labels, start=1):
            key = self._label_key(source_label)
            has_header = key is not None
            duplicate = has_header and counts[key] > 1
            if not has_header:
                blank_header_count += 1
                display_label = f"Columna {position} (sin encabezado)"
            else:
                display_label = str(source_label).strip()
                if duplicate:
                    duplicate_labels.append(display_label)
                    display_label = f"{display_label} [duplicada, columna {position}]"
            columns.append(
                DatasetColumn(
                    id=f"column_{position:04d}",
                    position=position,
                    source_label=source_label,
                    display_label=display_label,
                    has_header=has_header,
                    duplicate_label=bool(duplicate),
                )
            )

        rows = tuple(
            DatasetRow(
                source_row_number=row_number,
                values=tuple(values),
                original_width=len(values),
                is_blank=all(self._is_empty(value) for value in values),
            )
            for row_number, values in zip(data_row_numbers, data_rows)
        )

        warnings = []
        if blank_header_count:
            warnings.append(
                f"Se conservaron {blank_header_count} columna(s) sin encabezado con identificadores técnicos."
            )
        if duplicate_labels:
            names = ", ".join(dict.fromkeys(duplicate_labels))
            warnings.append(
                f"Se detectaron etiquetas de columna duplicadas ({names}); no se fusionaron."
            )
        if any(len(row) > len(header_values) for row in data_rows):
            warnings.append(
                "Hay filas con más celdas que la fila de encabezado; las columnas adicionales se conservaron."
            )
        if any(len(row) < len(header_values) for row in data_rows):
            warnings.append(
                "Hay filas con menos celdas que la fila de encabezado; se conservaron sin rellenar ni descartar."
            )
        blank_rows = sum(row.is_blank for row in rows)
        if blank_rows:
            warnings.append(f"Se conservaron {blank_rows} fila(s) vacía(s) después del encabezado.")
        if trailing_blank_row_count:
            warnings.append(
                f"El rango de datos se detectó automáticamente hasta la fila "
                f"{data_row_numbers[-1] if data_row_numbers else header_row_number}; "
                f"se encontraron {trailing_blank_row_count} fila(s) vacía(s) al final. "
                "No se modificó el archivo original."
            )

        return Dataset(
            source_name=workbook.source_name,
            source_format=workbook.source_format,
            source_sha256=workbook.sha256,
            sheet_name=sheet.name,
            header_row_number=header_row_number,
            columns=tuple(columns),
            rows=rows,
            warnings=tuple(warnings),
        )
