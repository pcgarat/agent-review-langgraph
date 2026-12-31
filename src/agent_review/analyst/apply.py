"""Aplicar lo que el `juez` confirma, y deshacerlo (090 AN16–AN18, D8–D10).

El PR ya está abierto cuando se llega aquí. Nada de esto puede tumbar la sesión: lo que
no se puede aplicar se queda como propuesta y dice por qué.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from agent_review.analyst.autonomy import (
    APPLY_ALL,
    PROPOSE,
    basis_missing,
    has_settings,
    lowest,
    merge_missing,
    proposed_dials,
    settings_missing,
    touches_graph,
    verdict_missing,
)
from agent_review.analyst.model import AnalystError, AnalystSession, GuardResult
from agent_review.analyst.ports import Publisher
from agent_review.analyst.verdict import Verdict
from agent_review.config_store import ConfigReadError, ConfigStore, Publication
from agent_review.engines import ChoiceError, check_choice
from agent_review.node_prompts import complete_node_prompts
from agent_review.panel_config import (
    ConfigError,
    RevisionConflict,
    apply_document,
    document_for,
    factory_values,
    initial_values,
)
from agent_review.settings import Settings

logger = logging.getLogger(__name__)

NO_CONFIG = "no se pudo leer la configuración publicada"
STOPPED = "alguien canceló la sesión"
CODE_BY_HAND = "cambia código: con el nivel «aplica», el PR lo acepta una persona"


@dataclass(frozen=True)
class Applied:
    """Lo que se aplicó sin una persona y lo que lo impidió."""

    level: str
    # Revisión de Configuración que publicó la sesión. Cero: ninguna.
    revision: int = 0
    changed: tuple[str, ...] = ()
    # GitHub aceptará el PR cuando el CI esté en verde.
    auto_merge: bool = False
    missing: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        found = asdict(self)
        return {**found, "changed": list(self.changed), "missing": list(self.missing)}


def session_actor(session_id: str) -> str:
    """La autora que queda en el historial de Configuración (D10)."""
    return f"analista {session_id}"


@dataclass(frozen=True)
class AutoApplier:
    """`Applier` con la configuración de Postgres y el PR en GitHub."""

    config: Callable[[], ConfigStore]
    settings: Settings
    # Si `main` ha cambiado el grafo o el examen desde ese commit.
    moved: Callable[[str], bool]
    publisher: Publisher

    def apply(
        self,
        session: AnalystSession,
        result: GuardResult,
        secrets: Sequence[str],
        *,
        cancelled: Callable[[], bool],
        on_published: Callable[[dict[str, Any]], None],
    ) -> dict[str, Any]:
        level = session.request.autonomy
        if lowest(level) == PROPOSE:
            return {}
        try:
            published = self.config().read()
            now = apply_document(self.settings, published.overrides).analyst_autonomy
            # Bajar el dial frena también a la sesión que ya estaba en marcha.
            level = lowest(level, now)
            if level == PROPOSE:
                return Applied(level, missing=("alguien bajó la autonomía a «propone»",)).to_dict()
            done = self._settings(session, result, level, published, cancelled)
            if done.revision:
                # Ya está en vigor: queda escrito antes de seguir, o un reinicio lo olvidaría.
                on_published(done.to_dict())
            if done.missing or level != APPLY_ALL:
                return done.to_dict()
            return self._merge(session, result, secrets, done, cancelled).to_dict()
        except ConfigReadError:
            return Applied(level, missing=(NO_CONFIG,)).to_dict()
        except AnalystError as exc:
            return Applied(level, missing=(str(exc),)).to_dict()

    def _settings(
        self,
        session: AnalystSession,
        result: GuardResult,
        level: str,
        published: Publication,
        cancelled: Callable[[], bool],
    ) -> Applied:
        """Pasa la puerta y publica los ajustes, si los hay. Con `missing`, no se sigue."""
        verdict = Verdict.from_dict(session.verdict)
        missing = verdict_missing(verdict)
        if not missing and self.moved(session.base_sha):
            missing.append("main ha cambiado desde la medida")
        code, proposal = touches_graph(result.files), has_settings(verdict.proposal)
        if code and proposal:
            missing.append(
                "mezcla código y ajustes, y solo se midieron juntos: acepta el PR, despliega y "
                "publica después los ajustes"
            )
        missing += self._basis_missing(verdict, published)
        if missing:
            return Applied(level, missing=tuple(missing))
        if proposal:
            return self._publish(session, verdict, level, published, cancelled)
        return Applied(level, missing=() if level == APPLY_ALL else (CODE_BY_HAND,))

    def _basis_missing(self, verdict: Verdict, published: Publication) -> list[str]:
        """Vale también para el código: se midió con esa configuración."""
        number = verdict.config_revision
        if number is None:
            return ["no consta con qué configuración se midió"]
        if number == published.revision:
            return []
        measured = self.config().revision(number)
        # La revisión cero es «no se ha publicado nada».
        if measured is None and number:
            return ["la configuración con la que se midió ya no está en el historial"]
        then = measured.overrides if measured is not None else {}
        return basis_missing(self.settings, then, published.overrides)

    def _publish(
        self,
        session: AnalystSession,
        verdict: Verdict,
        level: str,
        published: Publication,
        cancelled: Callable[[], bool],
    ) -> Applied:
        if not verdict.deployed:
            return Applied(
                level, missing=("lo que se midió no es la versión desplegada: despliega main",)
            )
        missing = settings_missing(verdict.proposal)
        if missing:
            return Applied(level, missing=tuple(missing))
        before = initial_values(self.settings, published.overrides)
        prompts = before["node_prompts"]
        changes = proposed_dials(verdict.proposal, prompts if isinstance(prompts, Mapping) else {})
        try:
            # Las reglas del panel, sobre el documento entero.
            document = document_for(
                self.settings, {**before, **changes}, published=published.overrides
            )
            changed = {name: document[name] for name in changes if document[name] != before[name]}
            if not changed:
                return Applied(level, missing=("lo publicado ya tiene esos ajustes",))
            check_choice(apply_document(self.settings, document), None, changed=set(changed))
            if cancelled():
                return Applied(level, missing=(STOPPED,))
            done = self.config().publish(
                expected=published.revision, overrides=changed, actor=session_actor(session.id)
            )
        except RevisionConflict:
            return Applied(level, missing=("alguien publicó otra configuración a la vez",))
        except (ConfigError, ChoiceError) as exc:
            return Applied(level, missing=(f"la configuración no vale: {exc}",))
        logger.info("Sesión %s: publicada la revisión %d", session.id, done.revision)
        return Applied(level, revision=done.revision, changed=tuple(sorted(changed)))

    def _merge(
        self,
        session: AnalystSession,
        result: GuardResult,
        secrets: Sequence[str],
        done: Applied,
        cancelled: Callable[[], bool],
    ) -> Applied:
        """Un fallo aquí no borra que los ajustes ya están publicados."""
        missing = merge_missing(result.files)
        if not missing and cancelled():
            missing = [STOPPED]
        if not missing:
            try:
                self.publisher.auto_merge(session, secrets=secrets)
            except AnalystError as exc:
                missing = [str(exc)]
        return Applied(
            done.level,
            revision=done.revision,
            changed=done.changed,
            auto_merge=not missing,
            missing=tuple(missing),
        )


class UndoRefused(AnalystError):
    """No se puede deshacer, y el motivo se enseña."""


def undo(
    config: ConfigStore, settings: Settings, session: AnalystSession, *, actor: str
) -> Publication:
    """Devuelve a su valor anterior lo que publicó la sesión, y nada más (D10).

    Lo que otra persona haya publicado después se conserva. Si tocó justo lo mismo, no se
    deshace: se perdería su cambio.
    """
    revision = int(session.applied.get("revision") or 0)
    if not revision:
        raise UndoRefused("esta sesión no publicó ajustes")
    if session.applied.get("undone"):
        raise UndoRefused("los ajustes de esta sesión ya se deshicieron")
    theirs = config.revision(revision)
    if theirs is None:
        raise UndoRefused("esa revisión ya no está en el historial")
    earlier = config.revision(revision - 1)
    now = config.read()
    # Un dial que no estaba en el documento valía lo de fábrica.
    before = {**factory_values(), **(earlier.overrides if earlier is not None else {})}
    current = {**factory_values(), **now.overrides}
    restored: dict[str, object] = {}
    clashes: list[str] = []
    for name in session.applied.get("changed") or ():
        old, new, live = before.get(name), theirs.overrides.get(name), current.get(name)
        if name == "node_prompts":
            merged = _undo_prompts(old, new, live)
            if merged is None:
                clashes.append(name)
            else:
                restored[name] = merged
        elif live != new:
            clashes.append(name)
        else:
            restored[name] = old
    if clashes:
        raise UndoRefused(f"alguien ha cambiado después: {', '.join(clashes)}")
    try:
        # Una persona pudo publicar algo que ya no casa con el valor de antes.
        changed = set(restored)
        check_choice(apply_document(settings, {**current, **restored}), None, changed=changed)
        return config.publish(expected=now.revision, overrides=restored, actor=actor)
    except RevisionConflict as exc:
        raise UndoRefused("alguien está publicando a la vez: vuelve a intentarlo") from exc
    except ChoiceError as exc:
        raise UndoRefused(f"el valor anterior ya no vale: {exc}") from exc


def _undo_prompts(old: object, new: object, live: object) -> dict[str, Any] | None:
    """Texto a texto: las guías son un solo dial, y otra persona pudo tocar las demás."""
    before, theirs, now = (
        complete_node_prompts(item if isinstance(item, Mapping) else {})
        for item in (old, new, live)
    )
    merged = {role: dict(body) for role, body in now.items()}
    for role, body in theirs.items():
        for key, text in body.items():
            previous = before.get(role, {}).get(key)
            if previous == text:
                continue
            if now.get(role, {}).get(key) != text:
                return None
            merged[role][key] = previous
    return merged
