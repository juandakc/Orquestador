"""Conciliación de grupos y linaje de filas fuente."""

from core.analytics.models import AnalysisRequest
from core.ingestion.dataset import Dataset

from .models import AuditFinding, FindingSeverity


class AuditReconciler:
    @classmethod
    def expected_groups(cls, dataset, request, column_indexes, included_row_indexes):
        if not request.group_by:
            return {(): ((), list(included_row_indexes))}
        groups = {}
        for row_index in included_row_indexes:
            row = dataset.rows[row_index]
            dimensions = tuple(
                row.values[column_indexes[column_id]]
                if column_indexes[column_id] < len(row.values)
                else None
                for column_id in request.group_by
            )
            key = tuple(cls.dimension_identity(value) for value in dimensions)
            if key not in groups:
                named_dimensions = tuple(zip(request.group_by, dimensions))
                groups[key] = [named_dimensions, []]
            groups[key][1].append(row_index)
        return {
            key: (tuple(dimensions), row_indexes)
            for key, (dimensions, row_indexes) in groups.items()
        }

    @staticmethod
    def dimension_identity(value):
        return type(value).__name__, repr(value)

    @classmethod
    def index_result_records(cls, records, request, findings):
        groups = {}
        totals = []
        for record in records:
            if type(record.is_grand_total) is not bool:
                findings.append(AuditFinding(
                    "ANALYSIS_RECORDS_INVALID",
                    FindingSeverity.BLOCKING,
                    "Un registro contiene un indicador de total general inválido.",
                ))
                continue
            if not isinstance(record.source_row_numbers, tuple) or any(
                type(number) is not int or number < 1
                for number in record.source_row_numbers
            ):
                findings.append(AuditFinding(
                    "ROW_LINEAGE_STRUCTURE_INVALID",
                    FindingSeverity.BLOCKING,
                    "Un registro contiene números de fila con estructura o tipo inválido.",
                ))
                continue
            if not isinstance(record.dimensions, tuple) or any(
                not isinstance(item, tuple)
                or len(item) != 2
                or not isinstance(item[0], str)
                for item in record.dimensions
            ):
                findings.append(AuditFinding(
                    "GROUP_DIMENSION_MISMATCH",
                    FindingSeverity.BLOCKING,
                    "Un registro contiene dimensiones con estructura inválida.",
                ))
                continue
            if record.is_grand_total:
                totals.append(record)
                continue
            actual_ids = tuple(column_id for column_id, _ in record.dimensions)
            if actual_ids != request.group_by:
                findings.append(AuditFinding(
                    "GROUP_DIMENSION_MISMATCH",
                    FindingSeverity.BLOCKING,
                    "Las dimensiones de un grupo no coinciden con las columnas solicitadas.",
                ))
                continue
            key = tuple(
                cls.dimension_identity(value) for _, value in record.dimensions
            )
            if key in groups:
                findings.append(AuditFinding(
                    "GROUP_DUPLICATED",
                    FindingSeverity.BLOCKING,
                    "El resultado contiene más de un registro para el mismo grupo.",
                ))
                continue
            groups[key] = record
        return groups, totals

    @classmethod
    def check_group_coverage(
        cls,
        dataset,
        request,
        expected_groups,
        actual_groups,
        grand_totals,
        findings,
        included_row_indexes,
    ):
        expected_keys = set(expected_groups)
        actual_keys = set(actual_groups)
        if expected_keys - actual_keys:
            findings.append(AuditFinding(
                "GROUP_MISSING",
                FindingSeverity.BLOCKING,
                "Faltan grupos que sí existen en las filas fuente.",
            ))
        if actual_keys - expected_keys:
            findings.append(AuditFinding(
                "GROUP_UNEXPECTED",
                FindingSeverity.BLOCKING,
                "El resultado contiene grupos que no existen en las filas fuente.",
            ))

        expected_rows = tuple(
            dataset.rows[index].source_row_number for index in included_row_indexes
        )
        actual_rows = [
            row_number
            for record in actual_groups.values()
            for row_number in record.source_row_numbers
        ]
        seen = set()
        duplicated = []
        for row_number in actual_rows:
            if row_number in seen:
                duplicated.append(row_number)
            seen.add(row_number)
        unknown = set(actual_rows) - set(expected_rows)
        missing = set(expected_rows) - set(actual_rows)
        if duplicated:
            findings.append(AuditFinding(
                "ROW_LINEAGE_DUPLICATED",
                FindingSeverity.BLOCKING,
                "Una o más filas fuente aparecen en más de un grupo.",
                tuple(sorted(set(duplicated))),
            ))
        if missing or unknown:
            findings.append(AuditFinding(
                "ROW_LINEAGE_MISMATCH",
                FindingSeverity.BLOCKING,
                "El linaje de grupos no cubre exactamente las filas fuente incluidas.",
                tuple(sorted(missing | unknown)),
            ))

        source_rows_by_number = {
            row.source_row_number: row for row in dataset.rows
        }
        column_indexes = {
            column.id: index for index, column in enumerate(dataset.columns)
        }
        for record in actual_groups.values():
            mismatched_rows = []
            for column_id, expected_value in record.dimensions:
                column_index = column_indexes[column_id]
                for row_number in record.source_row_numbers:
                    source_row = source_rows_by_number.get(row_number)
                    if source_row is None:
                        continue
                    actual_value = (
                        source_row.values[column_index]
                        if column_index < len(source_row.values)
                        else None
                    )
                    if cls.dimension_identity(actual_value) != cls.dimension_identity(expected_value):
                        mismatched_rows.append(row_number)
            if mismatched_rows:
                findings.append(AuditFinding(
                    "GROUP_DIMENSION_MISMATCH",
                    FindingSeverity.BLOCKING,
                    "Las dimensiones declaradas para un grupo no coinciden con sus filas fuente.",
                    tuple(sorted(set(mismatched_rows))),
                ))

        for key in expected_keys & actual_keys:
            dimensions, row_indexes = expected_groups[key]
            record = actual_groups[key]
            expected_numbers = tuple(
                dataset.rows[index].source_row_number for index in row_indexes
            )
            if record.dimensions != dimensions:
                findings.append(AuditFinding(
                    "GROUP_DIMENSION_MISMATCH",
                    FindingSeverity.BLOCKING,
                    f"Las dimensiones del grupo {dimensions!r} no coinciden con los datos fuente.",
                    expected_numbers,
                ))
            if record.source_row_numbers != expected_numbers:
                findings.append(AuditFinding(
                    "ROW_LINEAGE_MISMATCH",
                    FindingSeverity.BLOCKING,
                    f"Las filas fuente del grupo {dimensions!r} no coinciden con el conjunto original.",
                    expected_numbers,
                ))

        if request.include_grand_total:
            if len(grand_totals) != 1:
                findings.append(AuditFinding(
                    "GRAND_TOTAL_MISSING",
                    FindingSeverity.BLOCKING,
                    "La solicitud exige exactamente un total general.",
                ))
            else:
                total = grand_totals[0]
                expected_dimensions = tuple((column_id, None) for column_id in request.group_by)
                if total.dimensions != expected_dimensions:
                    findings.append(AuditFinding(
                        "GRAND_TOTAL_DIMENSION_MISMATCH",
                        FindingSeverity.BLOCKING,
                        "Las dimensiones del total general no tienen la estructura esperada.",
                    ))
                if total.source_row_numbers != expected_rows:
                    findings.append(AuditFinding(
                        "GRAND_TOTAL_LINEAGE_MISMATCH",
                        FindingSeverity.BLOCKING,
                        "El total general no conserva todas las filas fuente.",
                        expected_rows,
                    ))
        elif grand_totals:
            findings.append(AuditFinding(
                "GRAND_TOTAL_UNEXPECTED",
                FindingSeverity.BLOCKING,
                "El resultado incluye un total general que no fue solicitado.",
            ))
