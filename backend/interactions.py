"""Convergent instantaneous propagation of native-unit metric shocks."""
from math import fsum
from .state_utils import number


class InteractionModel:
    """C[target, source]; omitted edges are zero. All deltas are scaled linearly."""
    def __init__(self, config, metrics):
        self._names = tuple(sorted(metrics))
        self._scales = dict(config["scales"])
        if set(self._scales) != set(self._names):
            raise ValueError("Interaction scales must cover all raw metrics")
        for name, value in self._scales.items():
            if number(value, name) <= 0:
                raise ValueError(f"Scale must be positive: {name}")
        self._bounds = {name: (spec["min"], spec["max"]) for name, spec in metrics.items()}
        self._incoming = {name: {} for name in self._names}
        seen = set()
        for edge in config["interactions"]:
            src, dst = edge["source"], edge["target"]
            if src not in self._incoming or dst not in self._incoming:
                raise ValueError("Unknown interaction metric")
            if src == dst or (src, dst) in seen:
                raise ValueError("Self-interactions and duplicate edges are not allowed")
            seen.add((src, dst))
            coefficient = number(edge["coefficient"], f"{src}->{dst}")
            if coefficient:
                self._incoming[dst][src] = coefficient
        self.norm = max(fsum(abs(c) for c in row.values()) for row in self._incoming.values())
        if self.norm >= 1:
            raise ValueError("Interaction matrix must have infinity norm < 1")

    def resolve(self, values, effects):
        """Return bounded raw values; never mutate input, never reuse a prior shock."""
        if not set(effects) <= set(self._names):
            raise ValueError("Effects must target raw metrics")
        direct = {name: number(effects.get(name, 0), name) / self._scales[name]
                  for name in self._names}
        # Iterate the projected fixed point d = P(u + C d).
        # P clips the resulting RAW level, then returns a dimensionless delta.
        # When no bound is active, this is the Neumann series.
        def projected_step(delta):
            update = {}
            for name in self._names:
                scale = self._scales[name]
                change = direct[name] + fsum(c * delta[src] for src, c in self._incoming[name].items())
                raw = number(values[name] + change * scale, name)
                low, high = self._bounds[name]
                raw = max(low, raw)
                if high is not None:
                    raw = min(high, raw)
                update[name] = (raw - values[name]) / scale
            return update

        delta = dict.fromkeys(self._names, 0.0)
        # The contraction error bound is ||d_next - d|| / (1 - norm).
        # A finite cap protects against numerical issues or nearly singular configs.
        for _ in range(10000):
            update = projected_step(delta)
            error = max(abs(update[name] - delta[name]) for name in self._names)
            delta = update
            if error <= 1e-12 * (1 - self.norm):
                result = {}
                for name in self._names:
                    raw = number(values[name] + delta[name] * self._scales[name], name)
                    low, high = self._bounds[name]
                    raw = max(low, raw)
                    if high is not None:
                        raw = min(high, raw)
                    result[name] = raw
                return result
        raise RuntimeError("Interaction solver did not converge within iteration limit")
