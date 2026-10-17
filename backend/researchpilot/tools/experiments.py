"""Validated, deterministic CPU experiments for small tabular classifiers."""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import math
import shutil
import sys
import tempfile
import time
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sklearn.datasets import load_digits, load_wine
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import KNNImputer, SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder, StandardScaler
from threadpoolctl import threadpool_limits

ModelName = Literal["logistic_regression", "random_forest"]
ImputationName = Literal["median", "knn"]
DatasetName = Literal["wine", "digits", "upload"]
KNN_DISTANCE_LIMITATION = (
    "KNNImputer computes distances on raw feature values before downstream scaling; "
    "features with larger numeric units or ranges may dominate neighbor selection. The results "
    "are a descriptive comparison of these fixed pipelines, not an evaluation of optimized or "
    "scale-normalized KNN imputation."
)
_REPRODUCTION_DISTRIBUTIONS = (
    "numpy",
    "pydantic",
    "pydantic-core",
    "annotated-types",
    "typing-extensions",
    "typing-inspection",
    "scikit-learn",
    "scipy",
    "joblib",
    "threadpoolctl",
    "narwhals",
)


class ExperimentPlan(BaseModel):
    """A deliberately small allowlist of reproducible classification choices."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    dataset: DatasetName = "wine"
    data_path: str | None = None
    target_column: str | None = None
    models: list[ModelName] = Field(
        default_factory=lambda: ["logistic_regression", "random_forest"]
    )
    sample_fractions: list[float] = Field(default_factory=lambda: [0.5, 1.0])
    missing_rates: list[float] = Field(default_factory=lambda: [0.0, 0.2, 0.4])
    imputations: list[ImputationName] = Field(default_factory=lambda: ["median", "knn"])
    seeds: list[int] = Field(default_factory=lambda: [11, 23, 37])
    test_size: float = Field(default=0.25, ge=0.2, le=0.4)

    @field_validator("sample_fractions", "missing_rates")
    @classmethod
    def validate_rates(cls, values: list[float], info: Any) -> list[float]:
        if not values:
            raise ValueError(f"{info.field_name} cannot be empty")
        if any(not math.isfinite(value) for value in values):
            raise ValueError(f"{info.field_name} must contain finite numbers")
        if len(set(values)) != len(values):
            raise ValueError(f"{info.field_name} cannot contain duplicates")
        return values

    @field_validator("seeds")
    @classmethod
    def validate_seeds(cls, values: list[int]) -> list[int]:
        if not values or len(values) > 8:
            raise ValueError("seeds must contain 1 to 8 values")
        if len(set(values)) != len(values):
            raise ValueError("seeds cannot contain duplicates")
        if any(seed < 0 or seed >= 2**32 for seed in values):
            raise ValueError("seeds must be between 0 and 2^32 - 1")
        return values

    @model_validator(mode="after")
    def validate_plan(self) -> ExperimentPlan:
        if not self.models or len(self.models) > 2 or len(set(self.models)) != len(self.models):
            raise ValueError("models must contain one or two unique allowlisted models")
        if (
            len(self.imputations) > 2
            or not self.imputations
            or len(set(self.imputations)) != len(self.imputations)
        ):
            raise ValueError("imputations must contain one or two unique strategies")
        if len(self.sample_fractions) > 4 or any(
            not 0.25 <= value <= 1.0 for value in self.sample_fractions
        ):
            raise ValueError("sample_fractions must contain up to four values from 0.25 to 1.0")
        if len(self.missing_rates) > 4 or any(
            not 0.0 <= value <= 0.5 for value in self.missing_rates
        ):
            raise ValueError("missing_rates must contain up to four values from 0 to 0.5")
        conditions = (
            len(self.models)
            * len(self.sample_fractions)
            * len(self.missing_rates)
            * len(self.imputations)
            * len(self.seeds)
        )
        if conditions > 120:
            raise ValueError("the experiment grid exceeds 120 measured conditions")
        if self.dataset == "upload":
            if not self.data_path or not self.target_column:
                raise ValueError("upload experiments require data_path and target_column")
            if not self.target_column.strip():
                raise ValueError("target_column cannot be blank")
        elif self.data_path is not None or self.target_column is not None:
            raise ValueError("data_path and target_column are only allowed for upload datasets")
        return self


class DatasetValidationError(ValueError):
    """Raised when a dataset cannot be used within the CPU experiment limits."""


class _Dataset:
    def __init__(self, X: np.ndarray, y: np.ndarray, info: dict[str, Any]) -> None:
        self.X = np.asarray(X, dtype=np.float64)
        self.y = np.asarray(y)
        self.info = info


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as temp:
        json.dump(value, temp, ensure_ascii=False, indent=2, allow_nan=False)
        temp.write("\n")
        temp_path = Path(temp.name)
    temp_path.replace(path)


def _load_upload(plan: ExperimentPlan, output_dir: Path) -> _Dataset:
    assert plan.data_path is not None and plan.target_column is not None
    source_path = Path(plan.data_path).expanduser().resolve()
    if not source_path.is_file():
        raise DatasetValidationError("uploaded CSV is not a readable file")
    if source_path.stat().st_size > 8 * 1024 * 1024:
        raise DatasetValidationError("uploaded CSV exceeds the 8 MiB limit")
    try:
        with source_path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            headers = reader.fieldnames or []
            if len(headers) < 3 or len(headers) > 201:
                raise DatasetValidationError(
                    "CSV must have a target and between 2 and 200 feature columns"
                )
            if any(not header or not header.strip() for header in headers) or len(
                set(headers)
            ) != len(headers):
                raise DatasetValidationError("CSV headers must be non-empty and unique")
            if plan.target_column not in headers:
                raise DatasetValidationError("target_column is not present in the CSV")
            feature_names = [header for header in headers if header != plan.target_column]
            rows = list(reader)
    except UnicodeDecodeError as error:
        raise DatasetValidationError("CSV must use UTF-8 encoding") from error
    if not 60 <= len(rows) <= 20_000:
        raise DatasetValidationError("CSV must contain between 60 and 20,000 data rows")
    if any(None in row for row in rows):
        raise DatasetValidationError("CSV rows must have the same number of fields as the header")

    labels: list[str] = []
    features: list[list[float]] = []
    missing_tokens = {"", "na", "n/a", "nan", "null", "none"}
    for line_number, row in enumerate(rows, start=2):
        label = (row.get(plan.target_column) or "").strip()
        if not label:
            raise DatasetValidationError(f"CSV target is missing at line {line_number}")
        labels.append(label)
        values = []
        for name in feature_names:
            raw = (row.get(name) or "").strip()
            if raw.lower() in missing_tokens:
                values.append(float("nan"))
                continue
            try:
                numeric = float(raw)
            except ValueError as error:
                raise DatasetValidationError(
                    "all uploaded feature columns must be numeric"
                ) from error
            if not math.isfinite(numeric):
                raise DatasetValidationError("uploaded features cannot contain infinite values")
            values.append(numeric)
        features.append(values)

    X = np.asarray(features, dtype=np.float64)
    if X.ndim != 2 or not np.isfinite(X).any(axis=0).all():
        raise DatasetValidationError("every feature column must contain at least one numeric value")
    encoder = LabelEncoder()
    y = encoder.fit_transform(labels)
    counts = np.bincount(y)
    if not 2 <= len(encoder.classes_) <= 20:
        raise DatasetValidationError("target must contain between 2 and 20 classes")
    if int(counts.min()) < 8:
        raise DatasetValidationError("each target class must contain at least 8 rows")

    copied_path = output_dir / "uploaded_data.csv"
    if source_path != copied_path.resolve():
        shutil.copyfile(source_path, copied_path)
    source_hash = _sha256(copied_path.read_bytes())
    return _Dataset(
        X,
        y,
        {
            "id": "upload",
            "name": source_path.stem,
            "origin": "user-provided CSV",
            "rows": int(X.shape[0]),
            "features": int(X.shape[1]),
            "classes": int(len(encoder.classes_)),
            "target": plan.target_column,
            "feature_names": feature_names,
            "class_names": [str(value) for value in encoder.classes_],
            "downloaded": False,
            "sha256": source_hash,
        },
    )


def _load_dataset(plan: ExperimentPlan, output_dir: Path) -> _Dataset:
    if plan.dataset == "upload":
        return _load_upload(plan, output_dir)
    if plan.dataset == "wine":
        raw = load_wine()
        name = "Wine recognition dataset"
    elif plan.dataset == "digits":
        raw = load_digits()
        name = "Handwritten digits dataset"
    else:
        raise ValueError(f"Unsupported dataset: {plan.dataset}")
    X = np.asarray(raw.data, dtype=np.float64)
    y = np.asarray(raw.target)
    digest = _sha256(X.tobytes() + y.tobytes())
    return _Dataset(
        X,
        y,
        {
            "id": plan.dataset,
            "name": name,
            "origin": "scikit-learn bundled dataset",
            "rows": int(X.shape[0]),
            "features": int(X.shape[1]),
            "classes": int(len(np.unique(y))),
            "target": "class label",
            "feature_names": [str(value) for value in raw.feature_names],
            "class_names": [str(value) for value in raw.target_names],
            "downloaded": False,
            "sha256": digest,
        },
    )


def _index_digest(indices: np.ndarray) -> str:
    ordered = np.sort(np.asarray(indices, dtype=np.int64))
    return _sha256(ordered.tobytes())


def _nested_subsets(y: np.ndarray, fractions: list[float], seed: int) -> dict[float, np.ndarray]:
    rng = np.random.default_rng(np.random.SeedSequence([seed, 1907]))
    shuffled_by_class = []
    for label in np.unique(y):
        class_indices = np.flatnonzero(y == label)
        shuffled_by_class.append(rng.permutation(class_indices))
    subsets: dict[float, np.ndarray] = {}
    for fraction in sorted(fractions):
        chosen: list[int] = []
        for class_indices in shuffled_by_class:
            count = min(len(class_indices), max(2, int(math.floor(len(class_indices) * fraction))))
            chosen.extend(int(index) for index in class_indices[:count])
        subsets[fraction] = np.asarray(sorted(chosen), dtype=np.int64)
    return subsets


def _masked_features(X: np.ndarray, rate: float, seed: int) -> tuple[np.ndarray, np.ndarray]:
    result = X.copy()
    observed = np.isfinite(result)
    mask = np.zeros(result.shape, dtype=bool)
    if rate == 0.0 or not observed.any():
        return result, mask
    quantized_rate = int(round(rate * 1_000_000))
    rng = np.random.default_rng(np.random.SeedSequence([seed, quantized_rate, 641]))
    mask = (rng.random(result.shape) < rate) & observed
    result[mask] = np.nan
    return result, mask


def _total_missing_fraction(values: np.ndarray) -> float:
    return float(np.isnan(values).sum() / values.size)


def _build_estimator(
    model: ModelName, imputation: ImputationName, seed: int, train_rows: int
) -> Pipeline:
    if imputation == "median":
        imputer = SimpleImputer(strategy="median", keep_empty_features=True)
    elif imputation == "knn":
        imputer = KNNImputer(n_neighbors=min(5, train_rows), keep_empty_features=True)
    else:
        raise ValueError(f"Unsupported imputation: {imputation}")
    if model == "logistic_regression":
        estimator = LogisticRegression(max_iter=1000, random_state=seed)
        scaler: Any = StandardScaler()
    elif model == "random_forest":
        estimator = RandomForestClassifier(n_estimators=100, random_state=seed, n_jobs=1)
        scaler = "passthrough"
    else:
        raise ValueError(f"Unsupported model: {model}")
    return Pipeline([("imputer", imputer), ("scaler", scaler), ("classifier", estimator)])


def experiment_execution_metadata(
    plan: ExperimentPlan | dict[str, Any], *, reconstructed: bool = False
) -> dict[str, Any]:
    """Describe the fixed estimator and timing contract used by the CPU runner."""
    parsed_plan = plan if isinstance(plan, ExperimentPlan) else ExperimentPlan.model_validate(plan)
    estimators = []
    for model in parsed_plan.models:
        for imputation in parsed_plan.imputations:
            pipeline = _build_estimator(model, imputation, seed=0, train_rows=5)
            steps = []
            for name, estimator in pipeline.steps:
                if isinstance(estimator, str):
                    steps.append({"name": name, "value": estimator})
                    continue
                parameters = {}
                for key, value in estimator.get_params(deep=False).items():
                    if key == "random_state":
                        value = "the recorded split seed"
                    elif key == "n_neighbors" and imputation == "knn":
                        value = "min(5, n_train)"
                    parameters[key] = _json_safe_parameter(value)
                steps.append(
                    {
                        "name": name,
                        "class": f"{type(estimator).__module__}.{type(estimator).__name__}",
                        "parameters": parameters,
                    }
                )
            estimators.append(
                {
                    "model": model,
                    "imputation": imputation,
                    "steps": steps,
                    "fit_scope": "training subset only",
                }
            )
    metadata: dict[str, Any] = {
        "runner_contract_version": 1,
        "source": (
            "reconstructed_from_fixed_runner_contract" if reconstructed else "measured_runner"
        ),
        "estimators": estimators,
        "execution": {
            "cpu_threadpool_limit": 1,
            "timed_operations": ["Pipeline.fit(training_subset)", "Pipeline.predict(test_split)"],
            "timing_field": "fit_predict_seconds",
            "timing_includes_both_operations": True,
            "fit_and_predict_timed_separately": False,
        },
    }
    if not reconstructed:
        metadata["python_version"] = sys.version.split()[0]
        metadata["scikit_learn_version"] = importlib.metadata.version("scikit-learn")
    return metadata


def _json_safe_parameter(value: Any) -> Any:
    if isinstance(value, float) and math.isnan(value):
        return "NaN"
    if isinstance(value, tuple):
        return [_json_safe_parameter(item) for item in value]
    if isinstance(value, list):
        return [_json_safe_parameter(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_safe_parameter(item) for key, item in value.items()}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return repr(value)


def _condition_id(row: dict[str, Any]) -> str:
    key = "|".join(
        str(row[field]) for field in ("model", "imputation", "sample_fraction", "missing_rate")
    )
    return "condition-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def _aggregate(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        key = (row["model"], row["imputation"], row["sample_fraction"], row["missing_rate"])
        grouped[key].append(row)
    summaries = []
    for key, values in sorted(grouped.items()):
        model, imputation, sample_fraction, missing_rate = key
        summary: dict[str, Any] = {
            "model": model,
            "imputation": imputation,
            "sample_fraction": sample_fraction,
            "missing_rate": missing_rate,
            "n_seeds": len(values),
        }
        for metric in ("accuracy", "balanced_accuracy", "macro_f1", "fit_predict_seconds"):
            observed = [float(item[metric]) for item in values]
            prefix = "mean_" if metric == "fit_predict_seconds" else "mean_"
            summary[prefix + metric] = float(np.mean(observed))
            if metric != "fit_predict_seconds":
                summary["std_" + metric] = (
                    float(np.std(observed, ddof=1)) if len(observed) > 1 else None
                )
        summary["condition_id"] = _condition_id(summary)
        summaries.append(summary)
    return summaries


def _zero_missing_comparisons(summaries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    baseline = {
        (row["model"], row["imputation"], row["sample_fraction"]): row
        for row in summaries
        if row["missing_rate"] == 0.0
    }
    comparisons = []
    for row in summaries:
        if row["missing_rate"] == 0.0:
            continue
        key = (row["model"], row["imputation"], row["sample_fraction"])
        reference = baseline.get(key)
        if reference is None:
            continue
        comparison = {
            "condition_id": row["condition_id"],
            "baseline_condition_id": reference["condition_id"],
            "model": row["model"],
            "imputation": row["imputation"],
            "sample_fraction": row["sample_fraction"],
            "missing_rate": row["missing_rate"],
        }
        for metric in ("accuracy", "balanced_accuracy", "macro_f1"):
            comparison["delta_" + metric] = row["mean_" + metric] - reference["mean_" + metric]
        comparisons.append(comparison)
    return comparisons


def _result_template(plan: ExperimentPlan, dataset: _Dataset) -> dict[str, Any]:
    limitations = [
        (
            "The fixed holdout is reused across the declared comparison grid; treat comparisons "
            "as descriptive."
        ),
        ("Synthetic missingness is MCAR and may not represent real-world missing-data mechanisms."),
        "No statistical significance test or population-level inference is performed.",
    ]
    if "knn" in plan.imputations:
        limitations.append(KNN_DISTANCE_LIMITATION)
    return {
        "schema_version": 1,
        "status": "running",
        "plan": plan.model_dump(mode="json"),
        "dataset": dataset.info,
        "execution_metadata": experiment_execution_metadata(plan),
        "protocol": {
            "task": "multiclass tabular classification",
            "split": "stratified fixed train/test split per random seed",
            "holdout_test_size": plan.test_size,
            "fixed_holdout_per_seed": True,
            "holdout_reused_for_comparison": len(plan.models)
            * len(plan.sample_fractions)
            * len(plan.missing_rates)
            * len(plan.imputations)
            > 1,
            "holdout_used_for_selection": False,
            "hyperparameter_search": False,
            "missingness": (
                "Synthetic MCAR is applied to observed predictor cells. The same mask is used "
                "for each seed/rate across comparison methods."
            ),
            "preprocessing_fit_scope": "training subset only",
            "metrics": {
                "accuracy": "fraction of correctly classified holdout rows",
                "balanced_accuracy": "macro-average recall across target classes on the holdout",
                "macro_f1": "unweighted mean of per-class F1 scores on the holdout",
            },
            "variability": (
                "Sample standard deviation across random seeds; descriptive, "
                "not a confidence interval."
            ),
            "statistical_significance_tested": False,
            "limitations": limitations,
        },
        "rows": [],
        "summary": [],
        "comparisons_vs_zero_missing": [],
        "condition_failures": [],
        "artifacts": {},
    }


def _write_progress(
    result: dict[str, Any], output_dir: Path, plan: ExperimentPlan, copied_data: bool
) -> None:
    result["summary"] = _aggregate(result["rows"])
    result["comparisons_vs_zero_missing"] = _zero_missing_comparisons(result["summary"])
    result["artifacts"] = {
        "results_json": "results.json",
        "plan_json": "plan.json",
        "experiment_code": "experiment_runner.py",
        "reproduce_script": "reproduce.py",
        "reproduction_requirements": "requirements-reproduce.txt",
    }
    if copied_data:
        result["artifacts"]["uploaded_data"] = "uploaded_data.csv"
    result["plan"] = plan.model_dump(mode="json")
    result["plan"]["data_path"] = "uploaded_data.csv" if copied_data else None
    _safe_write_json(output_dir / "results.json", result)


def _write_reproduction_files(plan: ExperimentPlan, output_dir: Path, copied_data: bool) -> None:
    saved_plan = plan.model_dump(mode="json")
    saved_plan["data_path"] = "uploaded_data.csv" if copied_data else None
    _safe_write_json(output_dir / "plan.json", saved_plan)
    shutil.copyfile(Path(__file__).resolve(), output_dir / "experiment_runner.py")
    python_version = sys.version.split()[0]
    requirements = [
        f"# Exact dependency versions from the experiment runtime (Python {python_version}).",
        *(f"{name}=={importlib.metadata.version(name)}" for name in _REPRODUCTION_DISTRIBUTIONS),
    ]
    (output_dir / "requirements-reproduce.txt").write_text(
        "\n".join(requirements) + "\n", encoding="utf-8"
    )
    script = '''"""Re-run the recorded ResearchPilot CPU experiment."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNNER_PATH = HERE / "experiment_runner.py"
RUNNER_SPEC = importlib.util.spec_from_file_location(
    "researchpilot_bundle_experiment_runner", RUNNER_PATH
)
if RUNNER_SPEC is None or RUNNER_SPEC.loader is None:
    raise SystemExit(f"Experiment runner is missing: {RUNNER_PATH}")
RUNNER = importlib.util.module_from_spec(RUNNER_SPEC)
sys.modules[RUNNER_SPEC.name] = RUNNER
RUNNER_SPEC.loader.exec_module(RUNNER)

plan = json.loads((HERE / "plan.json").read_text(encoding="utf-8"))
if plan.get("data_path"):
    plan["data_path"] = str((HERE / plan["data_path"]).resolve())
result = RUNNER.run_experiments(plan, HERE / "reproduced", deadline_seconds=1200)
if result["status"] != "completed":
    raise SystemExit(f"Experiment ended with status: {result['status']}")
print(HERE / "reproduced" / "results.json")
'''
    (output_dir / "reproduce.py").write_text(script, encoding="utf-8")


def run_experiments(
    plan: dict[str, Any] | ExperimentPlan,
    output_dir: Path,
    *,
    deadline_seconds: int = 1200,
    cancelled: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Run the allowlisted estimator grid and persist measured progress safely."""
    if isinstance(deadline_seconds, bool) or not isinstance(deadline_seconds, int):
        raise ValueError("deadline_seconds must be an integer between 1 and 1200")
    if not 1 <= deadline_seconds <= 1200:
        raise ValueError("deadline_seconds must be between 1 and 1200")
    parsed_plan = plan if isinstance(plan, ExperimentPlan) else ExperimentPlan.model_validate(plan)
    output_dir = Path(output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    dataset = _load_dataset(parsed_plan, output_dir)
    _write_reproduction_files(parsed_plan, output_dir, parsed_plan.dataset == "upload")
    result = _result_template(parsed_plan, dataset)
    deadline = time.monotonic() + deadline_seconds
    _write_progress(result, output_dir, parsed_plan, parsed_plan.dataset == "upload")

    all_indices = np.arange(len(dataset.y), dtype=np.int64)
    split_by_seed: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    for seed in parsed_plan.seeds:
        train, test = train_test_split(
            all_indices,
            test_size=parsed_plan.test_size,
            random_state=seed,
            stratify=dataset.y,
        )
        split_by_seed[seed] = (np.asarray(train), np.asarray(test))

    masks_by_seed_and_rate: dict[tuple[int, float], tuple[np.ndarray, float]] = {}
    train_subsets: dict[tuple[int, float], np.ndarray] = {}
    for seed in parsed_plan.seeds:
        train_indices, _ = split_by_seed[seed]
        train_subsets.update(
            {
                (seed, fraction): train_indices[subset]
                for fraction, subset in _nested_subsets(
                    dataset.y[train_indices], parsed_plan.sample_fractions, seed
                ).items()
            }
        )
        for rate in parsed_plan.missing_rates:
            masks_by_seed_and_rate[(seed, rate)] = _masked_features(dataset.X, rate, seed)

    total_conditions = (
        len(parsed_plan.seeds)
        * len(parsed_plan.models)
        * len(parsed_plan.sample_fractions)
        * len(parsed_plan.missing_rates)
        * len(parsed_plan.imputations)
    )
    condition_number = 0
    for seed in parsed_plan.seeds:
        train_indices, test_indices = split_by_seed[seed]
        test_hash = _index_digest(test_indices)
        for fraction in sorted(parsed_plan.sample_fractions):
            selected_train = train_subsets[(seed, fraction)]
            train_hash = _index_digest(selected_train)
            for missing_rate in parsed_plan.missing_rates:
                masked_X, added_mask = masks_by_seed_and_rate[(seed, missing_rate)]
                X_train = masked_X[selected_train]
                X_test = masked_X[test_indices]
                y_train = dataset.y[selected_train]
                y_test = dataset.y[test_indices]
                for imputation in parsed_plan.imputations:
                    for model in parsed_plan.models:
                        condition_number += 1
                        if cancelled is not None and cancelled():
                            result["status"] = "cancelled"
                            result["error"] = {
                                "code": "experiment_cancelled",
                                "message": "Experiment cancelled at a condition boundary.",
                            }
                            _write_progress(
                                result, output_dir, parsed_plan, parsed_plan.dataset == "upload"
                            )
                            return result
                        if time.monotonic() >= deadline:
                            result["status"] = "timeout"
                            result["error"] = {
                                "code": "experiment_deadline_exceeded",
                                "message": (
                                    "CPU experiment deadline reached at a condition boundary."
                                ),
                            }
                            _write_progress(
                                result, output_dir, parsed_plan, parsed_plan.dataset == "upload"
                            )
                            return result
                        try:
                            estimator = _build_estimator(model, imputation, seed, len(y_train))
                            started = time.monotonic()
                            with threadpool_limits(limits=1):
                                estimator.fit(X_train, y_train)
                                predictions = estimator.predict(X_test)
                            elapsed = time.monotonic() - started
                            result_id_material = (
                                f"{seed}|{model}|{imputation}|{fraction}|{missing_rate}"
                            )
                            result_id = (
                                "result-"
                                + hashlib.sha1(result_id_material.encode("utf-8")).hexdigest()[:12]
                            )
                            train_observed = np.isfinite(dataset.X[selected_train])
                            test_observed = np.isfinite(dataset.X[test_indices])
                            train_added = (
                                float(added_mask[selected_train].sum() / train_observed.sum())
                                if train_observed.any()
                                else 0.0
                            )
                            test_added = (
                                float(added_mask[test_indices].sum() / test_observed.sum())
                                if test_observed.any()
                                else 0.0
                            )
                            row = {
                                "result_id": result_id,
                                "seed": seed,
                                "model": model,
                                "model_name": "Logistic regression"
                                if model == "logistic_regression"
                                else "Random forest",
                                "imputation": imputation,
                                "sample_fraction": fraction,
                                "realized_sample_fraction": float(
                                    len(selected_train) / len(train_indices)
                                ),
                                "missing_rate": missing_rate,
                                "split_id": f"seed-{seed}",
                                "test_split_sha256": test_hash,
                                "train_subset_sha256": train_hash,
                                "n_train": int(len(selected_train)),
                                "n_test": int(len(test_indices)),
                                "added_missing_rate_train": train_added,
                                "added_missing_rate_test": test_added,
                                "total_missing_rate_train": _total_missing_fraction(X_train),
                                "total_missing_rate_test": _total_missing_fraction(X_test),
                                "accuracy": float(accuracy_score(y_test, predictions)),
                                "balanced_accuracy": float(
                                    balanced_accuracy_score(y_test, predictions)
                                ),
                                "macro_f1": float(
                                    f1_score(y_test, predictions, average="macro", zero_division=0)
                                ),
                                "fit_predict_seconds": float(elapsed),
                                "preprocessing_fit_scope": "training subset only",
                            }
                            result["rows"].append(row)
                        except Exception as error:
                            result["condition_failures"].append(
                                {
                                    "seed": seed,
                                    "model": model,
                                    "imputation": imputation,
                                    "sample_fraction": fraction,
                                    "missing_rate": missing_rate,
                                    "error_type": type(error).__name__,
                                }
                            )
                        _write_progress(
                            result, output_dir, parsed_plan, parsed_plan.dataset == "upload"
                        )
                        if time.monotonic() >= deadline:
                            result["status"] = "timeout"
                            result["error"] = {
                                "code": "experiment_deadline_exceeded",
                                "message": (
                                    "CPU experiment deadline elapsed while completing a condition."
                                ),
                            }
                            result["completed_conditions"] = len(result["rows"])
                            result["requested_conditions"] = total_conditions
                            _write_progress(
                                result, output_dir, parsed_plan, parsed_plan.dataset == "upload"
                            )
                            return result

    if not result["rows"]:
        result["status"] = "failed"
        result["error"] = {
            "code": "no_experiment_conditions_completed",
            "message": "No experiment condition completed successfully.",
        }
    elif result["condition_failures"]:
        result["status"] = "partial"
        result["error"] = {
            "code": "experiment_conditions_failed",
            "message": "One or more experiment conditions failed; see condition_failures.",
        }
    else:
        result["status"] = "completed"
    result["completed_conditions"] = len(result["rows"])
    result["requested_conditions"] = total_conditions
    _write_progress(result, output_dir, parsed_plan, parsed_plan.dataset == "upload")
    return result


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run a validated ResearchPilot CPU experiment plan."
    )
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--deadline-seconds", type=int, default=1200)
    args = parser.parse_args(argv)
    plan_path = args.plan.expanduser().resolve()
    plan_data = json.loads(plan_path.read_text(encoding="utf-8"))
    if plan_data.get("dataset") == "upload" and plan_data.get("data_path"):
        csv_path = Path(plan_data["data_path"])
        if not csv_path.is_absolute():
            plan_data["data_path"] = str((plan_path.parent / csv_path).resolve())
    result = run_experiments(plan_data, args.output, deadline_seconds=args.deadline_seconds)
    return 0 if result["status"] == "completed" else 2


if __name__ == "__main__":
    raise SystemExit(_main())
