-- The launcher prefixes the directory, machine name and optional mounted image.
-- Only these fixed operation names and filenames are understood.
local function publish(name, value)
    local file = assert(io.open(directory .. "/" .. name .. ".part", "wb"))
    assert(file:write(value))
    assert(file:close())
    assert(os.rename(directory .. "/" .. name .. ".part", directory .. "/" .. name))
end

local function read(name, length)
    local file = io.open(directory .. "/" .. name, "rb")
    if not file then return nil end
    local value = file:read(length)
    file:close()
    return value
end

local function read_state(name)
    local file = io.open(directory .. "/" .. name, "rb")
    if not file then return nil end
    local size = file:seek("end")
    local value
    if size and size > 0 and size <= 134217728 and file:seek("set", 0) then
        value = file:read(size)
    end
    file:close()
    return value
end

local function same_game(machine)
    if machine.system.name ~= driver or not machine.system.supports_save then return false end
    if not media then return true end
    for _, image in pairs(machine.images) do
        if image.filename == media then return true end
    end
    return false
end

local owned_pause, initialized, first_frame, last_request = false, false, nil, 0
local function answer(number, result)
    publish("reply", tostring(number) .. " " .. result)
end

emu.register_frame_done(function()
    local machine = manager.machine
    if not initialized then
        if not same_game(machine) then return end
        publish("ready", emu.app_version())
        initialized = true
    end
    local heartbeat = tonumber(read("heartbeat", 32))
    if not heartbeat or math.abs(os.time() - heartbeat) > 4 then
        if first_frame and not machine.paused then emu.pause() end
        if owned_pause and machine.paused then emu.unpause() end
        owned_pause, first_frame = false, nil
        return
    end
    if first_frame then
        if machine.time > first_frame.time then
            emu.pause()
            answer(first_frame.number, same_game(machine) and machine.paused and "ok" or "render_failed")
            first_frame = nil
        elseif os.time() >= first_frame.deadline then
            emu.pause()
            answer(first_frame.number, "render_failed")
            first_frame = nil
        end
        return
    end
    local cmd = read("request", 64)
    if not cmd then return end
    local number, action = cmd:match("^(%d+) (%a+)$")
    number = tonumber(number)
    if not number or number <= last_request then return end
    last_request = number
    if not same_game(machine) then
        answer(number, "wrong_game")
    elseif action == "pause" then
        if not machine.paused then
            emu.pause()
            owned_pause = machine.paused
        end
        answer(number, machine.paused and "ok" or "pause_failed")
    elseif action == "release" or action == "resume" then
        local resume = owned_pause or action == "resume"
        if resume then emu.unpause() end
        if not resume or not machine.paused then
            owned_pause = false
            answer(number, "ok")
        else
            answer(number, "resume_failed")
        end
    elseif machine.paused and action == "save" then
        local success, state = pcall(function() return machine:buffer_save() end)
        if not success or type(state) ~= "string" or #state == 0 or #state > 134217728 then
            answer(number, "save_failed")
            return
        end
        local written = pcall(publish, "capture", state)
        if not written then
            answer(number, "save_failed")
            return
        end
        pcall(function()
            local width, height = machine.video:snapshot_size()
            if width > 0 and height > 0 and width * height <= 4194304 then
                local pixels = machine.video:snapshot_pixels()
                if #pixels ~= width * height * 4 then return end
                publish("preview", string.pack("<I4I4", width, height) .. pixels)
            end
        end)
        answer(number, "ok")
    elseif machine.paused and (action == "load" or action == "recover") then
        local state = read_state(action == "load" and "selected" or "backup")
        if not state then
            answer(number, "load_failed")
            return
        end
        local success, loaded = pcall(function() return machine:buffer_load(state) end)
        if not success or not loaded then
            answer(number, "load_failed")
            return
        end
        first_frame = {number = number, time = machine.time, deadline = os.time() + 2}
        emu.unpause()
    else
        answer(number, "pause_required")
    end
end)
