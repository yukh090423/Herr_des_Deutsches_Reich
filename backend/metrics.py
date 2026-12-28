"""Raw metric schema, normalization and read-only aggregate indices."""
from copy import deepcopy
from math import isclose, prod
from .state_utils import number
from .interactions import InteractionModel


def clamp(value, low, high):
    return max(low, min(high, value))


class MetricModel:
    def __init__(self, definitions, interactions=None):
        config = deepcopy(definitions)
        self._metrics = config["metrics"]
        self._indices = config["indices"]
        if not self._metrics or not self._indices or set(self._metrics) & set(self._indices):
            raise ValueError("Invalid metric/aggregate names")
        used = []
        for name, spec in self._metrics.items():
            if not isinstance(spec["unit"], str) or not spec["unit"]:
                raise ValueError(f"Missing unit: {name}")
            low = number(spec["min"], name)
            if spec["max"] is not None and number(spec["max"], name) <= low:
                raise ValueError(f"Invalid domain: {name}")
            n = spec["normalization"]
            if n["kind"] == "linear":
                if number(n["high"], name) <= number(n["low"], name):
                    raise ValueError(f"Invalid normalization anchors: {name}")
                if n.get("direction", "increasing") not in ("increasing", "decreasing"):
                    raise ValueError(f"Invalid direction: {name}")
            elif n["kind"] == "target":
                number(n["target"], name)
                if number(n["distance"], name) <= 0:
                    raise ValueError(f"Invalid target distance: {name}")
            else:
                raise ValueError(f"Unknown normalizer: {name}")
            if number(n.get("power", 1), name) <= 0:
                raise ValueError(f"Invalid normalization power: {name}")
        for name, spec in self._indices.items():
            weights = spec["weights"]
            if spec["method"] not in ("arithmetic", "geometric") or not weights:
                raise ValueError(f"Invalid aggregate: {name}")
            if not set(weights) <= self.metric_names:
                raise ValueError(f"Unknown aggregate inputs: {name}")
            if any(number(w, name) <= 0 for w in weights.values()) or not isclose(sum(weights.values()), 1, abs_tol=1e-9, rel_tol=0):
                raise ValueError(f"Weights must be positive and sum to one: {name}")
            used.extend(weights)
        if set(used) != self.metric_names:
            raise ValueError("Every raw metric must contribute to an aggregate")
        self._interaction_model = InteractionModel(interactions, self._metrics) if interactions is not None else None

    @property
    def metric_names(self):
        return set(self._metrics)

    @property
    def index_names(self):
        return set(self._indices)

    def requirement_bounds(self, name):
        if name in self.index_names:
            return 0, 1000
        if name in self.metric_names:
            spec = self._metrics[name]
            return spec["min"], spec["max"]
        raise ValueError(f"Unknown stat: {name}")

    def validate_values(self, values):
        if not isinstance(values, dict) or set(values) != self.metric_names:
            raise ValueError("Raw metric keys differ from the configured schema")
        for name, value in values.items():
            spec = self._metrics[name]
            number(value, name)
            if value < spec["min"] or (spec["max"] is not None and value > spec["max"]):
                raise ValueError(f"Raw metric outside domain: {name}")

    def normalize(self, name, value):
        spec = self._metrics[name]
        number(value, name)
        n = spec["normalization"]
        if n["kind"] == "target":
            fraction = 1 - abs(value - n["target"]) / n["distance"]
        else:
            fraction = (value - n["low"]) / (n["high"] - n["low"])
            if n.get("direction", "increasing") == "decreasing":
                fraction = 1 - fraction
        return 1000 * clamp(fraction, 0, 1) ** n.get("power", 1)

    def scores(self, values):
        self.validate_values(values)
        return {name: self.normalize(name, value) for name, value in values.items()}

    def indices(self, values):
        scores = self.scores(values)
        result = {}
        for name, spec in self._indices.items():
            weights = spec["weights"]
            if spec["method"] == "arithmetic":
                value = sum(scores[key] * weight for key, weight in weights.items())
            else:
                value = 1000 * prod((scores[key] / 1000) ** weight for key, weight in weights.items())
            result[name] = clamp(value, 0, 1000)
        return result

    def apply(self, values, effects):
        self.validate_values(values)
        if self._interaction_model is not None:
            values.update(self._interaction_model.resolve(values, effects))
            return
        changes = {}
        for name, delta in effects.items():
            if name not in self.metric_names:
                raise ValueError(f"Effects must target raw metrics: {name}")
            spec = self._metrics[name]
            value = number(values[name] + number(delta, name), name)
            value = max(spec["min"], value)
            if spec["max"] is not None:
                value = min(spec["max"], value)
            changes[name] = value
        values.update(changes)

    def describe(self, values):
        scores = self.scores(values)
        return {name: {"value": value, "unit": self._metrics[name]["unit"], "score": scores[name]}
                for name, value in values.items()}
