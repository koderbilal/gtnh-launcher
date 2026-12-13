"""Gradle/Maven coordinates ("group:artifact:version[:classifier][@ext]")."""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Gradle:
    group: str
    artifact: str
    version: str
    classifier: str = ""
    extension: str = "jar"

    @classmethod
    def parse(cls, spec: str) -> "Gradle":
        extension = "jar"
        if "@" in spec:
            spec, extension = spec.rsplit("@", 1)
        parts = spec.split(":")
        if len(parts) < 3 or not all(parts[:3]):
            raise ValueError(f"bad library name: {spec!r}")
        return cls(parts[0], parts[1], parts[2], parts[3] if len(parts) > 3 else "", extension or "jar")

    def with_classifier(self, classifier: str) -> "Gradle":
        return replace(self, classifier=classifier)

    @property
    def filename(self) -> str:
        suffix = f"-{self.classifier}" if self.classifier else ""
        return f"{self.artifact}-{self.version}{suffix}.{self.extension}"

    @property
    def path(self) -> str:
        return f"{self.group.replace('.', '/')}/{self.artifact}/{self.version}/{self.filename}"

    def matches_name(self, other: "Gradle") -> bool:
        """Same library ignoring the version (what "replace by a newer version" compares)."""
        return (self.group, self.artifact, self.classifier) == (other.group, other.artifact, other.classifier)

    def __str__(self) -> str:
        base = f"{self.group}:{self.artifact}:{self.version}"
        return base + (f":{self.classifier}" if self.classifier else "")
