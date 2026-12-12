"""Write-ahead batch journal with a readable JSON backup."""

from __future__ import annotations

import json
import time
from pathlib import Path
from uuid import uuid4

from renamerr.config import data_dir
from renamerr.database import Database
from renamerr.models import PlanOp


class Journal:
    def __init__(
        self,
        database: Database | None = None,
        backup_dir: Path | None = None,
    ) -> None:
        self.database = database or Database()
        self.backup_dir = Path(backup_dir) if backup_dir else data_dir() / "batches"
        self.backup_error: str | None = None
        self.database.initialize()

    def create_batch(self, operations: list[PlanOp], label: str = "Renamerr batch") -> str:
        batch_id = uuid4().hex
        created_at = time.time_ns()
        records = [
            {
                "seq": operation.seq,
                "op": operation.op,
                "src": str(operation.src.resolve()) if operation.src else None,
                "dst": str(operation.dst.resolve()) if operation.dst else None,
                "is_dir": operation.is_dir,
                "state": "pending",
                "group_id": operation.group_id,
                "reasons": operation.reasons,
                "result": operation.result,
            }
            for operation in operations
        ]
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        backup = self.backup_dir / f"{batch_id}.json"
        backup.write_text(
            json.dumps(
                {
                    "id": batch_id,
                    "created_at": created_at,
                    "label": label,
                    "state": "applying",
                    "ops": records,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        with self.database.connection() as connection:
            connection.execute(
                "INSERT INTO batches(id, created_at, label, state) VALUES (?, ?, ?, ?)",
                (batch_id, created_at, label, "applying"),
            )
            connection.executemany(
                """
                INSERT INTO ops(
                    batch_id, seq, op, src, dst, is_dir, state, group_id, reasons, result
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        batch_id, record["seq"], record["op"], record["src"],
                        record["dst"], int(record["is_dir"]), "pending",
                        record["group_id"], json.dumps(record["reasons"]),
                        json.dumps(record["result"]),
                    )
                    for record in records
                ],
            )
        return batch_id

    def mark_operation(
        self, batch_id: str, seq: int, state: str, result: dict[str, object] | None = None
    ) -> None:
        with self.database.connection() as connection:
            cursor = connection.execute(
                "UPDATE ops SET state = ?, result = COALESCE(?, result) "
                "WHERE batch_id = ? AND seq = ?",
                (state, json.dumps(result) if result is not None else None, batch_id, seq),
            )
            if cursor.rowcount != 1:
                raise KeyError(f"Journal operation {batch_id}/{seq} does not exist.")
        try:
            self._refresh_backup(batch_id)
        except Exception as exc:
            self.backup_error = str(exc)

    def mark_batch(self, batch_id: str, state: str) -> None:
        with self.database.connection() as connection:
            cursor = connection.execute(
                "UPDATE batches SET state = ? WHERE id = ?", (state, batch_id)
            )
            if cursor.rowcount != 1:
                raise KeyError(f"Journal batch {batch_id} does not exist.")
        try:
            self._refresh_backup(batch_id)
        except Exception as exc:
            self.backup_error = str(exc)

    def _refresh_backup(self, batch_id: str) -> None:
        with self.database.connection() as connection:
            batch = connection.execute(
                "SELECT * FROM batches WHERE id = ?", (batch_id,)
            ).fetchone()
            rows = connection.execute(
                "SELECT * FROM ops WHERE batch_id = ? ORDER BY seq", (batch_id,)
            ).fetchall()
        if batch is None:
            raise KeyError(batch_id)
        payload = {
            "id": batch["id"],
            "created_at": batch["created_at"],
            "label": batch["label"],
            "state": batch["state"],
            "ops": [
                {
                    "seq": row["seq"], "op": row["op"], "src": row["src"],
                    "dst": row["dst"], "is_dir": bool(row["is_dir"]),
                    "state": row["state"], "group_id": row["group_id"],
                    "reasons": json.loads(row["reasons"]),
                    "result": json.loads(row["result"]),
                }
                for row in rows
            ],
        }
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        backup = self.backup_dir / f"{batch_id}.json"
        temporary = backup.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        temporary.replace(backup)

    def get_batch(self, batch_id: str) -> dict[str, object] | None:
        with self.database.connection() as connection:
            row = connection.execute(
                "SELECT * FROM batches WHERE id = ?", (batch_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_batches(self) -> list[dict[str, object]]:
        with self.database.connection() as connection:
            rows = connection.execute(
                "SELECT * FROM batches ORDER BY created_at DESC, id DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def list_operations(self, batch_id: str) -> list[dict[str, object]]:
        with self.database.connection() as connection:
            rows = connection.execute(
                "SELECT * FROM ops WHERE batch_id = ? ORDER BY seq", (batch_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def batches_in_state(self, state: str) -> list[dict[str, object]]:
        with self.database.connection() as connection:
            rows = connection.execute(
                "SELECT * FROM batches WHERE state = ? ORDER BY created_at", (state,)
            ).fetchall()
        return [dict(row) for row in rows]
