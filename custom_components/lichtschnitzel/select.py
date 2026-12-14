"""The scene of a lamp: named sets of all screens, switched with one select (POST /api/scenes/activate)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import LichtschnitzelConfigEntry
from .const import DOMAIN
from .entity import LichtschnitzelEntity
from .hub import LichtschnitzelHub


async def async_setup_entry(hass: HomeAssistant, entry: LichtschnitzelConfigEntry, add: AddEntitiesCallback) -> None:
    add([SceneSelect(entry.runtime_data)])


class SceneSelect(LichtschnitzelEntity, SelectEntity):
    """Options are the lamp's scenes by name. The current option is the active scene. Once a screen
    changed it is an extra option "<name> (geändert)" right after the scene, so the scene stays
    visible, choosing its plain name loads it again and select.select_next goes on to the next scene.
    The services lichtschnitzel.next_scene and previous_scene step from the active scene both ways."""

    _attr_translation_key = "scene"
    _attr_icon = "mdi:palette-swatch-variant"

    def __init__(self, hub: LichtschnitzelHub) -> None:
        super().__init__(hub, "scene")

    def _modified_option(self) -> str | None:
        scene = self.hub.active_scene()
        if scene is None or not self.hub.scenes.get("modified"):
            return None
        word = "geändert" if (self.hass.config.language or "").startswith("de") else "changed"
        return f"{scene['name']} ({word})"

    @property
    def options(self) -> list[str]:
        names = self.hub.scene_names()
        extra = self._modified_option()
        scene = self.hub.active_scene()
        if not extra or extra in names or scene is None:
            return names
        at = names.index(scene["name"]) + 1
        return names[:at] + [extra] + names[at:]

    @property
    def current_option(self) -> str | None:
        scene = self.hub.active_scene()
        if scene is None:
            return None
        return self._modified_option() or scene["name"]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        scenes = self.hub.scenes
        scene = self.hub.active_scene()
        return {
            "index": scene["index"] if scene else None,
            "active": scene["name"] if scene else None,
            "modified": bool(scenes.get("modified")),
            "scenes": [{"index": s["index"], "name": s["name"]} for s in scenes.get("scenes", [])],
        }

    def _snapshot(self) -> object:
        return (self.available, self.current_option, tuple(self.options), repr(self.extra_state_attributes))

    async def async_select_option(self, option: str) -> None:
        if option == self._modified_option():
            return  # the screens as they are
        await self.async_activate_scene(name=option)

    async def async_activate_scene(self, index: int | None = None, name: str | None = None) -> None:
        """Service lichtschnitzel.activate_scene: by index or by name."""
        if (index is None) == (name is None):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="scene_index_or_name")
        try:
            await self.hub.async_activate_scene(index, name)
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="no_scene",
                translation_placeholders={"scene": str(index if index is not None else name)},
            ) from err

    async def async_next_scene(self, cycle: bool = True) -> None:
        """Service lichtschnitzel.next_scene."""
        await self._async_step_scene(1, cycle)

    async def async_previous_scene(self, cycle: bool = True) -> None:
        """Service lichtschnitzel.previous_scene."""
        await self._async_step_scene(-1, cycle)

    async def _async_step_scene(self, offset: int, cycle: bool) -> None:
        """From the active scene, changed or not, to its neighbour in the lamp's list. Without an
        active scene to the first, or the last. Without cycle it stays at the ends."""
        scenes = self.hub.scenes.get("scenes", [])
        if not scenes:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_scenes")
        scene = self.hub.active_scene()
        if scene is None:
            target = scenes[0] if offset > 0 else scenes[-1]
        else:
            at = next(i for i, s in enumerate(scenes) if s["index"] == scene["index"]) + offset
            if cycle:
                at %= len(scenes)
            elif not 0 <= at < len(scenes):
                return  # at the end already
            target = scenes[at]
        await self.hub.async_activate_scene(index=target["index"])
