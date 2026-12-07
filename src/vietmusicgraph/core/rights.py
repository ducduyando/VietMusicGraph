"""Per-source/per-purpose permissions; no implicit right to persist a catalog."""

from pathlib import Path

import yaml


class UsageBlocked(RuntimeError):
    pass


class UsagePolicy:
    def __init__(self, sources):
        self.sources = sources

    @classmethod
    def load(cls, path):
        return cls(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    def permitted(self, source, purpose):
        rule = self.sources.get(source, {})
        if (source in {"apple_music", "itunes"} and purpose == "kg_storage") or source == "apple_music":
            # A status toggle alone does not establish an applicable grant.
            grant = rule.get("applicable_grant", {})
            if not all(grant.get(k) for k in ["reference", "reviewed_by", "scope"]):
                return False
            if purpose not in grant.get("purposes", []):
                return False
        return rule.get(purpose) == "permitted" and bool(rule.get("basis"))

    def require(self, source, purpose):
        if not self.permitted(source, purpose):
            raise UsageBlocked(f"{source}:{purpose}: no established applicable permission")

    def describe(self):
        return {
            source: {
                "catalog_memory": self.permitted(source, "catalog_memory"),
                "temporary_cache": self.permitted(source, "temporary_cache"),
                "diagnostic_metrics": self.permitted(source, "diagnostic_metrics"),
                "kg_storage": self.permitted(source, "kg_storage"),
                "basis": rule.get("basis", ""),
                "reason": rule.get("reason", ""),
            }
            for source, rule in self.sources.items()
        }
