"""Versão e erros do schema operacional da LotoLab."""

from __future__ import annotations


SCHEMA_VERSION = 2


class SchemaError(RuntimeError):
    """Erro de compatibilidade ou migração do schema."""


class SchemaTooNewError(SchemaError):
    """Banco foi criado por uma versão mais nova do software."""


class SchemaMigrationRequired(SchemaError):
    """Banco precisa ser migrado antes de uso pela versão atual."""
