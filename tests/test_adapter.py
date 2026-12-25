"""Exercise the Queston Forever decorator and Connect boundary under Lua 5.1."""
import os
from pathlib import Path
from zipfile import ZipFile

import pytest
from lupa.lua51 import LuaRuntime


ROOT = Path(__file__).resolve().parents[1]


def load():
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute("""
        NS = {}
        secret = setmetatable({}, {__index=function() error("read secret") end})
        function issecretvalue(v) return rawequal(v, secret) end
        function InCombatLockdown() return combat == true end
        setmetatable(_G, {__index=function(_, key)
            if key == "QuestonForever" or key == "QuestonTrackerFrame" then error("premature probe") end
        end})
    """)
    for filename in ("Common.lua", "Adapter.lua"):
        path = ROOT / filename
        assert path.is_file(), f"Missing {filename}"
        lua.execute('assert(loadstring(...))("NextQueston", NS)', path.read_text(encoding="utf-8"))
    lua.execute("""
        setmetatable(_G, nil)
        tracker = NS.Tracker
        local methods = {}
        frames = {}
        function CreateFrame(kind, name, parent, template)
            assert(kind == "Frame" and template == nil and not combat)
            local f = setmetatable({parent=parent, shown=true, hooks={}, scripts={},
                x=300, y=400, scale=1, width=16, height=16, level=5, strata="MEDIUM"},
                {__index=methods})
            frames[#frames+1] = f
            return f
        end
        function methods:GetCenter() return self.x, self.y end
        function methods:GetLeft() return self.x - self.width/2 end
        function methods:GetTop() return self.y + self.height/2 end
        function methods:GetBottom() return self.y - self.height/2 end
        function methods:GetHeight() return self.height end
        function methods:GetWidth() return self.width end
        function methods:GetEffectiveScale() return self.scale end
        function methods:GetFrameLevel() return self.level end
        function methods:GetFrameStrata() return self.strata end
        function methods:GetParent() return self.parent end
        function methods:SetFrameLevel(n) self.level=n end
        function methods:SetSize(w,h) self.width,self.height=w,h end
        function methods:ClearAllPoints() end
        function methods:SetPoint() end
        function methods:IsProtected() return false end
        function methods:IsShown() return self.shown end
        function methods:IsVisible() return self.shown and (not self.parent or self.parent:IsVisible()) end
        function methods:HookScript(event, fn)
            local list = self.hooks[event] or {}
            self.hooks[event] = list
            list[#list+1] = fn
        end
        function methods:SetScript(event, fn) self.scripts[event] = fn end
        function methods:fire(event, ...)
            if self.scripts[event] then self.scripts[event](self, ...) end
            for _, fn in ipairs(self.hooks[event] or {}) do fn(self, ...) end
        end
        function methods:Hide() self.shown=false; self:fire("OnHide") end
        function methods:Show() self.shown=true; self:fire("OnShow") end
        UIParent = CreateFrame("Frame")
        UIParent:SetSize(1024, 768)
        changes, rows, eligible, registered, removed = 0, {}, {[11]=false, [22]=true}, 0, 0
        ctx = {
            SyncRows=function()
                assert(not combat)
                changes = changes+1
                rows = tracker.GetRows()
                return true
            end,
            HasTarget=function(id, turnIn)
                assert(not combat and type(turnIn) == "boolean")
                return eligible[id] == turnIn
            end,
        }
        api = {version=1}
        function api:RegisterRowDecorator(owner, spec)
            assert(self == api and owner == "NextQueston" and not combat)
            assert(spec.width == 16 and spec.height == 16)
            registered, decorator = registered+1, spec
            return true
        end
        function api:UnregisterRowDecorator(owner)
            assert(self == api and owner == "NextQueston" and not combat)
            removed, decorator = removed+1, nil
            return true
        end
    """)
    return lua


def test_lazy_availability_requires_public_decorator_api_and_handles_late_load():
    load().execute("""
        assert(tracker.IsAvailable() == false and tracker.OnEnable(ctx) == false)
        QuestonForever = {API=api}
        for _, v in ipairs({0, "1", secret, math.huge}) do
            api.version=v
            assert(tracker.IsAvailable() == false)
        end
        api.version = 2
        local unregister = api.UnregisterRowDecorator
        api.UnregisterRowDecorator = nil
        assert(tracker.IsAvailable() == false)
        api.UnregisterRowDecorator = unregister
        assert(tracker.IsAvailable() == true and registered == 0)
        assert(tracker.OnEnable(ctx) == true and registered == 1)
        tracker.OnDisable()
        tracker.OnDisable()
        assert(removed == 1 and #tracker.GetRows() == 0)
        QuestonForever.API = secret
        assert(tracker.IsAvailable() == false)
    """)


@pytest.mark.parametrize("result", ["error('host failed')", "return secret", "return false", "return nil"])
def test_failed_registration_does_not_leave_a_live_listener(result):
    lua = load()
    lua.execute("""
        QuestonForever = {API=api}
        function api:RegisterRowDecorator(owner, spec)
            captured = spec
            %s
        end
        assert(tracker.OnEnable(ctx) == false and captured)
        local before = changes
        local slot = CreateFrame("Frame")
        captured.OnAttach(slot, 11, {})
        captured.OnLayout(slot, 11, true)
        assert(changes == before and #tracker.GetRows() == 0)
    """ % result)


@pytest.fixture
def lua():
    runtime = load()
    runtime.execute("""
        QuestonForever = {API=api}
        assert(tracker.OnEnable(ctx))
        slot = CreateFrame("Frame", nil, UIParent)
        function draw(id, info)
            decorator.OnAttach(slot, id, info or {})
            decorator.OnLayout(slot, id, true)
        end
        function current(row) return tracker.IsCurrent(row.rowId, row.questID) end
    """)
    return runtime


def test_recycled_slot_waits_for_matching_layout_and_filters_by_action(lua):
    lua.execute("""
        decorator.OnAttach(slot, 11, {})
        assert(#rows == 0)
        decorator.OnLayout(slot, 11, true)
        local old = rows[1]
        assert(#rows == 1 and old.questID == 11 and old.turnIn == nil and current(old))
        assert(old.level == 5 and old.strata == "MEDIUM" and old.size == 16)
        decorator.OnAttach(slot, 22, {isComplete=true})
        assert(#rows == 0 and not current(old))
        decorator.OnLayout(slot, 11, true)
        assert(#rows == 0)
        decorator.OnLayout(slot, 22, true)
        local turned = rows[1]
        assert(turned.questID == 22 and turned.turnIn == true and current(turned))
        decorator.OnDetach(slot, 11)
        assert(current(turned))
        decorator.OnAttach(slot, 22, {isComplete=true,isFailed=true})
        assert(#rows == 0 and not current(turned))
        decorator.OnAttach(slot, 22, {isComplete=false})
        assert(#rows == 0)
        decorator.OnAttach(slot, 22, {isComplete=true})
        assert(#rows == 1)
        decorator.OnLayout(slot, 22, false)
        assert(#rows == 0)
        decorator.OnLayout(slot, 22, true)
        assert(#rows == 1)
        decorator.OnDetach(slot, 22)
        assert(#rows == 0 and not current(turned))
    """)


def test_current_checks_geometry_visibility_and_eligibility_independently(lua):
    lua.execute("""
        draw(11)
        local first = rows[1]
        UIParent.scale = 1.25
        slot.x, slot.y, slot.scale = 450, 200, 1
        assert(current(first) == false)
        decorator.OnLayout(slot,11,true)
        local row = rows[1]
        assert(row.x == 360 and row.y == 160 and row.size == 12.8 and current(row))
        assert(not tracker.IsCurrent(row.rowId,22) and not tracker.IsCurrent("unknown",11))
        for _, change in ipairs({{"x",456}, {"height",12}, {"level",7}, {"strata","HIGH"}, {"shown",false}}) do
            local key, value = unpack(change)
            local old = slot[key]
            slot[key] = value
            assert(current(row) == false)
            slot[key] = old
        end
        eligible[11] = nil
        assert(not current(row))
        tracker.OnTargetsChanged()
        assert(#rows == 0)
        eligible[11] = false
        tracker.OnTargetsChanged()
        assert(#rows == 1)
        slot:Hide()
        assert(#rows == 0)
        slot:Show()
        assert(#rows == 1)
        slot.x = 2
        decorator.OnLayout(slot,11,true)
        assert(#rows == 0)
    """)


def test_maximum_32_unique_visible_rows_are_isolated_from_callers(lua):
    lua.execute("""
        local slots = {}
        for i=1,35 do
            slots[i] = CreateFrame("Frame",nil,UIParent)
            slot = slots[i]
            draw(11)
        end
        assert(#rows == 32)
        local unique = {}
        for _, row in ipairs(rows) do
            assert(type(row.rowId) == "string" and not unique[row.rowId] and current(row))
            unique[row.rowId] = true
            for _, value in pairs(row) do assert(type(value) ~= "table") end
        end
        local first = rows[1]
        first.x = 88
        local fresh = tracker.GetRows()
        assert(fresh ~= rows and first ~= fresh[1] and fresh[1].x == 300 and current(fresh[1]))
        local key = first.rowId
        slots[1]:Hide()
        assert(#rows == 32 and not tracker.IsCurrent(key,11))
    """)


def test_old_callbacks_cannot_change_a_new_activation_or_a_replaced_host(lua):
    lua.execute("""
        draw(11)
        local old, stale = decorator, rows[1]
        tracker.OnDisable()
        assert(not current(stale) and #tracker.GetRows() == 0)
        assert(tracker.OnEnable(ctx))
        draw(11)
        local before = changes
        old.OnAttach(slot,22,{isComplete=true})
        old.OnLayout(slot,22,true)
        old.OnDetach(slot,11)
        assert(before == changes and #rows == 1 and current(rows[1]) and not current(stale))
        assert(#slot.hooks.OnHide == 1)
        QuestonForever.API = {}
        decorator.OnLayout(slot,11,false)
        assert(changes == before and not current(rows[1]) and #tracker.GetRows() == 0)
    """)


@pytest.mark.parametrize("damage", [
    "decorator.OnAttach(slot,secret,{})", "decorator.OnAttach(slot,11,secret)",
    "decorator.OnAttach(slot,11,{isComplete=secret})", "decorator.OnAttach(slot,11,{isFailed=secret})",
    "decorator.OnLayout(slot,11,secret)", "slot.y=secret", "slot.level=secret",
    "slot.strata=secret", "slot.height=0", "slot.x=math.huge", "slot.scale=0.25",
    "slot.IsVisible=function() return secret end", "ctx.HasTarget=function() return secret end",
])
def test_unreadable_or_malformed_data_never_keeps_the_old_action(lua, damage):
    lua.execute("draw(11); old=rows[1]; assert(current(old))")
    lua.execute(damage)
    lua.execute("assert(not current(old) and #tracker.GetRows() == 0)")


def test_combat_layout_is_discarded_until_replay_and_detaches_stay_removed(lua):
    lua.execute("""
        draw(11)
        local old, before = rows[1], changes
        combat = true
        tracker.OnCombatStart()
        assert(not current(old) and #tracker.GetRows() == 0)
        decorator.OnDetach(slot,11)
        draw(22,{isComplete=true})
        assert(changes == before)
        combat = false
        tracker.OnCombatEnd()
        assert(#tracker.GetRows() == 0 and not current(old))
        decorator.OnLayout(slot,11,true)
        assert(#tracker.GetRows() == 0)
        decorator.OnLayout(slot,22,true)
        assert(#rows == 1 and rows[1].turnIn and current(rows[1]))
        combat = true
        tracker.OnCombatStart()
        slot.y = 322
        combat = false
        tracker.OnCombatEnd()
        assert(#tracker.GetRows() == 0)
        decorator.OnLayout(slot,22,true)
        assert(rows[1].y == 322)
    """)


@pytest.mark.skipif(not os.getenv("QUESTON_FOREVER_DIR"), reason="requires Queston Forever RowSlots.lua")
@pytest.mark.parametrize("zones", [False, True])
def test_released_decorator_replay_clipping_and_recycling(zones):
    lua = load()
    source = Path(os.environ["QUESTON_FOREVER_DIR"], "RowSlots.lua").read_text(encoding="utf-8-sig")
    lua.execute("""
        local source, zones = ...
        local queued
        C_Timer = {After=function(delay, fn) assert(delay == 0 and not queued); queued = fn end}
        local function flush()
            local fn = queued
            queued = nil
            if fn then fn() end
        end
        local scroll = CreateFrame("Frame", nil, UIParent)
        scroll:SetSize(240,200)
        local q = {RegisterModule=function() end, Tracker={frame={scroll=scroll}},
            RegisterEvent=function(_,event,fn)
                assert(event == "PLAYER_REGEN_ENABLED")
                afterCombat = fn
                return true
            end,
            CallSafely=function(fn, handler, ...) return pcall(fn, ...) end,
            SafeString=function(_,s) return s end, Model={UsesZoneLayout=function() return zones end}}
        QuestonForever = q
        assert(loadstring(source))("QuestonForever",q)
        assert(tracker.IsAvailable() and tracker.OnEnable(ctx))
        assert(q.API:IsRowDecoratorActive("NextQueston"))
        local rs = q.RowSlots
        local pool = {CreateFrame("Frame", nil, scroll)}
        local function render(id, complete, failed)
            rs:BeginRender(pool)
            if id then rs:Place(pool[1],{kind="quest",id=id,isComplete=complete,isFailed=failed}) end
            rs:EndRender(pool)
        end
        render(11)
        assert(#rows == 0)
        flush()
        assert(#rows == 1 and rows[1].questID == 11)
        local slot = next(rs.decorators[1].slots)
        render(22,true)
        assert(#rows == 0)
        flush()
        assert(rows[1].turnIn and rows[1].questID == 22)
        render(22,true,true)
        assert(#rows == 0)
        flush()
        render(22,true,false)
        assert(#rows == 1)
        flush()
        for _, y in ipairs({493,307}) do
            slot.y = y
            rs:ScheduleLayout()
            flush()
            assert(#rows == 0)
            slot.y = 400
            rs:ScheduleLayout()
            flush()
            assert(#rows == 1)
        end
        combat = true
        tracker.OnCombatStart()
        slot.y = 350
        rs:ScheduleLayout()
        flush()
        combat = false
        tracker.OnCombatEnd()
        assert(#tracker.GetRows() == 0)
        afterCombat()
        flush()
        assert(#rows == 1 and rows[1].y == 350)
        -- 0.9.11 never replays an unchanged slot.
        combat = true
        tracker.OnCombatStart()
        combat = false
        afterCombat()
        tracker.OnCombatEnd()
        assert(not queued and #tracker.GetRows() == 1)
        render(nil)
        assert(#rows == 0)
        flush()
        assert(rs.decorators[1].errors == 0 and not pool[1]:IsProtected())
        tracker.OnDisable()
        assert(not q.API:IsRowDecoratorActive("NextQueston"))
    """, source, zones)


@pytest.fixture
def motion(lua):
    lua.execute("""
        base = CreateFrame("Frame", nil, UIParent)
        view = CreateFrame("Frame", nil, base)
        child = CreateFrame("Frame", nil, view)
        slot.parent = child
        QuestonTrackerFrame, QuestonTrackerScrollFrame = base, view
        view:SetSize(240,200)
        child:SetSize(240,400)
        child.y, view.offset = 300, 0
        function view:GetVerticalScroll() return self.offset end
        function view:GetScrollChild() return child end
        function view:SetVerticalScroll(offset)
            self.offset = offset
            self:fire("OnVerticalScroll",offset)
        end
        view:SetScript("OnVerticalScroll", function() nativeScrolled = true end)
        function base:StartMoving() end
        function base:StartSizing() end
        function base:StopMovingOrSizing() end
        function base:SetScale(scale) slot.scale = scale end
        function hooksecurefunc(frame, key, hook)
            assert(frame == QuestonTrackerFrame or frame == QuestonTrackerScrollFrame)
            local native = frame[key]
            frame[key] = function(...)
                native(...)
                hook(...)
            end
        end
        down = true
        function IsMouseButtonDown() return down end
        function moving()
            for _, f in ipairs(frames) do
                if f.scripts.OnUpdate then return f end
            end
        end
        function tick() local f=moving(); if f then f:fire("OnUpdate", 0.016) end end
        draw(11)
        assert(#rows == 1)
    """)
    return lua


def test_scroll_before_and_after_child_moves_clips_and_reverses_immediately(motion):
    motion.execute("""
        view:SetVerticalScroll(46.5)
        assert(nativeScrolled and rows[1].y == 446.5)
        child.y, slot.y = 346.5, 446.5
        assert(current(rows[1]))
        view:SetVerticalScroll(46.5)
        assert(rows[1].y == 446.5)
        child.y, slot.y = 393, 493
        view:SetVerticalScroll(93)
        assert(#rows == 0)
        decorator.OnLayout(slot,11,false)
        view:SetVerticalScroll(0)
        assert(rows[1].y == 400)
        slot.y, child.y = 400, 300
        assert(current(rows[1]))
        slot.y = 307
        view:fire("OnSizeChanged")
        assert(#rows == 0)
        slot.y = 308
        view:fire("OnSizeChanged")
        assert(rows[1].y == 308)
        view.y = 405
        assert(not current(rows[1]))
    """)


def test_drag_resize_scale_hide_and_stale_driver(motion):
    motion.execute("""
        assert(not moving())
        base:StartMoving()
        assert(moving())
        local oldTick = moving().scripts.OnUpdate
        for _, x in ipairs({310.5,352.25,313}) do
            slot.x = x
            tick()
            assert(rows[1].x == x and current(rows[1]))
        end
        slot.x = 320
        base:StopMovingOrSizing()
        assert(not moving() and rows[1].x == 320)
        base:SetScale(0.875)
        assert(rows[1].x == 280 and rows[1].y == 350 and rows[1].size == 14)
        base:StartSizing("BOTTOMRIGHT")
        slot.x = 340
        tick()
        assert(rows[1].x == 297.5)
        base:Hide()
        assert(not moving() and #rows == 0)
        base:Show()
        assert(#rows == 1)
        base:StartMoving()
        down = false
        tick()
        assert(not moving())
        down = true
        base:StartMoving()
        tracker.OnDisable()
        assert(not moving())
        local before = changes
        oldTick()
        view:SetVerticalScroll(10)
        base:StartMoving()
        assert(not moving() and changes == before)
    """)


def test_combat_cancels_drag_and_ignores_motion_until_the_host_replays(motion):
    motion.execute("""
        base:StartMoving()
        assert(moving())
        local before = changes
        combat = true
        tracker.OnCombatStart()
        assert(not moving())
        slot.x = 307
        base:StopMovingOrSizing()
        decorator.OnLayout(slot,11,true)
        assert(changes == before)
        combat = false
        tracker.OnCombatEnd()
        view:fire("OnSizeChanged")
        assert(#tracker.GetRows() == 0)
        decorator.OnLayout(slot,11,true)
        assert(rows[1].x == 307)
    """)


def test_released_tracker_scroll_and_drag_before_and_after_deferred_layout(motion):
    directory = os.getenv("QUESTON_FOREVER_DIR")
    if not directory or not Path(directory, "archive.zip").is_file():
        pytest.skip("requires the local Queston Forever 0.9.11 archive")
    with ZipFile(Path(directory, "archive.zip")) as package:
        tracker_source = package.read("QuestonForever/Tracker.lua").decode("utf-8-sig")
        slots_source = package.read("QuestonForever/RowSlots.lua").decode("utf-8-sig")
    motion.execute("""
        local trackerSource, slotsSource = ...
        tracker.OnDisable()
        rows = {}
        local queued
        C_Timer = {After=function(_,fn) assert(not queued); queued = fn end}
        local function flush() local fn = queued; queued = nil; fn() end
        local q = {Palette={}, db={}, charDB={}, EditMode={active=true, Commit=function() end},
            UI={LayoutScrollBar=function() end}, LocalFont=function(_,font) return font end,
            RegisterModule=function(_,_,module) return module end,
            RegisterEvent=function() return true end,
            CallSafely=function(fn, handler, ...) return pcall(fn, ...) end,
            SafeString=function(_,s) return s end, SafeNumber=function(_,v,default) return v or default end}
        QuestonForever = q
        assert(loadstring(slotsSource))("QuestonForever",q)
        assert(loadstring(trackerSource))("QuestonForever",q)
        local host, rs = q.Tracker, q.RowSlots
        host.frame, host.content, host.viewportContent = base, child, child
        function base:GetPoint() return "TOPLEFT", UIParent, "TOPLEFT", 0, 0 end
        function view:GetVerticalScrollRange() return 220 end
        function view:UpdateScrollChildRect() end
        view.ScrollBar = CreateFrame("Frame", nil, view)
        base.tidyScrollBar = CreateFrame("Frame", nil, view)
        view.ScrollBar.Sync, base.tidyScrollBar.Sync = function() end, function() end
        base.scroll = view
        assert(tracker.OnEnable(ctx))
        local pool = {CreateFrame("Frame", nil, child)}
        rs:BeginRender(pool)
        rs:Place(pool[1], {kind="quest", id=11})
        rs:EndRender(pool)
        flush()
        local actual = next(rs.decorators[1].slots)
        assert(rows[1].y == 400)
        host:SetVerticalScroll(41)
        assert(queued and rows[1].y == 441)
        child.y, actual.y = 341, 441
        flush()
        assert(rows[1].y == 441 and current(rows[1]))
        host:SetVerticalScroll(150)
        assert(queued and #rows == 0)
        host:SetVerticalScroll(0)
        assert(rows[1].y == 400)
        child.y, actual.y = 300, 400
        flush()
        assert(host:BeginDrag())
        actual.x = 308.5
        tick()
        assert(rows[1].x == 308.5 and current(rows[1]))
        actual.x = 312
        assert(host:EndDrag())
        assert(not moving() and queued and rows[1].x == 312)
        flush()
        assert(rows[1].x == 312 and rs.decorators[1].errors == 0)
    """, tracker_source, slots_source)


def test_failed_enable_or_cleanup_cannot_retain_an_active_registration():
    load().execute("""
        QuestonForever = {API=api}
        assert(tracker.OnEnable({SyncRows=ctx.SyncRows}) == false)
        assert(tracker.OnEnable({HasTarget=ctx.HasTarget}) == false)
        assert(registered == 0)
        api.UnregisterRowDecorator = function()
            decorator.OnLayout(slot,11,true)
            error("host failed")
        end
        assert(tracker.OnEnable(ctx))
        slot = CreateFrame("Frame",nil,UIParent)
        decorator.OnAttach(slot,11,{})
        decorator.OnLayout(slot,11,true)
        local before = changes
        tracker.OnDisable()
        decorator.OnLayout(slot,11,true)
        assert(changes == before and #tracker.GetRows() == 0)
    """)


def test_same_quest_changing_action_revokes_old_row_identity(lua):
    lua.execute("""
        draw(11)
        local old = rows[1]
        eligible[11] = true
        decorator.OnAttach(slot,11,{isComplete=true})
        assert(#rows == 1 and rows[1].turnIn and current(rows[1]) and not current(old))
    """)


@pytest.mark.parametrize("event", ["OnLayout", "OnDetach"])
def test_unreadable_identity_retires_the_slot_instead_of_authorizing_it(lua, event):
    lua.execute("""
        draw(11)
        local old = rows[1]
        decorator[...](slot,secret,true)
        assert(#rows == 0 and not current(old))
    """, event)


def test_replaced_view_cannot_reuse_old_layout_or_listen_to_old_scroll(motion):
    motion.execute("""
        local old = rows[1]
        QuestonTrackerScrollFrame = CreateFrame("Frame",nil,base)
        QuestonTrackerScrollFrame:SetSize(240,200)
        assert(not current(old) and #tracker.GetRows() == 0)
        local before = changes
        view:SetVerticalScroll(12)
        assert(changes == before)
        decorator.OnLayout(slot,11,true)
        assert(#rows == 1 and current(rows[1]))
    """)


def test_outside_slot_cannot_reappear_on_a_stationary_scroll_callback(motion):
    motion.execute("""
        decorator.OnLayout(slot,11,false)
        view:SetVerticalScroll(0)
        assert(#rows == 0)
    """)


def test_secret_viewport_and_scroll_values_fail_closed(motion):
    motion.execute("""
        local old = rows[1]
        view:fire("OnVerticalScroll",secret)
        assert(#rows == 0 and not current(old))
        QuestonTrackerScrollFrame = secret
        assert(#tracker.GetRows() == 0)
    """)


def test_slot_read_exception_revokes_the_published_row_and_next_layout_recovers(lua):
    lua.execute("""
        draw(11)
        local old = rows[1]
        slot.GetCenter = function() error("transient frame failure") end
        assert(current(old) == false)
        decorator.OnLayout(slot,11,true)
        slot.GetCenter = nil
        assert(current(old) == false)
        decorator.OnLayout(slot,11,true)
        assert(#rows == 1 and current(rows[1]))
    """)
