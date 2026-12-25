local addonName, NS = ...
local Tracker = {}
NS.Tracker = Tracker

local WIDTH, EPSILON = 16, 0.001
local active, serial = nil, 0
local hooked = setmetatable({}, {__mode="k"})
local layers = {BACKGROUND=true, LOW=true, MEDIUM=true, HIGH=true, DIALOG=true}

local function is(value, kind)
    return NS.Readable(value) and type(value) == kind
end

local function host()
    local addon = _G.QuestonForever
    local api = is(addon, "table") and rawget(addon, "API")
    if not is(api, "table") then return end
    local version = rawget(api, "version")
    if NS.Number(version) and version >= 1 and is(rawget(api, "RegisterRowDecorator"), "function")
        and is(rawget(api, "UnregisterRowDecorator"), "function") then
        return api
    end
end

function Tracker.IsAvailable()
    local ok, api = pcall(host)
    return ok and api ~= nil
end

local function live(state)
    return state and active == state and host() == state.api
end

local function sync(state, motion, offset)
    if not live(state) or state.suspended or InCombatLockdown() then return end
    state.motion, state.offset = motion, offset
    local ok = pcall(state.context.SyncRows)
    state.motion, state.offset = nil, nil
    if not ok then state.current = {} end
end

function Tracker.OnTargetsChanged()
    sync(active)
end

-- HookScript has no unhook. The relay never captures a registration or a slot.
local function visibility(slot)
    if active and active.slots[slot] then sync(active) end
end

local function watch(slot)
    if hooked[slot] then return end
    slot:HookScript("OnHide", visibility)
    slot:HookScript("OnShow", visibility)
    hooked[slot] = true
end

local function visible(frame)
    if not is(frame, "table") or not is(frame.IsVisible, "function") then return false end
    local shown = frame:IsVisible()
    return NS.Readable(shown) and shown == true
end

-- Queston 0.9.11 queues OnLayout for the next frame and only schedules a
-- move at drag end. Follow its named frames between decorator callbacks.
local driver
local function stopDrag(state)
    if state and state.drag then
        state.drag = nil
        driver:SetScript("OnUpdate", nil)
    end
end

local function observed(frame)
    local state = active
    if state and NS.Readable(_G.QuestonTrackerFrame) and NS.Readable(_G.QuestonTrackerScrollFrame)
        and (frame == state.base or frame == state.view)
        and state.base == _G.QuestonTrackerFrame and state.view == _G.QuestonTrackerScrollFrame
        and live(state) then return state end
end

local function changed(frame)
    sync(observed(frame), true)
end

local function scrolled(frame, offset)
    sync(observed(frame), true, offset)
end

local function stopped(frame)
    local state = observed(frame)
    stopDrag(state)
    sync(state, true)
end

local function moving(frame)
    local state = observed(frame)
    if not state or state.drag or state.suspended or InCombatLockdown() then return end
    driver = driver or CreateFrame("Frame", nil, UIParent)
    local function step()
        if state.drag ~= step then return end
        if observed(frame) ~= state or InCombatLockdown() then stopDrag(state); return end
        local down = IsMouseButtonDown and IsMouseButtonDown("LeftButton")
        if not visible(frame) or not NS.Readable(down) or (IsMouseButtonDown and not down) then
            stopDrag(state)
        end
        sync(state, true)
    end
    state.drag = step
    driver:SetScript("OnUpdate", step)
end

local function watchContainer(frame, scroll)
    if not is(frame, "table") or frame == UIParent or hooked[frame] then return end
    hooked[frame] = true
    frame:HookScript("OnHide", stopped)
    frame:HookScript("OnShow", changed)
    frame:HookScript("OnSizeChanged", changed)
    if scroll then frame:HookScript("OnVerticalScroll", scrolled) end
    local function hook(name, callback)
        if hooksecurefunc and is(frame[name], "function") then hooksecurefunc(frame, name, callback) end
    end
    hook("SetPoint", changed)
    hook("SetScale", changed)
    if not scroll then
        hook("StartMoving", moving)
        hook("StartSizing", moving)
        hook("StopMovingOrSizing", stopped)
    end
end

local function observe(state)
    local base, view = _G.QuestonTrackerFrame, _G.QuestonTrackerScrollFrame
    if not NS.Readable(base) or not NS.Readable(view) then return false end
    if state.base ~= base or state.view ~= view then
        stopDrag(state)
        state.base, state.view = base, view
        watchContainer(base, false)
        watchContainer(view, true)
    end
    return true
end

local function remove(state, binding)
    state.slots[binding.slot] = nil
    state.current[binding.key] = nil
    for i, row in ipairs(state.order) do
        if row == binding then table.remove(state.order, i); break end
    end
end

local function optionalFlag(value)
    return NS.Readable(value) and (value == nil or type(value) == "boolean")
end

local function decorator(state)
    local spec = {width=WIDTH, height=WIDTH}

    function spec.OnAttach(slot, id, info)
        if not live(state) or not is(slot, "table") then return end
        local binding = state.slots[slot]
        if not NS.Integer(id) or not is(info, "table") or getmetatable(info) ~= nil
            or not optionalFlag(info.isComplete) or not optionalFlag(info.isFailed) then
            if binding then remove(state, binding); sync(state) end
            return
        end
        if binding and binding.id ~= id then
            remove(state, binding)
            binding = nil
        end
        if not binding then
            binding = {slot=slot, id=id}
            state.slots[slot] = binding
            state.order[#state.order + 1] = binding
        end
        local turnIn = info.isComplete == true
        if binding.turnIn ~= turnIn then
            -- A completion change can replace the action without moving the slot.
            if binding.key then state.current[binding.key] = nil end
            serial = serial + 1
            binding.key = "queston:" .. serial
        end
        binding.turnIn, binding.failed = turnIn, info.isFailed == true
        sync(state)
    end

    local function matching(slot, id)
        if not live(state) or not is(slot, "table") then return end
        local binding = state.slots[slot]
        if not binding then return end
        if not NS.Integer(id) then
            remove(state, binding)
            sync(state)
        elseif binding.id == id then
            return binding
        end
    end

    function spec.OnLayout(slot, id, inView)
        local binding = matching(slot, id)
        if not binding then return end
        -- Queston replays layouts reported in combat. Never use one early.
        binding.inView, binding.x, binding.clipped = nil, nil, nil
        if not InCombatLockdown() and is(inView, "boolean") and NS.Readable(_G.QuestonTrackerScrollFrame) then
            binding.inView = inView
            binding.view = _G.QuestonTrackerScrollFrame
        end
        sync(state)
    end

    function spec.OnDetach(slot, id)
        local binding = matching(slot, id)
        if binding then
            remove(state, binding)
            sync(state)
        end
    end

    return spec
end

function Tracker.OnDisable()
    local state = active
    active = nil
    stopDrag(state)
    if state then pcall(state.unregister, state.api, addonName) end
end

function Tracker.OnEnable(context)
    if InCombatLockdown() or not is(context, "table") or not is(context.SyncRows, "function")
        or not is(context.HasTarget, "function") then return false end
    local ok, api = pcall(host)
    if not ok or not api then return false end
    if active then Tracker.OnDisable() end
    local state = {api=api, context=context, unregister=api.UnregisterRowDecorator,
        order={}, slots={}, current={}}
    active = state
    local called, accepted = pcall(api.RegisterRowDecorator, api, addonName, decorator(state))
    if not called or not NS.Readable(accepted) or accepted ~= true or not live(state) then
        if active == state then Tracker.OnDisable() end
        return false
    end
    return true
end

function Tracker.OnCombatStart()
    stopDrag(active)
    if active then
        active.suspended, active.current = true, {}
    end
end

function Tracker.OnCombatEnd()
    -- Connect calls GetRows next. Unchanged slots receive no replay in 0.9.11.
    if active then active.suspended = nil end
end

-- OnVerticalScroll can run before or after the child takes its new position.
-- Apply only the part of the offset still missing from the slot coordinates.
local function viewport(state)
    if state.base and not visible(state.base) then return false end
    local view = state.view
    if not view then return nil end
    if not visible(view) then return false end
    local scale, top, bottom = NS.Scale(view), view:GetTop(), view:GetBottom()
    if not scale or not NS.Number(top) or not NS.Number(bottom) or top <= bottom then return false end
    local shift = 0
    if view.GetScrollChild and view.GetVerticalScroll then
        local child = view:GetScrollChild()
        if not is(child, "table") or not visible(child) then return false end
        local offset = state.offset
        if not NS.Readable(offset) then return false end
        if offset == nil then offset = view:GetVerticalScroll() end
        local childTop, childScale = child:GetTop(), NS.Scale(child)
        if not NS.Number(offset) or not childScale or not NS.Number(childTop) then return false end
        shift = (top + offset) * scale - childTop * childScale
    end
    return {top=top * scale, bottom=bottom * scale, shift=shift}
end

local function measure(state, binding, area)
    local slot = binding.slot
    if binding.inView == nil or binding.failed or binding.view ~= state.view then return end
    if not binding.inView and (not area or (binding.clipped and not state.motion)) then return end
    if not visible(slot) then return end
    local x, y, size = NS.Position(slot, WIDTH)
    if not x then return end
    if area then
        y = y + area.shift
        if y + size/2 > area.top + EPSILON or y - size/2 < area.bottom - EPSILON then
            if not binding.inView then binding.clipped = true end
            return
        end
        -- Re-enter before the queued layout only after observing a real edge
        -- crossing. A stationary scroll event must not override OnLayout(false).
        if not binding.inView and not (state.motion and binding.clipped) then return end
    end
    if not NS.InBounds(x, y, size) or size < 8 or size > 64 then return end
    if binding.x and not state.motion and (math.abs(x - binding.x) > EPSILON or math.abs(y - binding.y) > EPSILON
        or size ~= binding.size) then return end
    local eligible = state.context.HasTarget(binding.id, binding.turnIn)
    if not NS.Readable(eligible) or eligible ~= true then return end
    local level, strata = slot:GetFrameLevel(), slot:GetFrameStrata()
    if not NS.Integer(level, 0, 10000) or not is(strata, "string") or not layers[strata] then return end
    return x, y, size, level, strata
end

function Tracker.GetRows()
    local state, rows = active, {}
    if not state then return rows end
    state.current = {}
    if state.suspended or InCombatLockdown() or not live(state) then return rows end
    if not observe(state) then return rows end
    local area = viewport(state)
    if area == false then return rows end
    local current = {}
    for _, binding in ipairs(state.order) do
        watch(binding.slot)
        local x, y, size, level, strata = measure(state, binding, area)
        if x then
            binding.inView = true
            binding.x, binding.y, binding.size = x, y, size
            binding.level, binding.strata = level, strata
            current[binding.key] = binding
            rows[#rows + 1] = {rowId=binding.key, questID=binding.id, turnIn=binding.turnIn or nil,
                x=x, y=y, size=size, level=level, strata=strata}
            if #rows == 32 then break end
        end
    end
    if active ~= state then return {} end
    state.current = current
    return rows
end

local function current(rowId, questID)
    local state = active
    if not live(state) or InCombatLockdown() or not is(rowId, "string") or not NS.Integer(questID) then return false end
    local binding = state.current[rowId]
    if not binding or binding.id ~= questID then return false end
    if not NS.Readable(_G.QuestonTrackerFrame) or not NS.Readable(_G.QuestonTrackerScrollFrame)
        or state.base ~= _G.QuestonTrackerFrame or state.view ~= _G.QuestonTrackerScrollFrame then return false end
    local area = viewport(state)
    if area == false then return false end
    local x, y, size, level, strata = measure(state, binding, area)
    return x ~= nil and math.abs(x - binding.x) <= EPSILON and math.abs(y - binding.y) <= EPSILON
        and size == binding.size and level == binding.level and strata == binding.strata
end

function Tracker.IsCurrent(rowId, questID)
    local ok, result = pcall(current, rowId, questID)
    return ok and result == true
end
