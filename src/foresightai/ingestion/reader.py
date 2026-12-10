import json
from pathlib import Path

import pandas as pd


def _validate_jsonl_records(path: Path) -> None:
    """Reject malformed JSONL before any chunks are yielded."""
    with path.open(encoding="utf-8") as dataset:
        for line_number, line in enumerate(dataset, start=1):
            if not line.strip():
                continue

            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Invalid JSONL record at line {line_number}: {exc.msg}"
                ) from exc

            if not isinstance(record, dict):
                raise ValueError(
                    f"Invalid JSONL record at line {line_number}: "
                    "each record must be a JSON object."
                )


def read_dataset_in_chunks(
    path: str | Path,
    chunk_size: int = 5_000,
):
    """
    Read a supported dataset incrementally in chunks.

    Supported formats:
        - JSONL
        - CSV

    Parameters
    ----------
    path:
        Path to the input dataset.

    chunk_size:
        Number of records to load into each chunk.

    Yields
    ------
    pandas.DataFrame
        One chunk of the dataset.

    Raises
    ------
    ValueError
        If the dataset format is unsupported or a JSONL line is malformed.
        Malformed JSONL rejects the entire dataset before any chunks are yielded.
    """

    path = Path(path)

    if not path.exists():
        raise FileNotFoundError(
            f"Dataset not found: {path}"
        )

    if not isinstance(chunk_size, int) or chunk_size <= 0:
        raise ValueError(
            "chunk_size must be a positive integer."
        )

    suffix = path.suffix.lower()

    if suffix == ".jsonl":
        _validate_jsonl_records(path)
        reader = pd.read_json(
            path,
            lines=True,
            chunksize=chunk_size,
        )

    elif suffix == ".csv":
        reader = pd.read_csv(
            path,
            chunksize=chunk_size,
        )

    else:
        raise ValueError(
            f"Unsupported dataset format: {suffix}"
        )

    for chunk in reader:
        yield chunk