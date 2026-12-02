"""Scalaires typés préservant leur représentation XML d'origine."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation


@dataclass(slots=True)
class XmlDecimal:
    """Décimal et lexème XML associé, pour éviter toute perte due aux flottants."""

    value: Decimal
    lexical: str

    @classmethod
    def parse(cls, lexical: str) -> XmlDecimal:
        """Construit un décimal strict depuis une valeur d'attribut XML."""

        try:
            return cls(value=Decimal(lexical), lexical=lexical)
        except InvalidOperation as error:
            raise ValueError(f"Décimal XML invalide: {lexical!r}") from error

    def as_xml(self) -> str:
        """Retourne le lexème source tant que la valeur n'a pas été modifiée."""

        return self.lexical if Decimal(self.lexical) == self.value else str(self.value)


@dataclass(slots=True)
class XmlInteger:
    """Entier et lexème XML associé."""

    value: int
    lexical: str

    @classmethod
    def parse(cls, lexical: str) -> XmlInteger:
        """Construit un entier strict depuis une valeur d'attribut XML."""

        try:
            return cls(value=int(lexical), lexical=lexical)
        except ValueError as error:
            raise ValueError(f"Entier XML invalide: {lexical!r}") from error

    def as_xml(self) -> str:
        """Retourne le lexème source tant que la valeur n'a pas été modifiée."""

        return self.lexical if int(self.lexical) == self.value else str(self.value)


@dataclass(slots=True)
class XmlText:
    """Texte XML modifiable avec conservation du lexème initial."""

    value: str
    lexical: str

    @classmethod
    def parse(cls, lexical: str) -> XmlText:
        """Construit une valeur textuelle depuis un attribut XML."""

        return cls(value=lexical, lexical=lexical)

    def as_xml(self) -> str:
        """Retourne le texte actuel."""

        return self.value
