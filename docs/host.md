# Queston Forever tracker buttons

`NextQueston` supplies `tracker:queston` through Next! Connect on WoW Forever 1.60.1.71619 (interface **16001**). Enable the tracker and select either the zones or sections layout. Completed quests need an eligible turn-in NPC in Next!.

## Host contract

Reviewed [Queston Forever](https://www.curseforge.com/wow/addons/queston-forever) **0.9.11**, public API **1**. The runtime checks for a numeric API version of at least 1 and both decorator methods. Later releases need the same callback contract. The named frames and scroll geometry below are specific to the inspected release.

| Source in the 0.9.11 archive | Behavior used by the adapter |
| --- | --- |
| `QuestonForever.toc`, `RowSlots.lua` | Queston loads its API before the tracker. Connect handles late addon loading. `API:RegisterRowDecorator` reserves a 16 × 16 slot under the plugin's addon name. `API:UnregisterRowDecorator` releases it. |
| `RowSlots.lua` | `OnAttach` supplies the quest ID, completion and failure flags. `OnLayout` reports the settled slot and whether it fits the viewport. `OnDetach` releases the old assignment. A pooled slot can change quests without moving. |
| `Tracker.lua` | Both row layouts use the decorator. Wheel, thumb and programmatic scrolling pass through `UpdateScrollbar`. Queston schedules its layout check for the next frame. Moving the window schedules a layout at the end of the drag. |
| `Tracker.lua`, `EditMode.lua` | The tracker moves and resizes through `QuestonTrackerFrame`. The scroll viewport is `QuestonTrackerScrollFrame`. Recheck those names and the scroll child's top alignment on host updates. |

## Visibility and clicks

A new assignment waits for its own layout. A failed quest has no button. For other rows the adapter asks `ctx.HasTarget(questID, isComplete)` and sets `turnIn=true` only for completed quests. A change of action invalidates the previous row ID even if the quest stays the same. A stale detach cannot remove a different quest. Hiding or detaching a slot removes its visible action immediately.

The adapter observes visibility, size, position, scale and vertical scroll changes without replacing Queston's handlers. It measures centers and viewport edges in UIParent units. An early scroll callback adds only the movement the scroll child has yet to make. A slot last reported outside can return during scrolling when the measured slot crosses back inside. A temporary plugin frame samples intermediate drag and resize positions. Sampling stops on release, hide, combat or disable.

Each snapshot contains at most 32 visible rows and only scalar fields. Before a click the adapter rechecks the current registration, row identity, native eligibility, visibility, clipping, position, size, frame level and strata. Connect and Core own the buttons, secure combat hiding, macros, focus and tooltips. The plugin never anchors a protected frame to a host slot.

Queston 0.9.11 replays only layouts delivered during combat. The adapter discards those positions until a matching post-combat `OnLayout`. Unchanged slots can return after a fresh visibility, geometry and target check. A slot moved silently during combat stays hidden until its new layout arrives.

## Verification

Run `python -m pytest -q tests/test_adapter.py` with Lupa's Lua 5.1 runtime. Set `QUESTON_FOREVER_DIR` to a local directory containing the released `RowSlots.lua` and `archive.zip` to include the host tests. The archive test loads both `Tracker.lua` and `RowSlots.lua` in memory. The tests simulate client frames, timers, combat and Connect eligibility. No Queston source is bundled.

In the Forever client, try both layouts, wheel and thumb scrolling, Edit Mode drag and resize, scale changes and recycling under the pointer. Check combat recovery, focus and tooltip updates, then disable and re-enable the plugin. Use `/qf diag` to inspect decorator errors. Offline tests cannot establish visual timing, input behavior or taint safety in the game client.
